"""A version put in Google Play (tools/play_release.py), told to a Google Play made up here."""

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from tools import play_release

ROOT = Path(__file__).resolve().parent.parent
EDITS = "/androidpublisher/v3/applications/app.notosaurus/edits"


@pytest.fixture
def google(monkeypatch):
    """What it was asked (method, path, body), and what it refuses (a part of a path: its answer)."""

    class Google(BaseHTTPRequestHandler):
        asked, refuses, code = [], {}, 102021234

        def answer(self):
            assert self.headers["Authorization"] == "Bearer token"
            assert self.command != "POST" or self.headers["Content-Length"] is not None
            body = self.rfile.read(int(self.headers["Content-Length"] or 0))
            self.asked.append((self.command, self.path, body))
            refused = next((status for part, status in self.refuses.items() if part in self.path), None)
            said = {"id": "e1", "versionCode": self.code, "releases": [{"name": "1.2.1", "status": "completed"}]}
            self.send_response(refused or 200)
            self.end_headers()
            self.wfile.write(json.dumps({"error": "why"} if refused else said).encode())

        do_GET = do_POST = do_PUT = do_DELETE = answer

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Google)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(play_release, "API", f"http://127.0.0.1:{server.server_port}")
    yield Google
    server.shutdown()
    server.server_close()


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    """The .aab of 1.2.2, and its notes in two languages."""
    for locale in ("fr-FR", "en-US"):
        (tmp_path / "listing" / locale).mkdir(parents=True)
        file = tmp_path / "whatsnew" / "1.2.2" / f"{locale}.txt"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f"New: é {locale}\n", encoding="utf-8")
    monkeypatch.setattr(play_release.notes, "__defaults__", (tmp_path,))
    file = tmp_path / "app.aab"
    file.write_bytes(b"the bundle")
    return file


def test_a_draft_with_its_notes_in_one_edit(google, bundle):
    google.code = 102020123
    assert play_release.publish("1.2.2", bundle, "token") == 102020123
    assert [(method, path) for method, path, _ in google.asked] == [
        ("POST", EDITS),
        ("POST", f"/upload{EDITS}/e1/bundles?uploadType=media"),
        ("PUT", f"{EDITS}/e1/tracks/production"),
        ("POST", f"{EDITS}/e1:commit?changesInReviewBehavior=ERROR_IF_IN_REVIEW"),
    ]
    assert google.asked[1][2] == b"the bundle"
    [release] = json.loads(google.asked[2][2])["releases"]
    assert release["status"] == "draft"
    assert release["versionCodes"] == ["102020123"]
    assert release["releaseNotes"] == [
        {"language": "en-US", "text": "New: é en-US"},
        {"language": "fr-FR", "text": "New: é fr-FR"},
    ]


@pytest.mark.parametrize("refused", ["bundles", "tracks", ":commit"])
def test_refused_by_google_the_edit_dropped(google, bundle, refused):
    google.code = 102020123
    google.refuses = {refused: 403}
    with pytest.raises(play_release.Refused, match=r"403.*why"):
        play_release.publish("1.2.2", bundle, "token")
    assert google.asked[-1][:2] == ("DELETE", f"{EDITS}/e1")


def test_another_versions_bundle_refused(google, bundle):
    google.code = 102010123
    with pytest.raises(play_release.Refused, match=r"version 1\.2\.1"):
        play_release.publish("1.2.2", bundle, "token")
    assert not any("tracks" in path or ":commit" in path for _, path, _ in google.asked)


@pytest.mark.parametrize("text", ["", "x" * 501])
def test_a_language_without_notes_or_too_long_nothing_sent(google, bundle, text):
    (bundle.parent / "whatsnew" / "1.2.2" / "fr-FR.txt").write_text(text)
    with pytest.raises(play_release.Refused, match="fr-FR"):
        play_release.publish("1.2.2", bundle, "token")
    assert google.asked == []


def test_the_access_checked_changes_nothing(google, capsys):
    play_release.check("token")
    assert [method for method, *_ in google.asked] == ["POST", "GET", "DELETE"]
    assert "1.2.1" in capsys.readouterr().out


def test_the_version_in_the_code_gradle_makes():
    assert [play_release.version_of(c) for c in (102020000, 102029999, 1112131234)] == ["1.2.2", "1.2.2", "11.12.13"]


def test_a_version_ready_to_publish_has_its_notes():
    """The release's pull request (its section in the changelog, dated) writes them: once the
    version is published, its tag can't have them any more."""
    version = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(), re.M)
    assert version
    if f"\n## [{version[1]}] - " in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"):
        assert play_release.notes(version[1])
