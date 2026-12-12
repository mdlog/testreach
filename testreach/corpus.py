"""The corpus: every .py file of networkx at one pinned commit, tests included."""
from __future__ import annotations

import subprocess
from pathlib import Path

from .arms import Task, Unit

ROOT = Path(__file__).resolve().parents[1]
REPO_URL = "https://github.com/networkx/networkx.git"
TAG = "networkx-3.4.2"
COMMIT = "2acf1590f82757c01a57b81b8c5dfb79e60aa416"  # what the tag points at; checked on every fetch
CHECKOUT = ROOT / ".cache" / "networkx"
CHARS_PER_TOKEN = 3.55   # measured: 6,152,935 characters came back as 1,732,082 prompt tokens

SYSTEM = ("You are a careful software engineer. The user message contains source files of a Python package, including its tests. "
          "Work from the code itself: follow calls from tests into the library. Do not decide from names alone.")
INSTRUCTION = (
    "TASK\nFor each function listed below, name every test file that executes the function's body when the test suite is run "
    "with pytest. A test file counts if at least one test in it runs at least one line of the function's body, whether the test "
    "calls the function itself or reaches it through other code. Executions that happen only while modules are imported do not count. "
    "Give file paths exactly as they appear in the === headings. If you cannot establish that a file reaches the function, leave it out.\n"
    "Return one answer per function, with a_function copied exactly from the list.\n\nFUNCTIONS")
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["answers"], "properties": {"answers": {"type": "array", "items": {
    "type": "object", "additionalProperties": False, "required": ["a_function", "b_test_files"],
    "properties": {"a_function": {"type": "string"}, "b_test_files": {"type": "array", "items": {"type": "string"}}}}}}}
HEADER = "SOURCE OF THE PYTHON PACKAGE networkx (version 3.4.2), every .py file, tests included."


def fetch() -> Path:
    """Clones the pinned tag if it is not there yet and checks that it is the pinned commit."""
    if not (CHECKOUT / ".git").exists():
        CHECKOUT.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", TAG, REPO_URL, str(CHECKOUT)], check=True)
    head = subprocess.run(["git", "-C", str(CHECKOUT), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    if head != COMMIT:
        raise SystemExit(f"networkx checkout is at {head}, expected {COMMIT}")
    return CHECKOUT


def units(repo: Path | None = None) -> list[Unit]:
    repo = repo or fetch()
    out = []
    for p in sorted((repo / "networkx").rglob("*.py")):
        rel = str(p.relative_to(repo))
        out.append(Unit(rel, rel, p.read_text(encoding="utf-8")))
    return out


def task() -> Task:
    return Task("testreach-networkx-3.4.2", SYSTEM, units(), INSTRUCTION, SCHEMA, CHARS_PER_TOKEN, header=HEADER)


def test_files(repo: Path | None = None) -> list[str]:
    repo = repo or fetch()
    return sorted(str(p.relative_to(repo)) for p in (repo / "networkx").rglob("test_*.py") if "tests" in p.parts)


if __name__ == "__main__":
    t = task()
    print(f"networkx {TAG} at {COMMIT}: {len(t.units)} .py files, {len(t.full_text):,} characters, {len(test_files())} test files")
