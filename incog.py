#!/usr/bin/env python3
"""Set up Incog on this PC and boot it locally.

Requires Python 3.8+ and Node.js already installed (18.18+).
Runs npm ci, then npm start.

    python incog.py

Update from the Incog folder (the one that contains RUN.pyw), not your user folder:

    cd /d "C:\\path\\to\\Incog"
    git fetch https://github.com/Z3PH1RUS/Incog.git main
    git reset --hard FETCH_HEAD
    npm ci

Or double-click UPDATE.pyw in that folder (same as tray right-click Update).

Flags:
    --no-browser    Do not open a browser
    --skip-install  Skip npm ci if node_modules is already present
    --port 3000     Listen port (default 3000)
"""

from __future__ import annotations

import os
import re
import shutil
import struct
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
CREATE_NO_WINDOW = 0x08000000
TRAY_MUTEX_NAME = "Local\\IncogTray"
GITHUB_REPO = "https://github.com/Z3PH1RUS/Incog.git"
GITHUB_BRANCH = "main"
ID_LAUNCH = 1001
ID_CLOSE = 1002
ID_UPDATE = 1003
_tray_mutex = None


def log(message: str) -> None:
    stream = sys.stdout
    if stream is None:
        return
    print(message, flush=True)


def alert(title: str, message: str, error: bool = False) -> None:
    if not GUI:
        stream = sys.stderr if error else sys.stdout
        if stream is None:
            return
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


def windows_hidden() -> dict:
    if os.name != "nt":
        return {}
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = 0
    return {"creationflags": CREATE_NO_WINDOW, "startupinfo": startupinfo}


def run_capture(cmd: list[str]) -> str:
    try:
        proc = subprocess.run(
            cmd, check=False, capture_output=True, text=True, **windows_hidden()
        )
    except OSError:
        return ""
    return (proc.stdout or proc.stderr or "").strip()


def npm_cli_js(node: str | None) -> Path | None:
    if not node:
        return None
    cli = Path(node).parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
    return cli if cli.is_file() else None


def npm_cmd(npm: str, args: list[str], node: str | None = None) -> list[str]:
    cli = npm_cli_js(node)
    if cli is not None and node:
        return [node, str(cli), *args]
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


def ensure_git_repo() -> None:
    git = git_bin()
    if not git or (ROOT / ".git").exists():
        return
    git_run(git, ["init"])
    git_run(git, ["remote", "add", "origin", GITHUB_REPO])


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


def prepend_path(folder: Path) -> None:
    if not folder.is_dir():
        return
    os.environ["PATH"] = str(folder) + os.pathsep + os.environ.get("PATH", "")


def find_node_npm() -> tuple[str | None, str | None]:
    node = shutil.which("node") or shutil.which("node.exe")
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    if node and npm:
        prepend_path(Path(node).parent)
        return node, npm
    folders = [
        Path(os.environ.get("ProgramW6432", r"C:\Program Files")) / "nodejs",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "nodejs",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "nodejs",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "nodejs",
        Path(os.environ.get("NVM_SYMLINK", r"C:\Program Files\nodejs")),
        Path.home() / "scoop" / "apps" / "nodejs" / "current",
        Path.home() / "AppData" / "Roaming" / "nvm",
        Path.home() / ".volta" / "bin",
    ]
    for folder in folders:
        cand_node = folder / "node.exe"
        cand_npm = folder / "npm.cmd"
        if cand_node.is_file():
            node = node or str(cand_node)
            prepend_path(folder)
        if cand_npm.is_file():
            npm = npm or str(cand_npm)
    if node:
        prepend_path(Path(node).parent)
        if not npm:
            bundled = Path(node).parent / "npm.cmd"
            if bundled.is_file():
                npm = str(bundled)
        if not npm and npm_cli_js(node) is not None:
            npm = str(npm_cli_js(node))
        if not npm:
            npm = shutil.which("npm") or shutil.which("npm.cmd")
    return node, npm


