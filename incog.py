#!/usr/bin/env python3
"""Set up Incog on this PC and boot it locally.

Requires Python 3.8+. Downloads a portable Node.js 22 only if this machine
does not already have Node 18.18+. Then runs npm ci and npm start.

    python incog.py

Flags:
    --no-browser    Do not open a browser
    --skip-install  Skip npm ci if node_modules is already present
    --port 3000     Listen port (default 3000)
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import ssl
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser
import zipfile
from pathlib import Path

MIN_NODE = (18, 18, 0)
NODE_MAJOR = 22
DIST_INDEX = "https://nodejs.org/dist/index.json"
UA = "IncogLocalSetup/1.0"
ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / ".incog-node"


def log(message: str) -> None:
    print(message, flush=True)


def die(message: str, code: int = 1) -> None:
    print(f"error: {message}", file=sys.stderr, flush=True)
    raise SystemExit(code)


def parse_args(argv: list[str]) -> dict:
    port = 3000
    no_browser = False
    skip_install = False
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("-h", "--help"):
            print(__doc__.strip())
            raise SystemExit(0)
        if arg == "--no-browser":
            no_browser = True
        elif arg == "--skip-install":
            skip_install = True
        elif arg == "--port":
            i += 1
            if i >= len(argv):
                die("--port needs a number")
            port = int(argv[i])
        elif arg.startswith("--port="):
            port = int(arg.split("=", 1)[1])
        else:
            die(f"unknown argument: {arg}")
        i += 1
    if port < 1 or port > 65535:
        die("port must be 1-65535")
    return {"port": port, "no_browser": no_browser, "skip_install": skip_install}


def parse_node_version(raw: str) -> tuple[int, int, int] | None:
    match = re.search(r"v?(\d+)\.(\d+)\.(\d+)", raw)
    if not match:
        return None
    return tuple(int(part) for part in match.groups())  # type: ignore[return-value]


def version_ok(version: tuple[int, int, int] | None) -> bool:
    return bool(version) and version >= MIN_NODE


def run_capture(cmd: list[str], env: dict[str, str] | None = None) -> str:
    try:
        proc = subprocess.run(
            cmd,
            check=False,
            capture_output=True,
            text=True,
            env=env,
        )
    except OSError:
        return ""
    return (proc.stdout or proc.stderr or "").strip()


def node_version_from(node_bin: str, env: dict[str, str] | None = None) -> tuple[int, int, int] | None:
    return parse_node_version(run_capture([node_bin, "-v"], env=env))


def http_get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    context = ssl.create_default_context()
    with urllib.request.urlopen(req, context=context, timeout=120) as resp:
        return resp.read()


def http_download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    context = ssl.create_default_context()
    log(f"Downloading {url}")
    with urllib.request.urlopen(req, context=context, timeout=120) as resp, dest.open("wb") as out:
        shutil.copyfileobj(resp, out)


def system_tag() -> tuple[str, str, str]:
    system = platform.system().lower()
    machine = platform.machine().lower()
    if machine in ("amd64", "x86_64"):
        arch = "x64"
    elif machine in ("arm64", "aarch64"):
        arch = "arm64"
    else:
        die(f"unsupported CPU: {machine}")
    if system == "windows":
        return "win", arch, "zip"
    if system == "darwin":
        return "darwin", arch, "tar.gz"
    if system == "linux":
        return "linux", arch, "tar.gz"
    die(f"unsupported OS: {system}")
    raise AssertionError


def latest_node_version() -> str:
    log("Looking up the latest Node.js 22 from nodejs.org")
    try:
        payload = json.loads(http_get(DIST_INDEX).decode("utf-8"))
    except (urllib.error.URLError, json.JSONDecodeError, TimeoutError) as exc:
        die(f"could not read nodejs.org version list: {exc}")
    for entry in payload:
        version = str(entry.get("version") or "").lstrip("v")
        parsed = parse_node_version(version)
        if parsed and parsed[0] == NODE_MAJOR:
            return version
    die("nodejs.org did not list a Node 22 build")
    raise AssertionError


def portable_bins(root: Path) -> tuple[str, str] | None:
    if os.name == "nt":
        node = root / "node.exe"
        npm = root / "npm.cmd"
    else:
        node = root / "bin" / "node"
        npm = root / "bin" / "npm"
    if node.is_file() and npm.is_file():
        return str(node), str(npm)
    return None


def find_extracted_root(dest: Path) -> Path:
    children = [p for p in dest.iterdir() if p.is_dir() and p.name.startswith("node-")]
    if len(children) == 1:
        return children[0]
    return dest


def install_portable_node() -> tuple[str, str]:
    existing = portable_bins(RUNTIME)
    if existing and version_ok(node_version_from(existing[0])):
        log(f"Using cached Node at {RUNTIME}")
        return existing

    os_id, arch, ext = system_tag()
    version = latest_node_version()
    filename = f"node-v{version}-{os_id}-{arch}.{ext}"
    url = f"https://nodejs.org/dist/v{version}/{filename}"
    archive = ROOT / ".cache" / filename
    http_download(url, archive)

    if RUNTIME.exists():
        shutil.rmtree(RUNTIME)
    RUNTIME.mkdir(parents=True, exist_ok=True)
    log(f"Extracting {archive.name}")
    if ext == "zip":
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(RUNTIME)
    else:
        with tarfile.open(archive, "r:gz") as tf:
            tf.extractall(RUNTIME)

    extracted = find_extracted_root(RUNTIME)
    if extracted != RUNTIME:
        for item in extracted.iterdir():
            shutil.move(str(item), str(RUNTIME / item.name))
        shutil.rmtree(extracted, ignore_errors=True)

    bins = portable_bins(RUNTIME)
    if not bins or not version_ok(node_version_from(bins[0])):
        die("portable Node install did not produce a working node binary")
    log(f"Installed Node {node_version_from(bins[0])} into {RUNTIME}")
    return bins


def resolve_node() -> tuple[str, str, dict[str, str]]:
    env = os.environ.copy()
    path_node = shutil.which("node")
    path_npm = shutil.which("npm") or shutil.which("npm.cmd")
    if path_node and path_npm and version_ok(node_version_from(path_node)):
        log(f"Using system Node {run_capture([path_node, '-v'])}")
        return path_node, path_npm, env

    node, npm = install_portable_node()
    bindir = str(Path(node).parent)
    env["PATH"] = bindir + os.pathsep + env.get("PATH", "")
    env["npm_config_update_notifier"] = "false"
    return node, npm, env


def npm_ci(npm: str, env: dict[str, str], skip: bool) -> None:
    modules = ROOT / "node_modules"
    lock = ROOT / "package-lock.json"
    if skip and modules.is_dir():
        log("Skipping npm ci (--skip-install)")
        return
    log("Installing npm packages (npm ci)")
    cmd = [npm, "ci"] if lock.is_file() else [npm, "install"]
    if os.name == "nt" and npm.lower().endswith(".cmd"):
        cmd = ["cmd", "/c"] + cmd
    proc = subprocess.run(cmd, cwd=str(ROOT), env=env)
    if proc.returncode != 0:
        die("npm install failed")


def wait_and_open(port: int) -> None:
    url = f"http://127.0.0.1:{port}/health"
    site = f"http://127.0.0.1:{port}/"
    for _ in range(80):
        try:
            urllib.request.urlopen(url, timeout=1)
            log(f"Opening {site}")
            webbrowser.open(site)
            return
        except OSError:
            time.sleep(0.25)
    log("Server did not become ready in time; open the URL yourself.")


def start_incog(npm: str, env: dict[str, str], port: int, no_browser: bool) -> None:
    env = dict(env)
    env["HOST"] = "0.0.0.0"
    env["PORT"] = str(port)
    env["NODE_ENV"] = env.get("NODE_ENV") or "production"
    if not no_browser:
        threading.Thread(target=wait_and_open, args=(port,), daemon=True).start()
    log(f"Starting Incog at http://127.0.0.1:{port}")
    log("Leave this window open. Press Ctrl+C to stop.")
    cmd = [npm, "start"]
    if os.name == "nt" and npm.lower().endswith(".cmd"):
        cmd = ["cmd", "/c"] + cmd
    try:
        proc = subprocess.run(cmd, cwd=str(ROOT), env=env)
    except KeyboardInterrupt:
        raise SystemExit(0) from None
    if proc.returncode:
        raise SystemExit(proc.returncode)


def main(argv: list[str] | None = None) -> None:
    if sys.version_info < (3, 8):
        die("Python 3.8 or newer is required")
    args = parse_args(argv if argv is not None else sys.argv[1:])
    if not (ROOT / "package.json").is_file() or not (ROOT / "server" / "index.js").is_file():
        die("run this file from the Incog repo (package.json and server/index.js missing)")
    os.chdir(ROOT)
    _node, npm, env = resolve_node()
    npm_ci(npm, env, args["skip_install"])
    start_incog(npm, env, args["port"], args["no_browser"])


if __name__ == "__main__":
    main()
