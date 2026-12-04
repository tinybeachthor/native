"""Download benchmark corpora, pinned to a commit, into ``data/`` (git-ignored)."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

import yaml

from native.locales import TARGET_LOCALES, get_locale

ROOT = Path(__file__).resolve().parents[3]
DATASETS = ROOT / "bench" / "datasets"
DATA = ROOT / "data"


@dataclass(frozen=True)
class Checkout:
    url: str
    commit: str
    paths: tuple[str, ...]
    """Folders to check out; empty for the whole repository."""


def firefox_checkouts() -> dict[str, Checkout]:
    """The pinned checkouts by name (``source``, ``targets``)."""
    data = yaml.safe_load((DATASETS / "firefox.yaml").read_text(encoding="utf-8"))
    checkouts = {
        name: Checkout(c["url"], c["commit"], tuple(c["paths"])) for name, c in data.items()
    }
    wanted = {get_locale(code).mozilla_code for code in TARGET_LOCALES}
    if set(checkouts["targets"].paths) != wanted:
        raise ValueError(f"firefox.yaml must check out exactly {sorted(wanted)}")
    return checkouts


def _git(cwd: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=cwd, check=True, stdout=subprocess.PIPE, text=True)
    return result.stdout.strip()


def fetch(checkout: Checkout, directory: Path) -> bool:
    """Check out ``checkout`` into ``directory``; False if it is already there.

    Shallow and blobless, so only the files that are checked out are downloaded.
    """
    if (directory / ".git").exists() and _is_at(directory, checkout.commit):
        return False
    directory.mkdir(parents=True, exist_ok=True)
    if not (directory / ".git").exists():
        _git(directory, "init", "-q")
        _git(directory, "remote", "add", "origin", checkout.url)
    if checkout.paths:
        _git(directory, "sparse-checkout", "set", "--cone", *checkout.paths)
    _git(directory, "fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", checkout.commit)
    _git(directory, "checkout", "-q", "--detach", checkout.commit)
    return True


def _is_at(directory: Path, commit: str) -> bool:
    try:
        return _git(directory, "rev-parse", "HEAD") == commit
    except subprocess.CalledProcessError:
        return False  # initialised, but the first fetch did not finish
