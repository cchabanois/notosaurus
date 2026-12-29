"""requirements.txt is compiled for every system (`uv pip compile … --universal`, see
requirements.in): a package that can't install everywhere keeps its platform marker.
Recompiled without it (as Dependabot does), the add-on no longer installs on Windows.
Each requirements*.txt gives every package's exact version and its files' SHA-256."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
LOCKED = ("requirements", "requirements-dev", "requirements-page", "requirements-anki")
RECOMPILE = "recompile with python tools/lock_requirements.py"


def pins(name: str) -> dict[str, str]:
    """Each package of a requirements file → its whole entry (version, marker, SHA-256s)."""
    text = (ROOT / f"{name}.txt").read_text(encoding="utf-8").replace("\\\n", "")
    lines = [line for line in text.splitlines() if line and not line.startswith((" ", "#"))]
    return {re.split(r"[=\[<>~! ;]", line)[0]: line for line in lines}


def test_compiled_for_every_system():
    assert "sys_platform != 'win32'" in pins("requirements")["uvloop"], RECOMPILE


@pytest.mark.parametrize("name", LOCKED)
def test_every_package_locked_to_its_files(name):
    for package, entry in pins(name).items():
        assert re.match(r"[\w.\[\],-]+==[\w.+!]+ .*--hash=sha256:[0-9a-f]{64}", entry), f"{package}: {RECOMPILE}"


@pytest.mark.parametrize("name", LOCKED[1:])
def test_the_tests_run_the_apps_own_versions(name):
    app, tests = pins("requirements"), pins(name)
    assert {package: tests.get(package) for package in app} == app, RECOMPILE