def resolve_node() -> tuple[str, str]:
    node, npm = find_node_npm()
    if not node or not npm:
        die("Node.js was not found. Install Node 18.18+, then retry. You do not need to use Command Prompt.")
    version = parse_node_version(run_capture([node, "-v"]))
    if not version or version < MIN_NODE:
        found = run_capture([node, "-v"]) or "unknown"
        die(f"Node {found} is too old. Incog needs 18.18+.")
    log(f"Using installed Node {run_capture([node, '-v'])}")
    return node, npm


def npm_ci(npm: str, skip: bool, fatal: bool = True) -> bool:
    modules = ROOT / "node_modules"
    lock = ROOT / "package-lock.json"
    if skip and modules.is_dir():
        log("Skipping npm ci (--skip-install)")
        return True
    log("Installing npm packages (npm ci)")
    node = find_node_npm()[0]
    cmd = npm_cmd(npm, ["ci"] if lock.is_file() else ["install"], node=node)
    extra = windows_hidden() if GUI else {}
    proc = subprocess.run(cmd, cwd=str(ROOT), **extra)
    if proc.returncode != 0:
        if fatal:
            die("npm install failed")
        return False
    return True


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


def launch_browser(port: int) -> None:
    webbrowser.open(f"http://127.0.0.1:{port}/")


def node_server_cmd(node: str) -> list[str]:
    return [node, str(ROOT / "server" / "index.js")]


def start_incog(npm: str, port: int, no_browser: bool) -> None:
    env = os.environ.copy()
    env["HOST"] = "0.0.0.0"
    env["PORT"] = str(port)
    env["NODE_ENV"] = env.get("NODE_ENV") or "production"
    if not no_browser:
        threading.Thread(target=wait_and_open, args=(port,), daemon=True).start()
    log(f"Starting Incog at http://127.0.0.1:{port}")
    log("Leave this window open. Press Ctrl+C to stop.")
    node = find_node_npm()[0]
    cmd = npm_cmd(npm, ["start"], node=node)
    try:
        proc = subprocess.run(cmd, cwd=str(ROOT), env=env)
    except KeyboardInterrupt:
        raise SystemExit(0) from None
    if proc.returncode:
        raise SystemExit(proc.returncode)


def start_hidden(node: str, port: int) -> subprocess.Popen:
    env = os.environ.copy()
    env["HOST"] = "0.0.0.0"
    env["PORT"] = str(port)
    env["NODE_ENV"] = env.get("NODE_ENV") or "production"
    return subprocess.Popen(
        node_server_cmd(node),
        cwd=str(ROOT),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        **windows_hidden(),
    )


def stop_hidden(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            capture_output=True,
            **windows_hidden(),
        )
        return
    proc.terminate()
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()


def stop_listener(port: int, proc: subprocess.Popen | None) -> None:
    stop_hidden(proc)
    if not already_running(port):
        return
    if os.name == "nt":
        for line in run_capture(["netstat", "-ano", "-p", "tcp"]).splitlines():
            parts = line.split()
            if len(parts) >= 5 and "LISTENING" in parts and f":{port}" in parts[1]:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", parts[-1]],
                    capture_output=True,
                    **windows_hidden(),
                )
        return
    subprocess.run(["fuser", "-k", f"{port}/tcp"], capture_output=True, check=False)


def png_to_ico_bytes(png: bytes) -> bytes:
    width = height = 0
    if len(png) >= 24 and png[:8] == b"\x89PNG\r\n\x1a\n":
        width, height = struct.unpack(">II", png[16:24])
    w = width if 0 < width < 256 else 0
    h = height if 0 < height < 256 else 0
    offset = 6 + 16
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, len(png), offset)
    return header + entry + png


def ensure_repo() -> None:
    if sys.version_info < (3, 8):
        die("Python 3.8 or newer is required")
    if not (ROOT / "package.json").is_file() or not (ROOT / "server" / "index.js").is_file():
        die("Run this from the Incog folder (package.json and server/index.js missing).")
    os.chdir(ROOT)


