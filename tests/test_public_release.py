"""Tests for the public release privacy gate scanner."""
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Yugar

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.check_public_data import scan_paths, scan_text  # noqa: E402


def _private_ip() -> str:
    """Assembled at runtime so tracked source holds no complete private IP."""
    return "192.168.50." + "123"


def _personal_path() -> str:
    """Assembled at runtime so tracked source holds no complete user path."""
    return "C:" + "\\Users\\exam" + "ple" + "\\Documents\\note.txt"


def _credential_literal() -> str:
    """Assembled at runtime so tracked source holds no complete token."""
    return "ghp_" + "A" * 36


def _proxy_url() -> str:
    """Assembled at runtime so tracked source holds no complete local URL."""
    return "http://127.0.0." + "1:" + "19000" + "/status"


def _mac_entity() -> str:
    """Assembled at runtime so tracked source holds no complete entity id."""
    return "sensor.example_" + "1a2b" + "_value"


def test_scan_text_flags_private_network_address():
    findings = scan_text("notes.md", "broker at " + _private_ip() + " offline\n")
    assert [(finding.line, finding.category) for finding in findings] == [
        (1, "private-network")
    ]


def test_scan_text_flags_personal_windows_path():
    findings = scan_text("session.log", "cache under " + _personal_path() + " removed\n")
    assert [(finding.line, finding.category) for finding in findings] == [
        (1, "personal-path")
    ]


def test_scan_text_flags_credential_literal():
    findings = scan_text("config.yaml", "token = '" + _credential_literal() + "'\n")
    assert [(finding.line, finding.category) for finding in findings] == [
        (1, "credential")
    ]


def test_scan_text_flags_identifying_local_port_and_entity():
    text = "proxy at " + _proxy_url() + " responded\n"
    text += "entity " + _mac_entity() + " updated\n"
    findings = scan_text("trace.txt", text)
    categories = {(finding.line, finding.category) for finding in findings}
    assert (1, "identifying-local-reference") in categories
    assert (2, "identifying-local-reference") in categories


def test_scan_text_allows_documentation_ranges_and_placeholders():
    text = "\n".join(
        [
            "example router uses 192.0.2.10 per RFC 5737",
            "run with token = <your-token> and env = <path-to-env>",
            "profile at C:" + "\\Users\\" + "<path-to-env>" + " documented",
            "dashboard docs at homeassistant.local:8123 for example",
        ]
    )
    assert scan_text("docs.md", text) == []


def test_scan_paths_rejects_credential_and_generated_files(tmp_path):
    env_file = tmp_path / ".env.local"
    env_file.write_text("API_TOKEN = '" + _credential_literal() + "'\n", encoding="utf-8")
    cache_dir = tmp_path / "__pycache__"
    cache_dir.mkdir()
    junk = cache_dir / "module.cpython-314.pyc"
    junk.write_bytes(b"\x00\x01binary")
    findings = scan_paths([env_file, junk])
    categories = {(finding.path, finding.category) for finding in findings}
    assert (str(env_file), "credential-file") in categories
    assert (str(junk), "generated-artifact") in categories
