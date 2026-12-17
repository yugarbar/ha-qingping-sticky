r"""Rebuild the patched `qingping` integration from a pinned Home Assistant tag.

By default this script is build-only: it downloads the upstream `qingping`
component for the requested tag, applies the sleepy-device patch, materializes
the public release metadata (manifest, license headers, translations, brand
icons), and
writes the result to the target directory without touching any running
instance:

    python refresh_qingping_patch.py --version 2026.12.2 --output builds/2026.12.2/qingping

Pass --deploy to write the built component to a running Home Assistant's
/config/custom_components/qingping through the HASS Configurator file API.
Every deployed file is verified byte-for-byte via HA own file.read_file
service. --deploy reads HASS_URL / HASS_TOKEN from the selected .env file and
fails when they are missing; a build-only run never requires a token.

The upstream files are cached under _cache/<tag>/, so once a version has been
downloaded successfully the script also works with no internet connection
(--offline). A cached copy is only reused when a sidecar SHA-256 manifest
(_cache/<tag>/qingping.sha256.json) validates every upstream file; a stale or
corrupted cache is redownloaded, or fails clearly with --offline, instead of
being used silently. A tag that does not exist upstream is an error: the
script never silently builds from a different branch, so upstream drift can
never change the declared baseline.

Options:
    --version VER   build this HA tag (required unless --deploy detects it)
    --output PATH   target `qingping` component directory, not its parent
                    (default: builds/<tag>/qingping beside this script).
                    Targets overlapping the checked-in component, the
                    repository checkout, or any .git content are refused
                    before removal
    --env PATH      .env file with HASS_URL / HASS_TOKEN
                    (default: .env beside this script; only read for --deploy)
    --deploy        deploy the built component to the running HA instance
    --host HOST     HA host (default: from HASS_URL)
    --port PORT     HA port (default: from HASS_URL, else 8123)
    --config-port   HASS Configurator port (default: 3218)
    --force-download  ignore the local cache and re-download from GitHub
    --offline       use only the local cache, never touch the network
    --dry-run / --no-deploy  accepted for compatibility; builds are local
                    unless --deploy is given, so these have no effect
"""
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Yuriy78

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
PATCHER = HERE / "patch_qingping_sleepy_device.py"
CACHE_ROOT = HERE / "_cache"
# Sidecar SHA-256 manifest for a cached tag; lives beside the cached payload
# directory so it can never leak into a build.
CACHE_SIDECAR = "qingping.sha256.json"
# The checked-in public payload this project ships; its translations are the
# canonical release material.
PUBLIC_COMPONENT = HERE / "custom_components" / "qingping"
# Files downloaded from the upstream Home Assistant tag. "coordinator.py" is
# not upstream (it is created by the patcher) and "translations/en.json" is
# copied from the checked-in public component; both still deploy.
UPSTREAM_FILES = (
    "__init__.py",
    "sensor.py",
    "binary_sensor.py",
    "config_flow.py",
    "const.py",
    "device.py",
    "manifest.json",
    "strings.json",
)
PUBLIC_FILES = UPSTREAM_FILES + ("coordinator.py", "translations/en.json")
# The committed brand directory with the official HACS icon payload; copied
# verbatim into every build so the icon is never regenerated or resized.
PUBLIC_BRAND_DIR = PUBLIC_COMPONENT / "brand"
BRAND_FILES = ("brand/icon.png", "brand/icon@2x.png")
# Python files that receive the Apache license header, and the subset whose
# behavior was modified for Qingping Sticky (they also carry the change notice).
HEADER_FILES = (
    "__init__.py",
    "binary_sensor.py",
    "config_flow.py",
    "const.py",
    "coordinator.py",
    "device.py",
    "sensor.py",
)
MODIFIED_FILES = frozenset(
    {"__init__.py", "binary_sensor.py", "const.py", "coordinator.py", "sensor.py"}
)
APACHE_SPDX = "# SPDX-License-Identifier: Apache-2.0"
MODIFIED_MARKER = "# Modified for Qingping Sticky; see NOTICE."
# Exact key order and public values of the shipped manifest.json.
MANIFEST_KEYS = (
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
)
PUBLIC_MANIFEST = {
    "name": "Qingping Sticky",
    "codeowners": ["@yugarbar"],
    "documentation": "https://github.com/yugarbar/ha-qingping-sticky#readme",
    "issue_tracker": "https://github.com/yugarbar/ha-qingping-sticky/issues",
    "requirements": ["qingping-ble>=1.3.0"],
    "version": "1.0.0",
}
MIRRORS = (
    "https://raw.githubusercontent.com/home-assistant/core/{tag}/homeassistant/components/qingping/{name}",
    "https://cdn.jsdelivr.net/gh/home-assistant/core@{tag}/homeassistant/components/qingping/{name}",
)
DEFAULT_ENV = HERE / ".env"