def git_run(git: str, args: list[str], root: Path | None = None) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_OPTIONAL_LOCKS"] = "0"
    return subprocess.run(
        [git, "-c", "core.longpaths=true", *args],
        cwd=str(root or ROOT),
        capture_output=True,
        text=True,
        env=env,
        **windows_hidden(),
    )


def current_head(git: str, root: Path) -> str:
    proc = git_run(git, ["rev-parse", "HEAD"], root)
    if proc.returncode != 0:
        return ""
    return (proc.stdout or "").strip()


def update_from_github(
    root: Path | None = None,
    repo: str | None = None,
    branch: str | None = None,
) -> tuple[bool, bool, str]:
    """Replace files in this folder with GitHub. Returns (ok, changed, message)."""
    root = root or ROOT
    repo = repo or GITHUB_REPO
    branch = branch or GITHUB_BRANCH
    git = git_bin()
    if not git:
        return False, False, "Git is missing. Run SETUP.pyw once, then try Update again."
    if not (root / ".git").exists():
        init = git_run(git, ["init"], root)
        if init.returncode != 0:
            return False, False, "Could not prepare this folder for an update."
        git_run(git, ["remote", "add", "origin", repo], root)
    before = current_head(git, root)
    dirty = bool((git_run(git, ["status", "--porcelain"], root).stdout or "").strip())
    fetch = git_run(git, ["fetch", "--tags", repo, branch], root)
    if fetch.returncode != 0:
        err = (fetch.stderr or fetch.stdout or "fetch failed").strip()
        return False, False, f"Could not download the update.\n{err[:400]}"
    fetched = git_run(git, ["rev-parse", "FETCH_HEAD"], root)
    remote = (fetched.stdout or "").strip()
    if before and remote and before == remote and not dirty:
        return True, False, "Already up to date."
    reset = git_run(git, ["reset", "--hard", "FETCH_HEAD"], root)
    if reset.returncode != 0:
        err = (reset.stderr or reset.stdout or "reset failed").strip()
        return False, False, f"Could not apply the update.\n{err[:400]}"
    git_run(git, ["branch", "-M", branch], root)
    after = current_head(git, root)
    if before and after and before == after:
        return True, False, "Already up to date."
    return True, True, f"Updated to {after[:7] or branch}."


def native_alert(message: str, error: bool = False) -> None:
    if os.name == "nt":
        import ctypes

        mb_ok = 0
        icon = 0x10 if error else 0x40
        ctypes.windll.user32.MessageBoxW(None, message, "Incog", mb_ok | icon)
        return
    alert("Incog", message, error=error)


def release_tray_mutex(handle) -> None:
    if handle is None:
        return
    if os.name == "nt":
        import ctypes

        ctypes.windll.kernel32.CloseHandle(handle)
        return
    try:
        handle.close()
    except Exception:
        pass


def relaunch_run() -> None:
    global _tray_mutex
    release_tray_mutex(_tray_mutex)
    _tray_mutex = None
    exe = sys.executable
    if os.name == "nt" and exe.lower().endswith("python.exe"):
        pyw = exe[:-10] + "pythonw.exe"
        if Path(pyw).is_file():
            exe = pyw
    env = os.environ.copy()
    env["INCOG_RESTART"] = "1"
    subprocess.Popen(
        [exe, str(ROOT / "RUN.pyw")],
        cwd=str(ROOT),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        **windows_hidden(),
    )


