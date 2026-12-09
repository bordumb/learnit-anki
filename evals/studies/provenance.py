"""Facts about the code, host and tools that a frozen dataset or run must carry."""

import platform
import shutil
import subprocess
from datetime import datetime, timezone

from evals.shared.records import Record
from evals.studies.config import ROOT


class Provenance(Record):
    created_at: str
    git_revision: str
    git_dirty: bool
    os: str
    machine: str
    python: str
    tools: dict[str, str]


def _first_line(command: list[str]) -> str:
    if not shutil.which(command[0]):
        return "not installed"
    result = subprocess.run(command, capture_output=True, text=True, timeout=30)
    return ((result.stdout + result.stderr).strip().splitlines() or ["unknown"])[0]


def _git(*arguments: str) -> str:
    return subprocess.run(["git", *arguments], cwd=ROOT, capture_output=True, text=True, timeout=30).stdout.strip()


def capture(tools: dict[str, list[str]]) -> Provenance:
    """Record the revision, a dirty flag and the first version line of each named tool."""
    return Provenance(
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        git_revision=_git("rev-parse", "HEAD") or "unknown",
        git_dirty=bool(_git("status", "--porcelain")),
        os=f"{platform.system()} {platform.release()}", machine=platform.machine(),
        python=platform.python_version(),
        tools={name: _first_line(command) for name, command in tools.items()},
    )
