"""Reproducibility tests for the Qingping release build pipeline."""
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Yugar

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import refresh_qingping_patch  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
PUBLIC_COMPONENT = REPO_ROOT / "custom_components" / "qingping"
PINNED_TAG = "2026.12.2"
MISSING_TAG = "0.0.0"


def _payload_files(root: Path) -> dict[str, bytes]:
    """Map every payload file (relative posix path) to its exact bytes."""
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    }


def test_upstream_build_is_reproducible_and_idempotent(tmp_path):
    outdir = tmp_path / "qingping"
    build = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "refresh_qingping_patch.py"),
            "--version",
            PINNED_TAG,
            "--output",
            str(outdir),
            "--force-download",
        ],
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
        timeout=600,
    )
    assert build.returncode == 0, build.stdout + build.stderr

    again = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "patch_qingping_sleepy_device.py"),
            str(outdir),
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert again.returncode == 0, again.stdout + again.stderr
    assert "nothing to patch" in again.stdout

    built = _payload_files(outdir)
    expected = _payload_files(PUBLIC_COMPONENT)
    assert sorted(built) == sorted(expected), (
        "file sets differ:"
        f" only-in-build={sorted(set(built) - set(expected))}"
        f" only-in-checked-in={sorted(set(expected) - set(built))}"
    )
    for name in sorted(expected):
        assert built[name] == expected[name], f"byte mismatch: {name}"


def test_missing_upstream_tag_never_falls_back_to_dev(tmp_path, monkeypatch):
    requested: list[str] = []

    def fake_fetch_component_file(tag: str, name: str) -> tuple[str, str]:
        requested.append(tag)
        if tag == MISSING_TAG:
            raise refresh_qingping_patch.TagNotFound(f"{tag}/{name}")
        return ("<simulated upstream file>", "fake transport")

    monkeypatch.setattr(
        refresh_qingping_patch, "fetch_component_file", fake_fetch_component_file
    )

    with pytest.raises(refresh_qingping_patch.TagNotFound):
        refresh_qingping_patch.build_component(MISSING_TAG, tmp_path / "qingping")

    assert requested, "the build never attempted the requested tag"
    assert set(requested) == {MISSING_TAG}, (
        f"the build fell back to other tags: {sorted(set(requested))}"
    )
