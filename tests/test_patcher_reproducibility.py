"""Reproducibility tests for the Qingping release build pipeline."""
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Yugar

from __future__ import annotations

import shutil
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


def _refresh_build(outdir: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "refresh_qingping_patch.py"),
            "--version",
            PINNED_TAG,
            "--output",
            str(outdir),
            *extra,
        ],
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
        timeout=600,
    )


def test_upstream_build_is_reproducible_and_idempotent(tmp_path, monkeypatch):
    expected = _payload_files(PUBLIC_COMPONENT)

    def assert_payload(outdir: Path, label: str) -> None:
        built = _payload_files(outdir)
        assert sorted(built) == sorted(expected), (
            f"{label}: file sets differ:"
            f" only-in-build={sorted(set(built) - set(expected))}"
            f" only-in-checked-in={sorted(set(expected) - set(built))}"
        )
        for name in sorted(expected):
            assert built[name] == expected[name], f"{label}: byte mismatch: {name}"

    outdir = tmp_path / "qingping"
    build = _refresh_build(outdir, "--force-download")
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

    assert_payload(outdir, "forced build")

    # The default cache-hit build (no --force-download) must reproduce the
    # exact same bytes; a stale or tampered cache may never be used silently.
    cached_out = tmp_path / "qingping-cached"
    cached = _refresh_build(cached_out)
    assert cached.returncode == 0, cached.stdout + cached.stderr
    assert_payload(cached_out, "cache-hit build")

    # A cache without integrity metadata (legacy layout) must be redownloaded
    # online instead of being used silently.
    real_cache = REPO_ROOT / "_cache" / PINNED_TAG / "qingping"
    monkeypatch.setattr(refresh_qingping_patch, "CACHE_ROOT", tmp_path / "cache")
    seed = tmp_path / "cache" / PINNED_TAG / "qingping"
    seed.mkdir(parents=True)
    for name in refresh_qingping_patch.UPSTREAM_FILES:
        shutil.copyfile(real_cache / name, seed / name)
    fetches: list[str] = []

    def fake_fetch(tag: str, name: str) -> tuple[str, str]:
        fetches.append(name)
        return (real_cache.joinpath(name).read_text(encoding="utf-8"), "fake transport")

    monkeypatch.setattr(refresh_qingping_patch, "fetch_component_file", fake_fetch)
    redownloaded = tmp_path / "qingping-redownload"
    refresh_qingping_patch.download_component(PINNED_TAG, redownloaded)
    assert sorted(fetches) == sorted(refresh_qingping_patch.UPSTREAM_FILES), (
        f"cache without integrity metadata was silently used: fetched={fetches}"
    )
    for name in refresh_qingping_patch.UPSTREAM_FILES:
        assert (redownloaded / name).read_bytes() == (real_cache / name).read_bytes()

    # A cache whose integrity sidecar exists but whose file bytes were
    # tampered with is equally invalid: offline it must fail clearly without
    # producing a build, online it must be redownloaded.
    (seed / "const.py").write_text("# tampered\n", encoding="utf-8", newline="\n")

    def forbidden_fetch(tag: str, name: str) -> tuple[str, str]:
        raise AssertionError("offline build must not fetch")

    monkeypatch.setattr(refresh_qingping_patch, "fetch_component_file", forbidden_fetch)
    offline_out = tmp_path / "qingping-offline"
    with pytest.raises(SystemExit) as excinfo:
        refresh_qingping_patch.download_component(PINNED_TAG, offline_out, offline=True)
    message = str(excinfo.value)
    assert "offline" in message and PINNED_TAG in message
    assert not offline_out.exists()

    monkeypatch.setattr(refresh_qingping_patch, "fetch_component_file", fake_fetch)
    fetches.clear()
    healed = tmp_path / "qingping-healed"
    refresh_qingping_patch.download_component(PINNED_TAG, healed)
    assert sorted(fetches) == sorted(refresh_qingping_patch.UPSTREAM_FILES), (
        f"tampered cache was silently used: fetched={fetches}"
    )
    for name in refresh_qingping_patch.UPSTREAM_FILES:
        assert (healed / name).read_bytes() == (real_cache / name).read_bytes()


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