def acquire_tray_mutex():
    if os.name == "nt":
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, True, TRAY_MUTEX_NAME)
        already = kernel32.GetLastError() == 183
        if not handle or already:
            if handle:
                kernel32.CloseHandle(handle)
            return None
        return handle
    lock_path = ROOT / ".incog-tray.lock"
    try:
        fp = open(lock_path, "a+")
        import fcntl

        fcntl.flock(fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        try:
            fp.close()
        except Exception:
            pass
        return None
    return fp


def tray_icon_path() -> Path:
    png_path = ROOT / "public" / "favicon.png"
    cache = ROOT / ".cache"
    cache.mkdir(parents=True, exist_ok=True)
    ico_path = cache / "incog-tray.ico"
    if png_path.is_file():
        ico_path.write_bytes(png_to_ico_bytes(png_path.read_bytes()))
    return ico_path


def load_tray_icon(user32, gdi32=None):
    import ctypes
    from ctypes import wintypes

    IMAGE_ICON = 1
    LR_LOADFROMFILE = 0x0010
    LR_DEFAULTSIZE = 0x0040
    ico = tray_icon_path()
    if ico.is_file():
        user32.LoadImageW.restype = wintypes.HANDLE
        handle = user32.LoadImageW(
            None, str(ico), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE
        )
        if handle:
            return handle
    try:
        gdiplus = ctypes.windll.gdiplus

        class GdiplusStartupInput(ctypes.Structure):
            _fields_ = [
                ("GdiplusVersion", ctypes.c_uint32),
                ("DebugEventCallback", ctypes.c_void_p),
                ("SuppressBackgroundThread", ctypes.c_int),
                ("SuppressExternalCodecs", ctypes.c_int),
            ]

        token = ctypes.c_ulong()
        inp = GdiplusStartupInput(1, None, 0, 0)
        if gdiplus.GdiplusStartup(ctypes.byref(token), ctypes.byref(inp), None) == 0:
            bitmap = ctypes.c_void_p()
            png = str(ROOT / "public" / "favicon.png")
            gdiplus.GdipCreateBitmapFromFile.argtypes = [
                ctypes.c_wchar_p,
                ctypes.POINTER(ctypes.c_void_p),
            ]
            if gdiplus.GdipCreateBitmapFromFile(png, ctypes.byref(bitmap)) == 0 and bitmap:
                hicon = wintypes.HICON()
                gdiplus.GdipCreateHICONFromBitmap(bitmap, ctypes.byref(hicon))
                gdiplus.GdipDisposeImage(bitmap)
                gdiplus.GdiplusShutdown(token)
                if hicon:
                    return hicon
            gdiplus.GdiplusShutdown(token)
    except Exception:
        pass
    IDI_APPLICATION = 32512
    return user32.LoadIconW(None, ctypes.cast(IDI_APPLICATION, wintypes.LPCWSTR))


def run_windows_tray(port: int, proc: subprocess.Popen | None) -> None:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    shell32 = ctypes.windll.shell32
    kernel32 = ctypes.windll.kernel32

    WM_DESTROY = 0x0002
    WM_COMMAND = 0x0111
    WM_TIMER = 0x0113
    WM_LBUTTONUP = 0x0202
    WM_LBUTTONDBLCLK = 0x0203
    WM_RBUTTONUP = 0x0205
    WM_CONTEXTMENU = 0x007B
    WM_NULL = 0x0000
    WM_USER = 0x0400
    WM_TRAY = WM_USER + 20
    NIM_ADD = 0
    NIM_DELETE = 2
    NIF_MESSAGE = 1
    NIF_ICON = 2
    NIF_TIP = 4
    MF_STRING = 0
    TPM_RIGHTBUTTON = 0x0002
    TPM_RETURNCMD = 0x0100
    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(
        LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
    )

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("hWnd", wintypes.HWND),
            ("uID", wintypes.UINT),
            ("uFlags", wintypes.UINT),
            ("uCallbackMessage", wintypes.UINT),
            ("hIcon", wintypes.HICON),
            ("szTip", wintypes.WCHAR * 128),
            ("dwState", wintypes.DWORD),
            ("dwStateMask", wintypes.DWORD),
            ("szInfo", wintypes.WCHAR * 256),
            ("uVersion", wintypes.UINT),
            ("szInfoTitle", wintypes.WCHAR * 64),
            ("dwInfoFlags", wintypes.DWORD),
            ("guidItem", ctypes.c_ubyte * 16),
            ("hBalloonIcon", wintypes.HICON),
        ]

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [
            ("style", wintypes.UINT),
            ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HCURSOR),
            ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
        ]

    user32.DefWindowProcW.restype = LRESULT
    user32.DefWindowProcW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.GetMessageW.restype = ctypes.c_int
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.RegisterClassW.restype = wintypes.ATOM
    user32.CreatePopupMenu.restype = wintypes.HMENU
    user32.TrackPopupMenu.restype = ctypes.c_int
    user32.LoadIconW.restype = wintypes.HICON
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
    shell32.Shell_NotifyIconW.restype = wintypes.BOOL

    state = {"proc": proc, "nid": None, "hwnd": None, "closing": False, "updating": False}
    hicon = load_tray_icon(user32)

    def launch() -> None:
        launch_browser(port)

    def remove_icon() -> None:
        nid = state["nid"]
        if nid is not None:
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
            state["nid"] = None

    def close_app(hwnd) -> None:
        if state["closing"]:
            return
        state["closing"] = True
        stop_hidden(state["proc"])
        remove_icon()
        user32.DestroyWindow(hwnd)

    def show_menu(hwnd) -> None:
        user32.SetForegroundWindow(hwnd)
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        menu = user32.CreatePopupMenu()
        user32.AppendMenuW(menu, MF_STRING, ID_LAUNCH, "Launch")
        user32.AppendMenuW(menu, MF_STRING, ID_UPDATE, "Update")
        user32.AppendMenuW(menu, MF_STRING, ID_CLOSE, "Close")
        cmd = user32.TrackPopupMenu(
            menu, TPM_RIGHTBUTTON | TPM_RETURNCMD, pt.x, pt.y, 0, hwnd, None
        )
        user32.DestroyMenu(menu)
        user32.PostMessageW(hwnd, WM_NULL, 0, 0)
        if cmd == ID_LAUNCH:
            launch()
        elif cmd == ID_UPDATE:
            apply_tray_update(state, port, hwnd, close_app)
        elif cmd == ID_CLOSE:
            close_app(hwnd)

    def wndproc(hwnd, message, wp, lp):
        try:
            if message == WM_TRAY:
                event = lp & 0xFFFF
                if event in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    launch()
                    return 0
                if event in (WM_RBUTTONUP, WM_CONTEXTMENU):
                    show_menu(hwnd)
                    return 0
            elif message == WM_COMMAND:
                cmd = wp & 0xFFFF
                if cmd == ID_LAUNCH:
                    launch()
                    return 0
                if cmd == ID_UPDATE:
                    apply_tray_update(state, port, hwnd, close_app)
                    return 0
                if cmd == ID_CLOSE:
                    close_app(hwnd)
                    return 0
            elif message == WM_TIMER:
                owned = state["proc"]
                if (
                    not state.get("updating")
                    and owned is not None
                    and owned.poll() is not None
                ):
                    close_app(hwnd)
                return 0
            elif message == WM_DESTROY:
                remove_icon()
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, message, wp, lp)
        except Exception:
            return 0

    wndproc_ref = WNDPROC(wndproc)
    class_name = ctypes.c_wchar_p("IncogTrayWnd")
    hinstance = kernel32.GetModuleHandleW(None)
    wc = WNDCLASSW()
    wc.lpfnWndProc = wndproc_ref
    wc.hInstance = hinstance
    wc.hIcon = hicon
    wc.lpszClassName = class_name
    if not user32.RegisterClassW(ctypes.byref(wc)):
        die("Could not create the Incog tray icon.")
    hwnd = user32.CreateWindowExW(0, class_name, "Incog", 0, 0, 0, 0, 0, None, None, hinstance, None)
    if not hwnd:
        die("Could not create the Incog tray icon.")
    state["hwnd"] = hwnd

    nid = NOTIFYICONDATAW()
    nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
    nid.hWnd = hwnd
    nid.uID = 1
    nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
    nid.uCallbackMessage = WM_TRAY
    nid.hIcon = hicon
    nid.szTip = "Incog"
    if not shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)):
        die("Could not add Incog to the notification area.")
    state["nid"] = nid
    user32.SetTimer(hwnd, 1, 1000, None)

    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))
    stop_hidden(state["proc"])
    remove_icon()


