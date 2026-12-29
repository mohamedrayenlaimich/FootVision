import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
THIS_FILE = Path(__file__).resolve()

# Patterns for credentials accidentally committed to tracked files.
# The test reports only file/line/pattern name, never the matched value.
SECRET_PATTERNS = {
    "apify_token": re.compile(r"apify_api_[A-Za-z0-9]{20,}"),
    "generic_secret_assignment": re.compile(
        r"(?i)\b(?:api[_-]?key|api[_-]?token|access[_-]?token|auth[_-]?token|secret|password)\b"
        r"\s*[:=]\s*['\"]?([A-Za-z0-9_\-]{20,})['\"]?"
    ),
    "hex_key_assignment": re.compile(
        r"(?i)\b(?:api[_-]?key|api[_-]?token|key|token)\b\s*[:=]\s*['\"]?[0-9a-f]{32,}['\"]?"
    ),
    "quoted_token_assignment": re.compile(
        r"(?i)\b(?:token|secret|password)\s*=\s*['\"][A-Za-z0-9_\-]{20,}['\"]"
    ),
}

PLACEHOLDER_PREFIXES = (
    "your",
    "test",
    "sample",
    "placeholder",
    "change",
    "dummy",
    "example",
    "replace",
    "<",
    "$",
    "os.getenv",
    "process.env",
    "settings.",
)


def _is_placeholder(value: str) -> bool:
    lowered = value.lower()
    return any(lowered.startswith(prefix) for prefix in PLACEHOLDER_PREFIXES) or "placeholder" in lowered


def _tracked_files():
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=REPO_ROOT,
        capture_output=True,
        check=True,
    )
    for rel in result.stdout.split(b"\0"):
        if not rel:
            continue
        path = REPO_ROOT / rel.decode("utf-8", errors="replace")
        if path.resolve() == THIS_FILE:
            continue
        if path.is_file():
            yield path


def test_no_committed_secrets_in_tracked_files():
    findings = []
    for path in _tracked_files():
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        if b"\0" in raw:
            continue
        text = raw.decode("utf-8", errors="ignore")
        rel = path.relative_to(REPO_ROOT).as_posix()
        for line_no, line in enumerate(text.splitlines(), start=1):
            for name, pattern in SECRET_PATTERNS.items():
                for match in pattern.finditer(line):
                    value = match.group(1) if match.groups() else match.group(0)
                    if _is_placeholder(value):
                        continue
                    findings.append(f"{rel}:{line_no} [{name}]")
    assert not findings, "Potential secrets found in tracked files:\n" + "\n".join(findings)
