#!/usr/bin/env python3
"""Set up Incog on this PC and boot it locally.

Requires Python 3.8+ and Node.js already installed (18.18+).
Runs npm ci, then npm start.

    python incog.py

Flags:
    --no-browser    Do not open a browser
    --skip-install  Skip npm ci if node_modules is already present
    --port 3000     Listen port (default 3000)
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

MIN_NODE = (18, 18, 0)
ROOT = Path(__file__).resolve().parent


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


def run_capture(cmd: list[str]) -> str:
    try:
        proc = subprocess.run(cmd, check=False, capture_output=True, text=True)
    except OSError:
        return ""
    return (proc.stdout or proc.stderr or "").strip()


def npm_cmd(npm: str, args: list[str]) -> list[str]:
    cmd = [npm, *args]
    if os.name == "nt" and npm.lower().endswith(".cmd"):
        return ["cmd", "/c", *cmd]
    return cmd


def resolve_node() -> tuple[str, str]:
    node = shutil.which("node")
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    if not node or not npm:
        die("Node.js was not found on PATH. Install Node 18.18+ yourself, then retry.")
    version = parse_node_version(run_capture([node, "-v"]))
    if not version or version < MIN_NODE:
        found = run_capture([node, "-v"]) or "unknown"
        die(f"Node {found} is too old. Incog needs 18.18+.")
    log(f"Using installed Node {run_capture([node, '-v'])}")
    return node, npm


def npm_ci(npm: str, skip: bool) -> None:
    modules = ROOT / "node_modules"
    lock = ROOT / "package-lock.json"
    if skip and modules.is_dir():
        log("Skipping npm ci (--skip-install)")
        return
    log("Installing npm packages (npm ci)")
    cmd = npm_cmd(npm, ["ci"] if lock.is_file() else ["install"])
    proc = subprocess.run(cmd, cwd=str(ROOT))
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


def start_incog(npm: str, port: int, no_browser: bool) -> None:
    env = os.environ.copy()
    env["HOST"] = "0.0.0.0"
    env["PORT"] = str(port)
    env["NODE_ENV"] = env.get("NODE_ENV") or "production"
    if not no_browser:
        threading.Thread(target=wait_and_open, args=(port,), daemon=True).start()
    log(f"Starting Incog at http://127.0.0.1:{port}")
    log("Leave this window open. Press Ctrl+C to stop.")
    cmd = npm_cmd(npm, ["start"])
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
    _node, npm = resolve_node()
    npm_ci(npm, args["skip_install"])
    start_incog(npm, args["port"], args["no_browser"])


if __name__ == "__main__":
    main()