def run_fallback_tray(port: int, proc: subprocess.Popen | None) -> None:
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    root.title("Incog")

    def poll() -> None:
        if proc is not None and proc.poll() is not None:
            root.destroy()
            return
        root.after(500, poll)

    def on_close() -> None:
        stop_hidden(proc)
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    root.after(500, poll)
    root.mainloop()
    stop_hidden(proc)


def apply_tray_update(state: dict, port: int, hwnd, close_app) -> None:
    if state.get("updating"):
        return
    state["updating"] = True
    stop_listener(port, state.get("proc"))
    state["proc"] = None
    ok, changed, message = update_from_github()
    if not ok:
        try:
            node, _npm = resolve_node()
            state["proc"] = start_hidden(node, port)
        except (Exception, SystemExit):
            pass
        state["updating"] = False
        native_alert(message, error=True)
        return
    if changed:
        try:
            _node, npm = resolve_node()
            npm_ci(npm, skip=False, fatal=False)
        except (Exception, SystemExit):
            pass
        relaunch_run()
        close_app(hwnd)
        native_alert(message)
        return
    try:
        node, _npm = resolve_node()
        state["proc"] = start_hidden(node, port)
    except (Exception, SystemExit):
        pass
    state["updating"] = False
    native_alert(message)


def run_tray(port: int, proc: subprocess.Popen | None, no_browser: bool) -> None:
    if not no_browser:
        threading.Thread(target=wait_and_open, args=(port,), daemon=True).start()
    if os.name == "nt":
        run_windows_tray(port, proc)
        return
    run_fallback_tray(port, proc)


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
        ensure_git_repo()
        _node, npm = resolve_node()
        npm_ci(npm, skip=False)
    finally:
        if splash is not None:
            splash.destroy()
    alert("Incog", "Setup finished. Double-click RUN.pyw to start.")


