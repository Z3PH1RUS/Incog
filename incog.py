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
GUI = False


def log(message: str) -> None:
    print(message, flush=True)


def alert(title: str, message: str, error: bool = False) -> None:
    if not GUI:
        stream = sys.stderr if error else sys.stdout
        print(message, file=stream, flush=True)
        return
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    if error:
        messagebox.showerror(title, message)
    else:
        messagebox.showinfo(title, message)
    root.destroy()


def die(message: str, code: int = 1) -> None:
    alert("Incog", message, error=True)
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


def git_bin() -> str | None:
    found = shutil.which("git") or shutil.which("git.exe")
    if found:
        return found
    for candidate in (
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "cmd" / "git.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Git" / "cmd" / "git.exe",
        Path(os.environ.get("LocalAppData", "")) / "Programs" / "Git" / "cmd" / "git.exe",
    ):
        if candidate.is_file():
            return str(candidate)
    return None


def ensure_git() -> None:
    if git_bin():
        log("Git is already installed")
        return
    winget = shutil.which("winget")
    if os.name == "nt" and winget:
        log("Installing Git with winget (SETUP only)")
        proc = subprocess.run(
            [
                winget,
                "install",
                "-e",
                "--id",
                "Git.Git",
                "--accept-package-agreements",
                "--accept-source-agreements",
            ]
        )
        if proc.returncode != 0 or not git_bin():
            die("Could not install Git. Install Git for Windows, then run SETUP.pyw again.")
        log("Git installed")
        return
    die("Git is not installed. Install Git, then run SETUP.pyw again.")


def already_running(port: int) -> bool:
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1)
        return True
    except OSError:
        return False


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


def ensure_repo() -> None:
    if sys.version_info < (3, 8):
        die("Python 3.8 or newer is required")
    if not (ROOT / "package.json").is_file() or not (ROOT / "server" / "index.js").is_file():
        die("Run this from the Incog folder (package.json and server/index.js missing).")
    os.chdir(ROOT)


def setup_main() -> None:
    ensure_repo()
    splash = None
    if GUI:
        import tkinter as tk

        splash = tk.Tk()
        splash.title("Incog")
        splash.resizable(False, False)
        splash.attributes("-topmost", True)
        tk.Label(splash, text="SETUP: Git + packages…", padx=24, pady=18).pack()
        splash.update()
    try:
        ensure_git()
        _node, npm = resolve_node()
        npm_ci(npm, skip=False)
    finally:
        if splash is not None:
            splash.destroy()
    alert("Incog", "Setup finished. Double-click RUN.pyw to start.")


def run_window(port: int, proc: subprocess.Popen) -> None:
    import tkinter as tk

    site = f"http://127.0.0.1:{port}"
    root = tk.Tk()
    root.title("Incog")
    root.resizable(False, False)
    root.attributes("-topmost", True)
    label = tk.Label(
        root,
        text=f"Incog is running.\n{site}\n\nClose this window to stop.",
        padx=24,
        pady=18,
        justify="center",
    )
    label.pack()

    def poll() -> None:
        if proc.poll() is not None:
            root.destroy()
            return
        root.after(400, poll)

    def on_close() -> None:
        if proc.poll() is None:
            proc.terminate()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    root.after(400, poll)
    root.mainloop()
    if proc.poll() is None:
        proc.terminate()


def run_main(port: int = 3000, no_browser: bool = False) -> None:
    ensure_repo()
    site = f"http://127.0.0.1:{port}/"
    if already_running(port):
        webbrowser.open(site)
        if GUI:
            alert("Incog", f"Incog is already running.\nOpened {site}")
        return
    if not (ROOT / "node_modules").is_dir():
        die("Run SETUP.pyw first (node_modules is missing).")
    _node, npm = resolve_node()
    env = os.environ.copy()
    env["HOST"] = "0.0.0.0"
    env["PORT"] = str(port)
    env["NODE_ENV"] = env.get("NODE_ENV") or "production"
    cmd = npm_cmd(npm, ["start"])
    if GUI:
        proc = subprocess.Popen(cmd, cwd=str(ROOT), env=env)
        if not no_browser:
            threading.Thread(target=wait_and_open, args=(port,), daemon=True).start()
        run_window(port, proc)
        return
    start_incog(npm, port, no_browser)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    ensure_repo()
    _node, npm = resolve_node()
    npm_ci(npm, args["skip_install"])
    start_incog(npm, args["port"], args["no_browser"])


if __name__ == "__main__":
    main()
