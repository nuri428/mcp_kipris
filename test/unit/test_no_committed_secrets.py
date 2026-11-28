"""Guard: no real KIPRIS credential may live in a git-tracked file or a Docker image.

A real API key was once committed to a public repository inside a status
document. These tests make that fail fast. Failure messages deliberately
contain only file paths and line numbers, never a matched value, so a failing
run cannot leak the secret into CI logs.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
MAX_SCANNED_BYTES = 2_000_000

# `key = <20+ credential-looking chars>`; the value itself is never reported.
KEY_LITERAL = re.compile(
    r"""(?i)(access[_-]?key|api[_-]?key|secret|token|password)\s*[=:]\s*['"]?([A-Za-z0-9/+=_\-]{20,})"""
)
PLACEHOLDER = re.compile(r"(?i)(your|example|xxx|test|dummy|changeme|placeholder|<|\$\{|\.\.\.|key_here|env)")
# Values used on purpose by the test-suite; never real credentials.
DUMMY_VALUE = re.compile(r"(?i)^(test|dummy|fake|your)[-_]")


def _git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def _tracked_text_files():
    try:
        names = _git("ls-files").splitlines()
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    for name in names:
        path = ROOT / name
        if path.is_file() and path.stat().st_size <= MAX_SCANNED_BYTES:
            try:
                yield name, path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue  # binary or unreadable


def _local_secret_values():
    """Real secret values available on this machine: .env files and the environment."""
    values = set()
    for relative in (".env", "src/.env"):
        path = ROOT / relative
        if path.is_file():
            for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
                match = re.match(r"\s*KIPRIS_API_KEY\s*=\s*['\"]?([^'\"#\s]+)", line)
                if match:
                    values.add(match.group(1))
    env_value = os.environ.get("KIPRIS_API_KEY", "")
    if env_value:
        values.add(env_value)
    return {v for v in values if len(v) >= 16 and not DUMMY_VALUE.match(v)}


def test_no_tracked_file_contains_a_key_like_literal():
    offenders = []
    for name, text in _tracked_text_files():
        for number, line in enumerate(text.splitlines(), 1):
            match = KEY_LITERAL.search(line)
            if match and not PLACEHOLDER.search(match.group(2)) and not PLACEHOLDER.search(line[: match.start(2)]):
                offenders.append(f"{name}:{number}")

    assert offenders == [], f"credential-looking literal(s) in tracked files: {offenders}"


def test_no_tracked_file_contains_a_secret_from_this_machine():
    secrets = _local_secret_values()
    if not secrets:
        pytest.skip("no local .env / KIPRIS_API_KEY to compare against")

    offenders = sorted({name for name, text in _tracked_text_files() for value in secrets if value in text})

    assert offenders == [], f"a real KIPRIS_API_KEY value is present in tracked file(s): {offenders}"


@pytest.mark.parametrize("relative", [".env", "src/.env"])
def test_env_files_are_git_ignored_and_untracked(relative):
    tracked = _git("ls-files", "--", relative).split()
    ignored = subprocess.run(["git", "check-ignore", "-q", relative], cwd=ROOT).returncode == 0

    assert tracked == [], f"{relative} is tracked by git"
    assert ignored, f"{relative} is not covered by .gitignore"


def test_env_example_holds_only_a_placeholder():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    values = [line.partition("=")[2].strip().strip("'\"") for line in text.splitlines() if "=" in line]

    assert all(len(v) < 16 for v in values), ".env.example must contain placeholders, not real keys"


def test_dockerignore_keeps_env_files_out_of_the_image_build_context():
    """The Dockerfiles `COPY ./src/`, and gitignored files are NOT dockerignored,
    so without this a local src/.env would be baked into an image layer."""
    dockerignore = ROOT / ".dockerignore"
    assert dockerignore.is_file(), ".dockerignore is missing"

    patterns = {line.strip() for line in dockerignore.read_text(encoding="utf-8").splitlines()}
    assert ".env" in patterns
    assert "**/.env" in patterns
    assert ".git" in patterns


def test_no_src_env_file_shadows_the_root_env():
    """python-dotenv searches upward from the calling module, so src/.env is found
    before the root .env and (with override=True) wins over it. A stale src/.env
    kept an old, revoked API key alive after the root .env was updated."""
    assert not (ROOT / "src" / ".env").exists(), (
        "src/.env exists and shadows the root .env; delete it and keep a single .env at the project root"
    )
