"""Put a version of the Android app in Google Play's production track (google-play.yml).

Usage: PLAY_TOKEN=… python tools/play_release.py 1.2.2 notosaurus-1.2.2.aab
       PLAY_TOKEN=… python tools/play_release.py --check
A draft release, unless --status completed: Google serves it to nobody and reviews nothing until
it is sent from Play Console. Its notes are android/play/whatsnew/<version>/<locale>.txt, one per
language of the listing. Everything is done in one "edit": Google applies it whole, at its commit,
or not at all. --check only opens an edit, reads the track and drops it: is the access right?

The standard library alone: nothing else to trust with the token.
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLAY = ROOT / "android" / "play"
API = "https://androidpublisher.googleapis.com"
APP = "/androidpublisher/v3/applications/app.notosaurus/edits"
TRACK = "production"
NOTES_LIMIT = 500  # characters, per language


class Refused(Exception):
    pass


def notes(version: str, play: Path = PLAY) -> list[dict[str, str]]:
    """What's new in `version`, in every language of the listing; Refused when one lacks or is too long."""
    found = []
    for locale in sorted(p.name for p in (play / "listing").iterdir() if p.is_dir()):
        file = play / "whatsnew" / version / f"{locale}.txt"
        text = file.read_text(encoding="utf-8").strip() if file.is_file() else ""
        if not text:
            raise Refused(f"No release notes in {locale}: android/play/whatsnew/{version}/{locale}.txt")
        if len(text) > NOTES_LIMIT:
            raise Refused(f"Release notes in {locale}: {len(text)} characters, {NOTES_LIMIT} at most")
        found.append({"language": locale, "text": text})
    return found


def version_of(code: int) -> str:
    """The version a versionCode was made from (android/app/build.gradle.kts), without its build."""
    number = code // 10000
    return f"{number // 10000}.{number // 100 % 100}.{number % 100}"


def call(method: str, path: str, token: str, body: bytes | None = None, kind: str = "application/json") -> dict:
    if body is None and method == "POST":
        body = b""  # its length said, 0: refused otherwise (411)
    headers = {"Authorization": f"Bearer {token}", "Content-Type": kind}
    request = urllib.request.Request(API + path, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=180) as answer:
            return json.loads(answer.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise Refused(f"Google Play answered {e.code}: {e.read().decode(errors='replace')[:1000]}") from e


def check(token: str) -> None:
    edit = call("POST", APP, token, b"{}")["id"]
    try:
        track = call("GET", f"{APP}/{edit}/tracks/{TRACK}", token)
    finally:
        call("DELETE", f"{APP}/{edit}", token)
    for release in track.get("releases", []):
        print(f"{TRACK}: {release.get('name')} ({release.get('status')}, {', '.join(release.get('versionCodes', []))})")
    print("Access to Google Play: right. Nothing changed.")


def publish(version: str, bundle: Path, token: str, status: str = "draft") -> int:
    """The versionCode put in the track."""
    whats_new = notes(version)  # before anything is sent
    edit = call("POST", APP, token, b"{}")["id"]
    try:
        path = f"/upload{APP}/{edit}/bundles?uploadType=media"
        code = call("POST", path, token, bundle.read_bytes(), "application/octet-stream")["versionCode"]
        if version_of(code) != version:
            raise Refused(f"{bundle.name} is version {version_of(code)} ({code}), not {version}")
        release = {"name": version, "versionCodes": [str(code)], "status": status, "releaseNotes": whats_new}
        body = json.dumps({"track": TRACK, "releases": [release]}).encode()
        call("PUT", f"{APP}/{edit}/tracks/{TRACK}", token, body)
        # Changes in review already (the listing's, say): refused, their review not cancelled
        call("POST", f"{APP}/{edit}:commit?changesInReviewBehavior=ERROR_IF_IN_REVIEW", token)
    except Exception:
        try:
            call("DELETE", f"{APP}/{edit}", token)
        except Exception as e:
            print(f"The edit wasn't dropped (it expires by itself): {e}", file=sys.stderr)
        raise
    return code


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("version", nargs="?")
    parser.add_argument("bundle", nargs="?", type=Path)
    parser.add_argument("--status", choices=["draft", "completed"], default="draft")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if not args.check and not (args.version and args.bundle):
        parser.error("a version and its .aab, or --check")
    try:
        if args.check:
            check(os.environ["PLAY_TOKEN"])
        else:
            code = publish(args.version, args.bundle, os.environ["PLAY_TOKEN"], args.status)
            print(f"{args.version} ({code}) in {TRACK}: {args.status}")
    except Refused as e:
        sys.exit(f"::error::{e}")


if __name__ == "__main__":
    main()
