"""Scan repository content for private or identifying data before publishing.

Run without arguments to scan every git-tracked file, or pass explicit
paths. Findings are printed as ``path:line: category`` only; matched
values are never printed, so running the gate cannot disclose what it is
meant to keep private.
"""
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Yugar

import ipaddress
import os
import re
import subprocess
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

PUBLIC_OWNER = "yugar"
_MIN_QUOTED_SECRET_LENGTH = 8
_MIN_BARE_SECRET_LENGTH = 16
_STANDARD_PORTS = frozenset({80, 443})

_CREDENTIAL_KEY_RE = re.compile(
    r"(?i)(?<![a-z0-9])("
    r"api[_-]?key|api[_-]?secret|secret|token|access[_-]?token|auth[_-]?token|"
    r"client[_-]?secret|password|passwd|passphrase|private[_-]?key"
    r")\b\s*[=:]\s*"
)
_QUOTED_VALUE_RE = re.compile(r"['\"]([^'\"\n]*)['\"]")
_BARE_VALUE_RE = re.compile(r"[A-Za-z0-9_\-]+")
_TOKEN_SHAPE_RE = re.compile(
    r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"
    r"|\bAKIA[0-9A-Z]{16}\b"
    r"|\bxox[pboa]-[A-Za-z0-9-]{10,}\b"
)
_PRIVATE_KEY_BLOCK_RE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
_IPV4_RE = re.compile(r"(?<![\d.])((?:\d{1,3}\.){3}\d{1,3})(?![\d.])")
_PRIVATE_V4_NETWORKS = tuple(
    ipaddress.ip_network(spec)
    for spec in (
        "10." + "0.0.0/8",
        "172.16." + "0.0/12",
        "192.168." + "0.0/16",
        "127.0.0." + "0/8",
        "169.254." + "0.0/16",
    )
)
_DOCUMENTATION_V4_NETWORKS = tuple(
    ipaddress.ip_network(spec)
    for spec in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")
)
_LOOPBACK_URL_RE = re.compile(r"(?i)\b(?:127\.0\.0\.1|localhost):(?P<port>\d{1,5})\b")
_ENTITY_ID_RE = re.compile(
    r"\b(?:sensor|binary_sensor|switch|button|light|fan|cover|climate|humidifier|"
    r"number|select|device_tracker|camera|lock|update|vacuum|water_heater)"
    r"\.(?:[a-z0-9_]*_[0-9a-f]{4,12}|[0-9a-f]{6,12})(?![0-9a-f])"
)
_PERSONAL_PATH_RE = re.compile(r"(?i)\b[a-z]:[/\\]users[/\\](?P<user>[^<>\"'|\s\\/]+)")
_GENERATED_SEGMENTS = frozenset(
    {"_cache", "builds", "__pycache__", ".pytest_cache", ".ruff_cache"}
)
_CREDENTIAL_FILE_SUFFIXES = frozenset(
    {".pem", ".key", ".crt", ".cer", ".pfx", ".p12", ".jks", ".keystore", ".htpasswd"}
)
_CREDENTIAL_FILE_NAME_PREFIXES = ("id_rsa", "id_ed25519", "id_ecdsa", "id_dsa")


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    category: str


def _is_placeholder_value(value: str) -> bool:
    candidate = value.strip()
    if candidate.startswith(("$", "!")):
        return True
    if candidate.startswith("<") and candidate.endswith(">"):
        return True
    lowered = candidate.lower()
    if lowered in {
        "example",
        "sample",
        "dummy",
        "changeme",
        "change-me",
        "change_me",
        "xxx",
        "placeholder",
        "todo",
    }:
        return True
    return "your" in lowered or "placeholder" in lowered


def _is_private_address(candidate: str) -> bool:
    try:
        address = ipaddress.ip_address(candidate)
    except ValueError:
        return False
    if any(address in network for network in _DOCUMENTATION_V4_NETWORKS):
        return False
    return any(address in network for network in _PRIVATE_V4_NETWORKS)


def _assignment_value(rest: str) -> str | None:
    quoted = _QUOTED_VALUE_RE.match(rest)
    if quoted is not None:
        value = quoted.group(1).strip()
        return value if len(value) >= _MIN_QUOTED_SECRET_LENGTH else None
    bare = _BARE_VALUE_RE.match(rest)
    if bare is not None:
        value = bare.group(0)
        if len(value) >= _MIN_BARE_SECRET_LENGTH and any(
            char.isdigit() for char in value
        ):
            return value
    return None


def _line_categories(line: str) -> list[str]:
    categories: list[str] = []
    if _PRIVATE_KEY_BLOCK_RE.search(line):
        categories.append("credential")
    for match in _CREDENTIAL_KEY_RE.finditer(line):
        value = _assignment_value(line[match.end() :])
        if value is not None and not _is_placeholder_value(value):
            categories.append("credential")
    if _TOKEN_SHAPE_RE.search(line):
        categories.append("credential")
    for match in _IPV4_RE.finditer(line):
        if _is_private_address(match.group(1)):
            categories.append("private-network")
    for match in _LOOPBACK_URL_RE.finditer(line):
        if int(match.group("port")) not in _STANDARD_PORTS:
            categories.append("identifying-local-reference")
    if _ENTITY_ID_RE.search(line):
        categories.append("identifying-local-reference")
    for match in _PERSONAL_PATH_RE.finditer(line):
        if match.group("user").lower() != PUBLIC_OWNER:
            categories.append("personal-path")
    return categories


def scan_text(path: str, text: str) -> list[Finding]:
    findings: list[Finding] = []
    seen: set[tuple[int, str]] = set()
    for number, line in enumerate(text.splitlines(), start=1):
        for category in _line_categories(line):
            if (number, category) not in seen:
                seen.add((number, category))
                findings.append(Finding(path, number, category))
    return findings


def _path_categories(path: Path) -> list[str]:
    categories: list[str] = []
    name = path.name.lower()
    if name == ".env.example":
        pass
    elif name == ".env" or name.startswith(".env."):
        categories.append("credential-file")
    if path.suffix.lower() in _CREDENTIAL_FILE_SUFFIXES:
        categories.append("credential-file")
    if name.startswith(_CREDENTIAL_FILE_NAME_PREFIXES):
        categories.append("credential-file")
    segments = path.as_posix().lower().split("/")
    if any(segment in _GENERATED_SEGMENTS for segment in segments):
        categories.append("generated-artifact")
    return list(dict.fromkeys(categories))


def scan_paths(paths: Iterable[Path]) -> list[Finding]:
    files: list[Path] = []
    for path in paths:
        candidate = Path(path)
        if candidate.is_dir():
            files.extend(
                child
                for child in sorted(candidate.rglob("*"))
                if child.is_file() and ".git" not in child.parts
            )
        else:
            files.append(candidate)
    findings: list[Finding] = []
    for path in files:
        for category in _path_categories(path):
            findings.append(Finding(str(path), 0, category))
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        findings.extend(scan_text(str(path), text))
    return findings


def tracked_files(root: Path) -> list[Path]:
    listing = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=str(root),
        check=True,
        capture_output=True,
    )
    return [Path(os.fsdecode(name)) for name in listing.stdout.split(b"\x00") if name]


def main(argv: Sequence[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments:
        paths: Iterable[Path] = [Path(argument) for argument in arguments]
    else:
        paths = tracked_files(Path.cwd())
    findings = scan_paths(paths)
    for finding in findings:
        print(f"{finding.path}:{finding.line}: {finding.category}")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
