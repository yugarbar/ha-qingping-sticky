"""Release metadata, licensing, and runtime translation tests for Qingping Sticky."""
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Yuriy78

import ast
import json
import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
COMPONENT = REPO_ROOT / "custom_components" / "qingping"

MANIFEST_KEYS = [
    "domain",
    "name",
    "bluetooth",
    "categories",
    "codeowners",
    "config_flow",
    "connectivity",
    "dependencies",
    "documentation",
    "integration_type",
    "iot_class",
    "issue_tracker",
    "requirements",
    "version",
]

UPSTREAM_DERIVED_FILES = (
    "__init__.py",
    "binary_sensor.py",
    "config_flow.py",
    "const.py",
    "coordinator.py",
    "device.py",
    "sensor.py",
)

BEHAVIOR_MODIFIED_FILES = (
    "__init__.py",
    "binary_sensor.py",
    "const.py",
    "coordinator.py",
    "sensor.py",
)

APACHE_SPDX = "# SPDX-License-Identifier: Apache-2.0"
MODIFIED_MARKER = "# Modified for Qingping Sticky; see NOTICE."
MIT_SPDX = "# SPDX-License-Identifier: MIT"
COPYRIGHT_MARKER = "# Copyright (c) 2026 Yuriy78"


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _png_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{path.name} is not a PNG"
    assert data[12:16] == b"IHDR", f"{path.name} has no IHDR chunk"
    return (
        int.from_bytes(data[16:20], "big"),
        int.from_bytes(data[20:24], "big"),
    )


def _header_after_docstring(path: Path) -> list[str]:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    docstring = tree.body[0]
    assert isinstance(docstring, ast.Expr) and isinstance(docstring.value, ast.Constant)
    lines = (line.strip() for line in source.splitlines()[docstring.end_lineno :])
    return [line for line in lines if line]


def _leaf_paths(value, prefix: tuple = ()) -> set[tuple]:
    if isinstance(value, dict):
        paths: set[tuple] = set()
        for key, child in value.items():
            paths |= _leaf_paths(child, prefix + (key,))
        return paths
    return {prefix}


def test_manifest_contains_public_release_metadata():
    manifest = _read_json(COMPONENT / "manifest.json")
    assert manifest["domain"] == "qingping"
    assert manifest["name"] == "Qingping Sticky"
    assert manifest["codeowners"] == ["@yugarbar"]
    assert (
        manifest["documentation"]
        == "https://github.com/yugarbar/ha-qingping-sticky#readme"
    )
    assert (
        manifest["issue_tracker"]
        == "https://github.com/yugarbar/ha-qingping-sticky/issues"
    )
    assert manifest["version"] == "1.0.0"
    assert manifest["config_flow"] is True
    assert manifest["integration_type"] == "device"
    assert manifest["iot_class"] == "local_push"
    assert manifest["connectivity"] == ["bluetooth"]
    assert manifest["dependencies"] == ["bluetooth_adapters"]
    assert manifest["requirements"] == ["qingping-ble>=1.3.0"]
    assert manifest["bluetooth"] == [
        {"connectable": False, "local_name": "Qingping*"},
        {"connectable": False, "local_name": "Lee Guitars*"},
        {
            "connectable": False,
            "service_data_uuid": "0000fdcd-0000-1000-8000-00805f9b34fb",
        },
    ]
    assert manifest["categories"] == [
        "sensors.temperature_humidity",
        "sensors.air_quality",
    ]
    assert list(manifest) == MANIFEST_KEYS


def test_requirements_test_file_keeps_qingping_ble_pinned():
    lines = (
        (REPO_ROOT / "requirements-test.txt").read_text(encoding="utf-8").splitlines()
    )
    assert "qingping-ble==1.3.0" in lines


def test_manifest_does_not_claim_upstream_quality_scale():
    manifest = _read_json(COMPONENT / "manifest.json")
    assert "quality_scale" not in manifest


def test_brand_assets_follow_official_hacs_layout():
    logo = REPO_ROOT / "qingping-logo.png"
    icon = COMPONENT / "brand" / "icon.png"
    icon_2x = COMPONENT / "brand" / "icon@2x.png"
    assert logo.is_file()
    assert icon.is_file()
    assert icon_2x.is_file()
    assert _png_dimensions(logo) == (512, 512)
    assert _png_dimensions(icon_2x) == (512, 512)
    assert icon_2x.read_bytes() == logo.read_bytes()
    assert _png_dimensions(icon) == (256, 256)


def test_readmes_render_the_source_logo():
    markdown = "![Qingping Sticky](qingping-logo.png)"
    for name in ("README.md", "README.ru.md"):
        text = (REPO_ROOT / name).read_text(encoding="utf-8")
        assert markdown in text