class TagNotFound(Exception):
    """The requested HA tag does not exist upstream (HTTP 404)."""


class HttpNotFound(Exception):
    """A single HTTP request returned 404."""


def read_env(path: pathlib.Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if "=" in line and not line.startswith("#"):
            key, _, val = line.partition("=")
            values[key.strip()] = val.strip()
    return values


def direct_http(
    host: str,
    port: int,
    path: str,
    method: str,
    body: bytes | None,
    ctype: str,
    token: str | None,
    timeout: float,
) -> tuple[str, bytes] | None:
    """Plain HTTP; returns None when the host is not directly reachable."""
    try:
        sock = socket.create_connection((host, port), timeout=5)
        sock.close()
    except OSError:
        return None
    req = urllib.request.Request(
        f"http://{host}:{port}{path}", data=body, method=method
    )
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    if body is not None:
        req.add_header("Content-Type", ctype)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = resp.read()
            status = f"HTTP/1.1 {resp.status} {resp.reason}"
            return status, payload
    except Exception:
        return None


def tailscale_http(
    host: str,
    port: int,
    path: str,
    method: str = "GET",
    body: bytes | None = None,
    ctype: str = "application/json",
    token: str | None = None,
    timeout: float = 45.0,
) -> tuple[str, bytes]:
    """HTTP through `tailscale nc` (used when the LAN port is firewalled)."""
    proc = subprocess.Popen(
        ["tailscale", "nc", host, str(port)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    head = f"{method} {path} HTTP/1.1\r\nHost: {host}:{port}\r\n"
    head += "User-Agent: Mozilla/5.0\r\nConnection: close\r\n"
    if token:
        head += f"Authorization: Bearer {token}\r\n"
    if body is not None:
        head += f"Content-Type: {ctype}\r\nContent-Length: {len(body)}\r\n"
    head += "\r\n"
    proc.stdin.write(head.encode() + (body or b""))
    proc.stdin.flush()
    chunks: list[bytes] = []
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            chunk = proc.stdout.read1(65536)
        except AttributeError:
            chunk = proc.stdout.read(1)
        if not chunk:
            break
        chunks.append(chunk)
    try:
        proc.stdin.close()
    except Exception:
        pass
    try:
        proc.wait(timeout=3)
    except Exception:
        proc.kill()
    raw = b"".join(chunks)
    head_bytes, _, body_bytes = raw.partition(b"\r\n\r\n")
    return head_bytes.decode("utf-8", "replace"), body_bytes


class Transport:
    """Sends HTTP directly when possible, otherwise through the Tailscale tunnel."""

    def __init__(self, host: str, port: int, token: str | None = None):
        self.host = host
        self.port = port
        self.token = token
        self.mode = "unknown"

    def request(
        self,
        path: str,
        method: str = "GET",
        body: bytes | None = None,
        ctype: str = "application/json",
        timeout: float = 45.0,
    ) -> tuple[str, bytes]:
        if self.mode in ("direct", "tailscale"):
            if self.mode == "direct":
                result = direct_http(
                    self.host, self.port, path, method, body, ctype, self.token, timeout
                )
                if result is not None:
                    return result
                print("  (direct connection failed, switching to tailscale nc)")
                self.mode = "tailscale"
            head, payload = tailscale_http(
                self.host,
                self.port,
                path,
                method=method,
                body=body,
                ctype=ctype,
                token=self.token,
                timeout=timeout,
            )
            return head, payload
        result = direct_http(
            self.host, self.port, path, method, body, ctype, self.token, timeout
        )
        if result is not None:
            self.mode = "direct"
            return result
        print(f"  {self.host}:{self.port} not directly reachable, using `tailscale nc`")
        self.mode = "tailscale"
        return tailscale_http(
            self.host,
            self.port,
            path,
            method=method,
            body=body,
            ctype=ctype,
            token=self.token,
            timeout=timeout,
        )


def json_tail(payload: bytes) -> dict:
    """Parse a JSON response body that may be preceded by non-JSON noise."""
    text = payload.decode("utf-8", "replace").strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    for index, char in enumerate(text):
        if char not in "{[":
            continue
        try:
            return json.loads(text[index:])
        except json.JSONDecodeError:
            continue
    raise ValueError(f"no JSON object in response: {text[:200]!r}")


# --- GitHub download: three independent transports -------------------------------
# Each fetcher uses a different network path (direct without proxies, the
# system proxy settings, curl.exe), so a misconfigured or stale local proxy
# does not break the download entirely.


def _fetch_direct(url: str) -> str:
    """urllib with proxies explicitly disabled."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        return opener.open(req, timeout=40).read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise HttpNotFound(url) from exc
        raise


def _fetch_proxied(url: str) -> str:
    """urllib with the system/WinINET proxy settings."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        return urllib.request.urlopen(req, timeout=40).read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise HttpNotFound(url) from exc
        raise


def _fetch_curl(url: str) -> str:
    """curl.exe: independent of Python proxy handling."""
    result = subprocess.run(
        ["curl.exe", "-sS", "--fail", "--max-time", "40", "-A", "Mozilla/5.0", url],
        capture_output=True,
        timeout=70,
    )
    if result.returncode == 0:
        return result.stdout.decode("utf-8")
    stderr = result.stderr.decode("utf-8", "replace")[:200]
    if result.returncode == 22 and "404" in stderr:
        raise HttpNotFound(url) from None
    raise RuntimeError(f"curl exit {result.returncode}: {stderr}")


FETCHERS = (
    ("direct (no proxy)", _fetch_direct),
    ("system proxy", _fetch_proxied),
    ("curl.exe", _fetch_curl),
)


def fetch_with_fallback(url: str) -> tuple[str, str]:
    """Try every transport until one succeeds. Returns (text, transport name)."""
    errors: list[str] = []
    for name, fetcher in FETCHERS:
        try:
            return fetcher(url), name
        except HttpNotFound:
            raise
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}: {exc}")
    raise RuntimeError("; ".join(errors))


def fetch_component_file(tag: str, name: str) -> tuple[str, str]:
    """Fetch one component file, trying every mirror and every transport.

    Raises TagNotFound when all mirrors report 404 (the tag does not exist),
    and RuntimeError when the failure is a network problem.
    """
    network_errors: list[str] = []
    for template in MIRRORS:
        url = template.format(tag=tag, name=name)
        try:
            return fetch_with_fallback(url)
        except HttpNotFound:
            continue
        except RuntimeError as exc:
            network_errors.append(str(exc))
    if network_errors:
        raise RuntimeError(
            f"cannot download {tag}/{name}: {network_errors[-1]}"
        ) from None
    raise TagNotFound(f"{tag}/{name}")


def _sha256_file(path: pathlib.Path) -> str:
    """Hex SHA-256 of a file's bytes."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_cache_manifest(tag: str) -> None:
    """Record the SHA-256 of every cached upstream file beside the payload."""
    cache_dir = CACHE_ROOT / tag / "qingping"
    hashes = {name: _sha256_file(cache_dir / name) for name in UPSTREAM_FILES}
    (CACHE_ROOT / tag / CACHE_SIDECAR).write_text(
        json.dumps(hashes, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def cache_valid(tag: str) -> bool:
    """True when the cached upstream copy matches its sidecar SHA-256 manifest.

    A legacy cache without the manifest, a payload with missing or extra
    files, an empty file, and any hash mismatch are all invalid: a cache that
    cannot be proven to match what was downloaded must never be used
    silently.
    """
    cache_dir = CACHE_ROOT / tag / "qingping"
    sidecar = CACHE_ROOT / tag / CACHE_SIDECAR
    if not cache_dir.is_dir() or not sidecar.is_file():
        return False
    try:
        recorded = json.loads(sidecar.read_text(encoding="utf-8"))
        present = {entry.name for entry in cache_dir.iterdir()}
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(recorded, dict) or set(recorded) != set(UPSTREAM_FILES):
        return False
    if present != set(UPSTREAM_FILES):
        return False
    for name in UPSTREAM_FILES:
        path = cache_dir / name
        try:
            if path.stat().st_size == 0 or _sha256_file(path) != recorded[name]:
                return False
        except OSError:
            return False
    return True


def ensure_safe_output_target(outdir: pathlib.Path) -> None:
    """Refuse output targets whose removal would destroy repository content.

    Called immediately before the destructive removal of an existing output
    directory: an --output typo such as the checked-in public component, the
    repository/script root, a path inside .git, or a directory holding a .git
    checkout must be rejected before anything is deleted. Ordinary build
    output under builds/ (the documented default location) and temporary
    directories outside the repository stay accepted.
    """
    target = outdir.resolve()
    repo = HERE.resolve()
    payload = PUBLIC_COMPONENT.resolve()
    builds = (repo / "builds").resolve()

    def within(path: pathlib.Path, base: pathlib.Path) -> bool:
        """True when path equals base or lies anywhere under it."""
        return path == base or base in path.parents

    def refuse(reason: str) -> None:
        raise SystemExit(
            f"refusing unsafe output target {outdir}: {reason}.\n"
            "Pass a dedicated build directory such as builds/<tag>/qingping "
            "or a temporary directory instead."
        )

    if target == payload:
        refuse("it is the checked-in public component directory")
    if target == repo:
        refuse("it is the repository/script root")
    if any(part.casefold() == ".git" for part in target.parts):
        refuse("it lies inside a .git directory")
    if within(target, payload) or within(payload, target):
        refuse("it overlaps the checked-in public component")
    if (within(target, repo) or within(repo, target)) and not within(target, builds):
        refuse("it overlaps the repository checkout and is not under builds/")
    if target.is_dir():
        try:
            has_git_marker = any(target.rglob(".git"))
        except OSError:
            refuse("it cannot be inspected for nested .git checkouts")
        if has_git_marker:
            refuse("it contains a .git entry (a nested repository checkout)")


def _compile_check(outdir: pathlib.Path) -> None:
    """Fail early if any Python file is syntactically broken."""
    for path in sorted(outdir.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        try:
            compile(source, path.name, "exec")
        except SyntaxError as exc:
            raise SystemExit(f"{path.name} does not compile: {exc}") from exc


def download_component(
    tag: str, outdir: pathlib.Path, force: bool = False, offline: bool = False
) -> str:
    """Fetch the upstream qingping component for the given HA tag (with cache).

    The cache is only reused when its sidecar SHA-256 manifest validates every
    upstream file. Anything stale or corrupted triggers a fresh download
    (online) or a clear failure (--offline) instead of silent drift, and only
    validated upstream files are ever copied into the output.
    """
    cache_dir = CACHE_ROOT / tag / "qingping"
    sidecar = CACHE_ROOT / tag / CACHE_SIDECAR
    if not force and cache_valid(tag):
        print(f"  using integrity-validated cached upstream copy: {cache_dir}")
    else:
        if offline:
            raise SystemExit(
                f"offline mode: the cached copy for {tag} in {cache_dir} is "
                "missing or failed integrity validation; run online once to "
                "redownload it"
            )
        if cache_dir.exists() or sidecar.exists():
            print(f"  cached copy for {tag} is incomplete or stale, redownloading")
        if cache_dir.exists():
            shutil.rmtree(cache_dir)
        if sidecar.exists():
            sidecar.unlink()
        cache_dir.mkdir(parents=True, exist_ok=True)
        for name in UPSTREAM_FILES:
            try:
                data, transport = fetch_component_file(tag, name)
                print(f"  fetched {name} ({len(data)} bytes) via {transport}")
            except RuntimeError as exc:
                raise SystemExit(
                    f"\nDownload failed: {exc}\n"
                    "All download transports failed. This is a network problem, not a patch problem.\n"
                    "If a local VPN/proxy is configured but not running, start it, or retry with:\n"
                    "    python refresh_qingping_patch.py --offline\n"
                    "if this version was downloaded before (the upstream files are cached).",
                ) from exc
            (cache_dir / name).write_text(data, encoding="utf-8", newline="\n")
        _write_cache_manifest(tag)
    ensure_safe_output_target(outdir)
    if outdir.exists():
        shutil.rmtree(outdir)
    outdir.mkdir(parents=True)
    for name in UPSTREAM_FILES:
        shutil.copyfile(cache_dir / name, outdir / name)
    return tag


def apply_patch(outdir: pathlib.Path) -> None:
    """Run the sleepy-device patcher against the downloaded component."""
    result = subprocess.run(
        [sys.executable, str(PATCHER), str(outdir)], capture_output=True, text=True
    )
    print(result.stdout.strip())
    if result.returncode != 0:
        raise SystemExit(f"patcher failed:\n{result.stderr}")
    _compile_check(outdir)


def _materialize_manifest(path: pathlib.Path) -> None:
    """Rewrite the upstream manifest with the exact public release metadata."""
    manifest = json.loads(path.read_text(encoding="utf-8"))
    unexpected = sorted(set(manifest) - set(MANIFEST_KEYS) - {"quality_scale"})
    if unexpected:
        raise ValueError(f"unexpected upstream manifest keys: {unexpected}")
    manifest.pop("quality_scale", None)
    manifest.update(PUBLIC_MANIFEST)
    ordered = {key: manifest[key] for key in MANIFEST_KEYS}
    path.write_text(
        json.dumps(ordered, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _insert_license_header(path: pathlib.Path) -> None:
    """Insert the Apache SPDX header (and change notice) after the docstring."""
    text = path.read_text(encoding="utf-8")
    if APACHE_SPDX in text:
        print(f"  skip {path.name}: license header present")
        return
    tree = ast.parse(text)
    first = tree.body[0]
    docstring_end = first.end_lineno if isinstance(first, ast.Expr) else 0
    header = [APACHE_SPDX]
    if path.name in MODIFIED_FILES:
        header.append(MODIFIED_MARKER)
    lines = text.splitlines()
    lines[docstring_end:docstring_end] = header
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"  added license header to {path.name}")


def materialize_public_component(outdir: pathlib.Path) -> None:
    """Apply the exact public manifest, license headers, and translations."""
    print("materializing public release metadata")
    _materialize_manifest(outdir / "manifest.json")
    for name in HEADER_FILES:
        _insert_license_header(outdir / name)
    translations = outdir / "translations"
    translations.mkdir(exist_ok=True)
    shutil.copyfile(
        PUBLIC_COMPONENT / "translations" / "en.json",
        translations / "en.json",
    )
    (outdir / "brand").mkdir(exist_ok=True)
    for name in BRAND_FILES:
        shutil.copyfile(PUBLIC_COMPONENT / name, outdir / name)


def build_component(
    tag: str, outdir: pathlib.Path, *, force: bool = False, offline: bool = False
) -> str:
    """Download, patch, and materialize the public component for `tag`."""
    download_component(tag, outdir, force=force, offline=offline)
    print("applying sleepy-device patch")
    apply_patch(outdir)
    materialize_public_component(outdir)
    _compile_check(outdir)
    return tag


class Configurator:
    """Client for the HASS Configurator file API (writes into the HA /config volume)."""

    def __init__(self, transport: Transport, port: int):
        # the configurator listens on its own port, so it needs its own transport
        self.transport = Transport(transport.host, port, transport.token)
        self.port = port

    def _request(
        self, path: str, method: str = "GET", body: bytes | None = None
    ) -> dict:
        head, payload = self.transport.request(
            path, method=method, body=body, ctype="application/x-www-form-urlencoded"
        )
        try:
            return json_tail(payload)
        except ValueError:
            return {"error": True, "message": payload.decode("utf-8", "replace")[:200]}

    def save(self, filename: str, text: str) -> dict:
        form = urllib.parse.urlencode({"filename": filename, "text": text})
        return self._request("/api/save", method="POST", body=form.encode())

    def delete(self, filename: str) -> dict:
        form = urllib.parse.urlencode({"filename": filename, "path": filename})
        return self._request("/api/delete", method="POST", body=form.encode())


def deploy(hass: Transport, configurator: Configurator, outdir: pathlib.Path) -> bool:
    """Deploy to /config and verify byte-for-byte through HA own file.read_file."""
    ok = True
    for name in PUBLIC_FILES:
        text = (outdir / name).read_text(encoding="utf-8")
        resp = configurator.save(f"custom_components/qingping/{name}", text)
        if resp.get("error"):
            print(f"  SAVE FAILED {name}: {resp.get('message')}")
            ok = False
            continue
        # the configurator caps its own reads at 6200 bytes, so verify through a
        # JSON wrapper in www/ (inside the HA allowlist) that HA reads back in full.
        probe = f"www/zz_verify_{name.replace('/', '_').replace('.', '_')}.json"
        configurator.save(probe, json.dumps({"content": text}))
        body = json.dumps({"file_name": probe, "file_encoding": "JSON"})
        head, payload = hass.request(
            "/api/services/file/read_file?return_response",
            method="POST",
            body=body.encode(),
        )
        try:
            parsed = json_tail(payload)
            got = parsed["service_response"]["data"]["content"]
        except Exception as exc:  # noqa: BLE001
            print(f"  VERIFY ERROR {name}: {exc}")
            got = None
        configurator.delete(probe)
        if got == text:
            print(f"  OK {name} ({len(text)} bytes)")
        else:
            print(
                f"  MISMATCH {name}: sent {len(text)} bytes, read back {len(got or b'')}"
            )
            ok = False
    return ok


def _target(args: argparse.Namespace, env: dict[str, str]) -> tuple[str, int]:
    """Resolve the HA host/port from CLI overrides and HASS_URL."""
    url = env.get("HASS_URL", "")
    authority = re.sub(r"^https?://", "", url)
    host, _, port_text = authority.partition(":")
    host = args.host or host or "homeassistant.local"
    port = args.port or int(port_text or 8123)
    return host, port


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--version",
        default=None,
        help="build this HA tag (required unless --deploy detects it)",
    )
    parser.add_argument(
        "--output",
        default=None,
        metavar="PATH",
        help="target qingping component directory, not its parent "
        "(default: builds/<tag>/qingping beside this script)",
    )
    parser.add_argument(
        "--env",
        default=str(DEFAULT_ENV),
        help=".env file with HASS_URL/HASS_TOKEN (only read for --deploy)",
    )
    parser.add_argument("--host", default=None, help="HA host (default: from HASS_URL)")
    parser.add_argument(
        "--port", type=int, default=None, help="HA port (default: from HASS_URL)"
    )
    parser.add_argument(
        "--config-port", type=int, default=3218, help="HASS Configurator port"
    )
    parser.add_argument(
        "--deploy",
        action="store_true",
        help="deploy the built component to the running HA instance",
    )
    parser.add_argument(
        "--dry-run",
        "--no-deploy",
        action="store_true",
        help="accepted for compatibility; builds are local unless "
        "--deploy is given, so this has no effect",
    )
    parser.add_argument(
        "--force-download",
        action="store_true",
        help="ignore the local cache and re-download from GitHub",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="use only the local cache, never touch the network",
    )
    args = parser.parse_args()

    env: dict[str, str] = {}
    hass: Transport | None = None
    if args.deploy:
        # credentials are required before any work happens on a deploy run
        env = read_env(pathlib.Path(args.env))
        if not env.get("HASS_TOKEN"):
            print(f"no HASS_TOKEN found in {args.env}; --deploy requires a token")
            return 1

    version = args.version
    if version is None:
        if not args.deploy:
            print(
                "no --version given: pass --version TAG to build a pinned tag, "
                "or --deploy to build for the running HA version"
            )
            return 2
        host, port = _target(args, env)
        hass = Transport(host, port, env["HASS_TOKEN"])
        version = json_tail(hass.request("/api/config")[1])["version"]
        print(f"HA host: {host}:{port}  running version: {version}")

    print(f"building for version: {version}")
    outdir = (
        pathlib.Path(args.output)
        if args.output
        else HERE / "builds" / version / "qingping"
    )
    build_component(version, outdir, force=args.force_download, offline=args.offline)

    if not args.deploy:
        print(f"build complete (no deploy). Component is at {outdir}")
        return 0

    if hass is None:
        host, port = _target(args, env)
        hass = Transport(host, port, env["HASS_TOKEN"])

    configurator = Configurator(hass, args.config_port)
    print(
        f"deploying to /config/custom_components/qingping via {hass.host}:{args.config_port}"
    )
    if not deploy(hass, configurator, outdir):
        print("verification failed")
        return 1
    print()
    print("done. Now restart Home Assistant so the patched integration is loaded.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