def update_main() -> None:
    ensure_repo()
    splash = None
    if GUI:
        import tkinter as tk

        splash = tk.Tk()
        splash.title("Incog")
        splash.resizable(False, False)
        splash.attributes("-topmost", True)
        tk.Label(splash, text="Updating from GitHub…", padx=24, pady=18).pack()
        splash.update()
    try:
        if not git_bin():
            die("Git is missing. Double-click SETUP.pyw once, then try Update again.")
        ok, changed, message = update_from_github()
        if not ok:
            die(message)
        if changed or not (ROOT / "node_modules").is_dir():
            _node, npm = resolve_node()
            npm_ci(npm, skip=False, fatal=True)
    finally:
        if splash is not None:
            splash.destroy()
    alert("Incog", message + "\nDouble-click RUN.pyw if Incog is not already running.")


def run_main(port: int = 3000, no_browser: bool = False) -> None:
    global _tray_mutex
    ensure_repo()
    no_browser = no_browser or os.environ.get("INCOG_RESTART") == "1"
    if not (ROOT / "node_modules").is_dir() and not already_running(port):
        die("Run SETUP.pyw first (node_modules is missing).")
    mutex = acquire_tray_mutex()
    if mutex is None:
        launch_browser(port)
        return
    _tray_mutex = mutex
    if already_running(port):
        run_tray(port, None, no_browser)
        return
    node, _npm = resolve_node()
    proc = start_hidden(node, port)
    run_tray(port, proc, no_browser)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    ensure_repo()
    _node, npm = resolve_node()
    npm_ci(npm, args["skip_install"])
    start_incog(npm, args["port"], args["no_browser"])


if __name__ == "__main__":
    main()