def test_runtime_translation_contains_literal_english():
    translation_path = COMPONENT / "translations" / "en.json"
    assert translation_path.is_file()
    strings = _read_json(COMPONENT / "strings.json")
    translation = _read_json(translation_path)
    assert _leaf_paths(translation) == _leaf_paths(strings)
    assert "[%key:" not in translation_path.read_text(encoding="utf-8")
    assert translation["config"]["abort"]["already_configured"] == (
        "Device is already configured"
    )
    assert translation["config"]["abort"]["no_devices_found"] == "No devices found"
    assert translation["config"]["abort"]["not_supported"] == "Device not supported"
    assert translation["config"]["flow_title"] == "{name}"
    assert translation["config"]["step"]["bluetooth_confirm"]["description"] == (
        "Do you want to set up {name}?"
    )
    assert translation["config"]["step"]["user"]["data"]["address"] == "Device"
    assert translation["config"]["step"]["user"]["data_description"]["address"] == (
        "Select the Qingping device you want to set up"
    )
    assert translation["config"]["step"]["user"]["description"] == (
        "Pick a device to set up from the list of discovered devices"
    )


def test_hacs_metadata_targets_the_custom_integration():
    hacs_path = REPO_ROOT / "hacs.json"
    assert hacs_path.is_file()
    hacs = _read_json(hacs_path)
    assert list(hacs) == ["name", "content_in_root", "render_readme", "homeassistant"]
    assert hacs["name"] == "Qingping Sticky"
    assert hacs["content_in_root"] is False
    assert hacs["render_readme"] is True
    assert hacs["homeassistant"] == "2026.12.2"


def test_license_files_exist():
    license_path = REPO_ROOT / "LICENSE"
    license_mit_path = REPO_ROOT / "LICENSE-MIT"
    assert license_path.is_file()
    assert license_mit_path.is_file()
    license_text = license_path.read_text(encoding="utf-8")
    license_mit_text = license_mit_path.read_text(encoding="utf-8")
    assert "Apache License" in license_text
    assert "Version 2.0, January 2004" in license_text
    assert "http://www.apache.org/licenses/" in license_text
    assert "MIT License" in license_mit_text
    assert "Permission is hereby granted, free of charge" in license_mit_text
    assert "Copyright (c) 2026 Yuriy78" in license_mit_text


def test_notice_records_upstream_and_file_scope():
    notice_path = REPO_ROOT / "NOTICE"
    assert notice_path.is_file()
    notice = notice_path.read_text(encoding="utf-8")
    assert "Qingping Sticky" in notice
    assert "Copyright 2026 Yuriy78" in notice
    assert "https://github.com/yugarbar/ha-qingping-sticky" in notice
    assert "https://github.com/home-assistant/core" in notice
    assert "2026.12.2" in notice
    assert "Home Assistant Authors" in notice
    for name in BEHAVIOR_MODIFIED_FILES:
        assert name in notice, name
    for name in (
        "config_flow.py",
        "device.py",
        "manifest.json",
        "strings.json",
        "translations/en.json",
    ):
        assert name in notice, name
    assert "hacs.json" in notice
    assert "scripts/check_public_data.py" in notice
    assert "tests/test_public_release.py" in notice
    assert "tests/test_release_metadata.py" in notice
    assert "no comments" in notice


def test_python_source_headers_record_license_scope():
    for name in UPSTREAM_DERIVED_FILES:
        header = _header_after_docstring(COMPONENT / name)
        assert header[0] == APACHE_SPDX, name
        if name in BEHAVIOR_MODIFIED_FILES:
            assert header[1] == MODIFIED_MARKER, name
    for name in sorted(set(UPSTREAM_DERIVED_FILES) - set(BEHAVIOR_MODIFIED_FILES)):
        source = (COMPONENT / name).read_text(encoding="utf-8")
        assert "Modified for Qingping Sticky" not in source, name
    header = _header_after_docstring(Path(__file__))
    assert header[0] == MIT_SPDX
    assert header[1] == COPYRIGHT_MARKER


def _tracked_files() -> list[Path]:
    listing = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
    )
    names = (name.decode("utf-8") for name in listing.stdout.split(b"\x00") if name)
    return [REPO_ROOT / name for name in names]


def test_no_stale_standalone_identity_in_tracked_files():
    stale_lower = "yug" + "ar"
    stale_title = "Yug" + "ar"
    stale_pattern = re.compile(r"\b(?:" + stale_lower + "|" + stale_title + r")\b")
    repository_owner = "yug" + "arbar"
    assert not stale_pattern.search(repository_owner)
    assert stale_pattern.search(stale_lower)
    assert stale_pattern.search(stale_title)
    for path in _tracked_files():
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue  # not a UTF-8 text file
        matches = sorted(set(stale_pattern.findall(text)))
        assert not matches, f"{path.relative_to(REPO_ROOT)}: {matches}"
