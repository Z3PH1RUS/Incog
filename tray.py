"""Windows notification-area icon for the Python Incog proxy.

Double-click RUN.pyw. Left-click or right-click the icon for Options and Launch.
Options opens a full-screen window: launch Incog, choose the browser, show the
command window, update, stop the proxy, or remove the tray icon.
"""

from __future__ import annotations

import ctypes
import json
import os
import shutil
import struct
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from ctypes import wintypes
from pathlib import Path
from tkinter import ttk

import launch

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(
    LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
)

NIM_ADD = 0
NIM_DELETE = 2
NIF_MESSAGE = 1
NIF_ICON = 2
NIF_TIP = 4
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_COMMAND = 0x0111
WM_NULL = 0x0000
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_TIMER = 0x0113
WM_APP = 0x8000
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
MF_STRING = 0
TPM_RIGHTBUTTON = 0x0002
TPM_RETURNCMD = 0x0100
SW_HIDE = 0
SW_SHOW = 5
IDI_APPLICATION = 32512
ERROR_ALREADY_EXISTS = 183
MB_ICONINFORMATION = 0x40
MB_ICONWARNING = 0x30
MB_YESNO = 0x00000004
MB_TOPMOST = 0x00040000
IDYES = 6
SC_CLOSE = 0xF060
MF_BYCOMMAND = 0x00000000
ID_OPTIONS = 1
ID_LAUNCH = 2
OPTIONS_TIMER = 1
MUTEX_NAME = "Local\\IncogTray"
TRAY_COMMANDS = (
    (ID_OPTIONS, "Options"),
    (ID_LAUNCH, "Launch"),
)
BROWSERS = (
    ("default", "Default browser"),
    ("edge", "Microsoft Edge"),
    ("chrome", "Google Chrome"),
    ("firefox", "Firefox"),
    ("brave", "Brave"),
    ("opera", "Opera"),
)
BG = "#000000"
BAR = "#0e0e0e"
CARD = "#141414"
LINE = "#2a2a2a"
LINE_STRONG = "#3d3d3d"
TEXT = "#f2f2f2"
MUTED = "#9a9a9a"
FAINT = "#6a6a6a"
DANGER = "#ffb4b4"
DANGER_BG = "#241414"


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
    ]


user32.DefWindowProcW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
]
user32.DefWindowProcW.restype = LRESULT
user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
user32.RegisterClassW.restype = wintypes.ATOM
user32.CreateWindowExW.argtypes = [
    wintypes.DWORD,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.DWORD,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.HWND,
    wintypes.HMENU,
    wintypes.HINSTANCE,
    wintypes.LPVOID,
]
user32.CreateWindowExW.restype = wintypes.HWND
user32.LoadImageW.argtypes = [
    wintypes.HINSTANCE,
    wintypes.LPCWSTR,
    wintypes.UINT,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
]
user32.LoadImageW.restype = wintypes.HANDLE
user32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
user32.LoadIconW.restype = wintypes.HICON
user32.DestroyIcon.argtypes = [wintypes.HICON]
user32.DestroyIcon.restype = wintypes.BOOL
shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
shell32.Shell_NotifyIconW.restype = wintypes.BOOL
user32.CreatePopupMenu.restype = wintypes.HMENU
user32.AppendMenuW.argtypes = [
    wintypes.HMENU,
    wintypes.UINT,
    ctypes.c_size_t,
    wintypes.LPCWSTR,
]
user32.TrackPopupMenu.argtypes = [
    wintypes.HMENU,
    wintypes.UINT,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.HWND,
    ctypes.c_void_p,
]
user32.DestroyMenu.argtypes = [wintypes.HMENU]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.PostMessageW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
]
user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.PostQuitMessage.argtypes = [ctypes.c_int]
user32.GetMessageW.argtypes = [
    ctypes.POINTER(wintypes.MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
]
user32.GetMessageW.restype = wintypes.BOOL
user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DispatchMessageW.restype = LRESULT
user32.MessageBoxW.argtypes = [
    wintypes.HWND,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.UINT,
]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
kernel32.GetConsoleWindow.restype = wintypes.HWND
kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE
kernel32.SetLastError.argtypes = [wintypes.DWORD]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.AllocConsole.restype = wintypes.BOOL
kernel32.FreeConsole.restype = wintypes.BOOL
kernel32.SetConsoleTitleW.argtypes = [wintypes.LPCWSTR]
kernel32.SetConsoleTitleW.restype = wintypes.BOOL
user32.GetSystemMenu.argtypes = [wintypes.HWND, wintypes.BOOL]
user32.GetSystemMenu.restype = wintypes.HMENU
user32.DeleteMenu.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT]
user32.DeleteMenu.restype = wintypes.BOOL
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
user32.MessageBoxW.restype = ctypes.c_int
user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
user32.SetTimer.restype = ctypes.c_size_t
user32.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
user32.KillTimer.restype = wintypes.BOOL

_proc_ref: WNDPROC | None = None
_mutex = None
_icon = None
_console_owned = False
_server_lock = threading.Lock()
_server_thread: threading.Thread | None = None
_cancel: threading.Event | None = None
_server_error: list[str] = []
_settings_hwnd: int | None = None
_options_window: tk.Tk | None = None
_tray_hwnd: wintypes.HWND | None = None
_pumping = False
_menu_at = 0.0


def message(text: str, warning: bool = False, owner: wintypes.HWND | None = None) -> None:
    launch.log(text)
    flags = MB_TOPMOST | (MB_ICONWARNING if warning else MB_ICONINFORMATION)
    user32.MessageBoxW(owner, text, "Incog", flags)


def ask_yes(text: str, owner: wintypes.HWND | None = None) -> bool:
    flags = MB_TOPMOST | MB_YESNO | MB_ICONWARNING
    return user32.MessageBoxW(owner, text, "Incog", flags) == IDYES


def settings_path() -> Path:
    root = os.environ.get("APPDATA") or os.environ.get("TEMP") or "."
    return Path(root) / "Incog" / "settings.json"


def load_settings() -> dict[str, object]:
    data: dict[str, object] = {"show_cmd": False, "browser": "default"}
    try:
        stored = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError):
        return data
    if not isinstance(stored, dict):
        return data
    if isinstance(stored.get("show_cmd"), bool):
        data["show_cmd"] = stored["show_cmd"]
    if stored.get("browser") in dict(BROWSERS):
        data["browser"] = stored["browser"]
    return data


def save_settings(data: dict[str, object]) -> None:
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"show_cmd": bool(data["show_cmd"]), "browser": data["browser"]}, indent=2), encoding="utf-8")


def _stdio_to_console() -> None:
    sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
    sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)


def _stdio_to_null() -> None:
    sink = open(os.devnull, "w", encoding="utf-8")
    sys.stdout = sink
    sys.stderr = sink


def _replay_log() -> None:
    try:
        text = launch.LOG_PATH.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return
    tail = text[-12000:]
    if tail and not tail.endswith("\n"):
        tail += "\n"
    try:
        print(tail, end="", flush=True)
    except Exception:
        pass


def _disable_console_close(hwnd: wintypes.HWND) -> None:
    menu = user32.GetSystemMenu(hwnd, False)
    if menu:
        user32.DeleteMenu(menu, SC_CLOSE, MF_BYCOMMAND)


def set_command_window(show: bool) -> None:
    """Show or hide the proxy command window. Hidden is the default."""
    global _console_owned
    hwnd = kernel32.GetConsoleWindow()
    if show:
        if not hwnd:
            if not kernel32.AllocConsole():
                launch.log(f"Could not open a command window ({ctypes.get_last_error()}).")
                return
            _console_owned = True
            hwnd = kernel32.GetConsoleWindow()
        if not hwnd:
            return
        kernel32.SetConsoleTitleW("Incog")
        _disable_console_close(hwnd)
        user32.ShowWindow(hwnd, SW_SHOW)
        try:
            _stdio_to_console()
        except OSError as error:
            launch.log(f"Could not attach the command window: {error}")
            return
        _replay_log()
        return
    if _console_owned:
        try:
            _stdio_to_null()
        except OSError:
            pass
        kernel32.FreeConsole()
        _console_owned = False
        return
    if hwnd:
        user32.ShowWindow(hwnd, SW_HIDE)


def browser_executables(choice: str) -> list[Path]:
    local = os.environ.get("LOCALAPPDATA", "")
    program = os.environ.get("ProgramFiles", r"C:\Program Files")
    program_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    table = {
        "edge": [
            Path(program_x86) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(program) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        ],
        "chrome": [
            Path(program) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(program_x86) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(local) / "Google" / "Chrome" / "Application" / "chrome.exe",
        ],
        "firefox": [
            Path(program) / "Mozilla Firefox" / "firefox.exe",
            Path(program_x86) / "Mozilla Firefox" / "firefox.exe",
        ],
        "brave": [
            Path(program) / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe",
            Path(local) / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe",
        ],
        "opera": [
            Path(local) / "Programs" / "Opera" / "opera.exe",
            Path(program) / "Opera" / "opera.exe",
        ],
    }
    return table.get(choice, [])


def open_site() -> None:
    settings = load_settings()
    choice = str(settings["browser"])
    url = launch.local_url()
    if choice != "default":
        label = dict(BROWSERS)[choice]
        for path in browser_executables(choice):
            if path.is_file():
                subprocess.Popen([str(path), url], close_fds=True)
                launch.log(f"Opened {url} in {label}.")
                return
        message(f"{label} is not installed. Opening the default browser.", warning=True)
    webbrowser.open(url)


def _wait_for_proxy(thread: threading.Thread | None, cancel: threading.Event | None) -> str | None:
    deadline = time.time() + 120
    while time.time() < deadline:
        if launch.server_listening():
            return None
        if _server_error:
            return _server_error[0]
        if cancel is not None and cancel.is_set():
            return "Incog start was cancelled."
        time.sleep(0.1)
    if cancel is not None:
        cancel.set()
    launch.stop_server()
    if thread is not None:
        thread.join(timeout=5)
    return _server_error[0] if _server_error else "Incog did not start. See %TEMP%\\incog-py.log"


def start_proxy() -> str | None:
    """Start the local proxy when it is not already running."""
    global _server_thread, _cancel
    with _server_lock:
        if launch.server_listening():
            return None
        old = _server_thread
        old_cancel = _cancel
    if old is not None and old.is_alive():
        if old_cancel is not None and old_cancel.is_set():
            old.join(timeout=8)
        else:
            return _wait_for_proxy(old, old_cancel)
    with _server_lock:
        if launch.server_listening():
            return None
        if _server_thread is not None and _server_thread.is_alive():
            thread = _server_thread
            cancel = _cancel
        else:
            cancel = threading.Event()
            _cancel = cancel
            _server_error.clear()

            def serve() -> None:
                try:
                    launch.serve(open_browser=False, cancel=cancel)
                except SystemExit as exc:
                    _server_error.append(str(exc) or "Incog stopped.")
                except Exception as exc:
                    _server_error.append(str(exc))

            thread = threading.Thread(target=serve, name="incog", daemon=True)
            _server_thread = thread
            thread.start()
    return _wait_for_proxy(thread, cancel)


def stop_proxy() -> None:
    cancel = _cancel
    if cancel is not None:
        cancel.set()
    launch.stop_server()
    thread = _server_thread
    if thread is not None and thread is not threading.current_thread():
        thread.join(timeout=8)


def launch_incog() -> None:
    error = start_proxy()
    if error:
        if error != "Incog start was cancelled.":
            message(error, warning=True)
        else:
            launch.log(error)
        return
    open_site()


def ensure_no_console() -> None:
    """Leave no Command Prompt on screen. .pyw already uses pythonw."""
    exe = Path(sys.executable)
    if exe.name.lower() == "python.exe":
        pythonw = exe.with_name("pythonw.exe")
        if pythonw.is_file():
            subprocess.Popen(
                [str(pythonw), str(Path(sys.argv[0]).resolve()), *sys.argv[1:]],
                close_fds=True,
            )
            os._exit(0)
    hwnd = kernel32.GetConsoleWindow()
    if hwnd:
        user32.ShowWindow(hwnd, SW_HIDE)


def png_to_ico(png: Path, ico: Path) -> None:
    data = png.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{png} is not a PNG")
    width, height = struct.unpack(">II", data[16:24])
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack(
        "<BBBBHHII",
        width if width < 256 else 0,
        height if height < 256 else 0,
        0,
        0,
        1,
        32,
        len(data),
        22,
    )
    ico.write_bytes(header + entry + data)


def load_icon() -> wintypes.HICON:
    png = launch.PUBLIC / "favicon.png"
    ico = Path(os.environ.get("TEMP", ".")) / "incog-tray.ico"
    if png.is_file():
        png_to_ico(png, ico)
        handle = user32.LoadImageW(None, str(ico), IMAGE_ICON, 0, 0, LR_LOADFROMFILE)
        if handle:
            launch.log(f"Tray icon loaded from {png.name}")
            return handle
        launch.log(f"LoadImage failed ({ctypes.get_last_error()}), using the default icon.")
    return user32.LoadIconW(None, IDI_APPLICATION)


def notify(hwnd: wintypes.HWND, action: int, icon: wintypes.HICON) -> bool:
    nid = NOTIFYICONDATAW()
    nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
    nid.hWnd = hwnd
    nid.uID = 1
    nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
    nid.uCallbackMessage = WM_APP
    nid.hIcon = icon
    nid.szTip = "Incog"
    return bool(shell32.Shell_NotifyIconW(action, ctypes.byref(nid)))


def open_site() -> None:
    webbrowser.open(launch.local_url())


def find_git() -> Path | None:
    found = shutil.which("git")
    candidates = []
    if found:
        candidates.append(Path(found))
    program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    program_files_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local_app = os.environ.get("LOCALAPPDATA", "")
    candidates.extend(
        [
            Path(program_files) / "Git" / "cmd" / "git.exe",
            Path(program_files_x86) / "Git" / "cmd" / "git.exe",
            Path(local_app) / "Programs" / "Git" / "cmd" / "git.exe",
        ]
    )
    for path in candidates:
        if path.is_file():
            return path
    return None


class UpdateResult:
    def __init__(self, ok: bool, changed: bool, text: str) -> None:
        self.ok = ok
        self.changed = changed
        self.text = text


def update_repository(root: Path) -> UpdateResult:
    """Make this folder match its branch on GitHub.

    New tracked files are added and existing tracked files are replaced.
    The folder stays where it is. Downloaded engine files are left in place.
    """
    git_exe = find_git()
    if git_exe is None:
        return UpdateResult(False, False, "Git is not installed. Double-click SETUP first.")
    if not (root / ".git").exists():
        return UpdateResult(
            False,
            False,
            "This folder is not a Git checkout, so it cannot be updated in place.",
        )

    def run(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(git_exe), "-C", str(root), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )

    branch = run("rev-parse", "--abbrev-ref", "HEAD")
    if branch.returncode != 0:
        return UpdateResult(False, False, "Could not read this folder's Git branch.")
    name = branch.stdout.strip()
    if not name or name == "HEAD":
        return UpdateResult(False, False, "This folder is not on a branch, so it cannot be updated.")

    fetched = run("fetch", "origin", name)
    if fetched.returncode != 0:
        detail = (fetched.stderr or fetched.stdout).strip()
        return UpdateResult(False, False, "Could not reach GitHub.\n" + detail[-400:])

    remote = run("rev-parse", "--verify", f"origin/{name}")
    if remote.returncode != 0:
        return UpdateResult(False, False, f"GitHub has no branch named {name}.")
    local = run("rev-parse", "HEAD")
    if local.returncode != 0:
        return UpdateResult(False, False, "Could not read the current version.")
    if local.stdout.strip() == remote.stdout.strip():
        return UpdateResult(True, False, "This folder already matches the latest version on GitHub.")

    reset = run("reset", "--hard", f"origin/{name}")
    if reset.returncode != 0:
        detail = (reset.stderr or reset.stdout).strip()
        return UpdateResult(False, False, "Could not update this folder.\n" + detail[-400:])
    run("branch", f"--set-upstream-to=origin/{name}", name)
    return UpdateResult(
        True,
        True,
        "Updated this folder to the latest version on GitHub. New files were added and existing files were replaced.",
    )


def restart_tray() -> None:
    pythonw = Path(sys.executable)
    if pythonw.name.lower() == "python.exe":
        candidate = pythonw.with_name("pythonw.exe")
        if candidate.is_file():
            pythonw = candidate
    env = os.environ.copy()
    env["INCOG_RESTART"] = "1"
    subprocess.Popen(
        [str(pythonw), str(launch.ROOT / "RUN.pyw")],
        cwd=str(launch.ROOT),
        env=env,
        close_fds=True,
    )


def _enable_dpi() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _button(parent: tk.Misc, text: str, command, kind: str = "primary") -> tk.Button:
    styles = {
        "primary": ("#f2f2f2", "#000000", "#ffffff"),
        "ghost": ("#1c1c1c", TEXT, "#2a2a2a"),
        "danger": (DANGER_BG, DANGER, "#3a1c1c"),
    }
    bg, fg, hover = styles[kind]
    button = tk.Button(
        parent,
        text=text,
        command=command,
        bg=bg,
        fg=fg,
        activebackground=hover,
        activeforeground="#000000" if kind == "primary" else fg,
        disabledforeground=FAINT,
        relief="flat",
        bd=0,
        highlightthickness=1,
        highlightbackground=bg if kind == "primary" else LINE_STRONG,
        highlightcolor=LINE_STRONG,
        font=("Segoe UI", 11, "bold"),
        cursor="hand2",
        padx=18,
        pady=9,
    )

    def on_enter(_event: object) -> None:
        if str(button["state"]) != "disabled":
            button.configure(bg=hover)

    def on_leave(_event: object) -> None:
        button.configure(bg=bg)

    button.bind("<Enter>", on_enter)
    button.bind("<Leave>", on_leave)
    return button


def _switch(parent: tk.Misc, variable: tk.BooleanVar, command) -> tk.Label:
    pill = tk.Label(
        parent,
        font=("Segoe UI", 10, "bold"),
        padx=14,
        pady=6,
        cursor="hand2",
    )

    def refresh(*_args: object) -> None:
        on = bool(variable.get())
        pill.configure(
            text="ON" if on else "OFF",
            bg="#f2f2f2" if on else "#1c1c1c",
            fg="#000000" if on else MUTED,
        )

    def toggle(_event: object) -> None:
        variable.set(not variable.get())
        refresh()
        command()

    variable.trace_add("write", refresh)
    pill.bind("<Button-1>", toggle)
    refresh()
    return pill


def _options_closed() -> None:
    global _options_window, _settings_hwnd
    _options_window = None
    _settings_hwnd = None
    hwnd = _tray_hwnd
    if hwnd:
        user32.KillTimer(hwnd, OPTIONS_TIMER)


def _pump_options() -> None:
    """Run the options window from the tray's message loop."""
    global _pumping
    if _pumping:
        return
    win = _options_window
    if win is None:
        return
    _pumping = True
    try:
        try:
            exists = bool(win.winfo_exists())
        except tk.TclError:
            exists = False
        if not exists:
            _options_closed()
            return
        win.update()
    except tk.TclError:
        _options_closed()
    finally:
        _pumping = False


def build_options_window(tray_hwnd: wintypes.HWND | int | None) -> tk.Tk:
    """Full-screen Incog options. Closing this window leaves the tray running."""
    global _settings_hwnd
    _enable_dpi()
    saved = load_settings()
    win = tk.Tk()
    win.title("Incog")
    win.configure(bg=BG)
    win.minsize(720, 560)
    icon_path = Path(os.environ.get("TEMP", ".")) / "incog-tray.ico"
    png = launch.PUBLIC / "favicon.png"
    if png.is_file():
        try:
            png_to_ico(png, icon_path)
            win.iconbitmap(str(icon_path))
        except (OSError, ValueError, tk.TclError):
            pass
    calls: list = []
    queue_lock = threading.Lock()

    def ui(callback) -> None:
        with queue_lock:
            calls.append(callback)

    def pump() -> None:
        if not win.winfo_exists():
            return
        with queue_lock:
            pending = calls[:]
            calls.clear()
        for callback in pending:
            callback()
        win.after(80, pump)

    def close() -> None:
        try:
            win.unbind_all("<MouseWheel>")
        except tk.TclError:
            pass
        try:
            win.destroy()
        finally:
            _options_closed()

    win.protocol("WM_DELETE_WINDOW", close)
    win.bind("<Escape>", lambda _event: close())

    header = tk.Frame(win, bg=BAR)
    header.pack(fill="x")
    brand = tk.Frame(header, bg=BAR)
    brand.pack(side="left", padx=22, pady=14)
    if png.is_file():
        try:
            image = tk.PhotoImage(file=str(png)).subsample(8, 8)
            win._incog_mark = image  # type: ignore[attr-defined]
            tk.Label(brand, image=image, bg=BAR).pack(side="left")
        except tk.TclError:
            pass
    tk.Label(brand, text="Incog", bg=BAR, fg=TEXT, font=("Segoe UI", 18, "bold")).pack(side="left", padx=(12, 0))
    tk.Label(brand, text="Options", bg=BAR, fg=MUTED, font=("Segoe UI", 12)).pack(side="left", padx=(12, 0))
    _button(header, "Close", close, "ghost").pack(side="right", padx=22, pady=14)
    tk.Frame(win, bg=LINE, height=1).pack(fill="x")

    style = ttk.Style(win)
    style.theme_use("clam")
    style.configure(
        "Incog.Vertical.TScrollbar",
        background="#1c1c1c",
        troughcolor=BG,
        bordercolor=BG,
        arrowcolor=MUTED,
        gripcount=0,
        width=10,
    )
    style.map("Incog.Vertical.TScrollbar", background=[("active", "#2a2a2a")])

    body_frame = tk.Frame(win, bg=BG)
    body_frame.pack(fill="both", expand=True)
    canvas = tk.Canvas(body_frame, bg=BG, highlightthickness=0, bd=0)
    scrollbar = ttk.Scrollbar(body_frame, orient="vertical", command=canvas.yview, style="Incog.Vertical.TScrollbar")
    canvas.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y")
    canvas.pack(side="left", fill="both", expand=True)
    column = tk.Frame(canvas, bg=BG)
    window_id = canvas.create_window((0, 0), window=column, anchor="n")

    def recenter(event: tk.Event) -> None:
        width = min(720, max(320, event.width - 80))
        canvas.itemconfigure(window_id, width=width)
        canvas.coords(window_id, event.width / 2, 16)
        canvas.configure(scrollregion=canvas.bbox("all"))

    def stretch(_event: tk.Event) -> None:
        canvas.configure(scrollregion=canvas.bbox("all"))
        box = canvas.bbox("all")
        if not box:
            return
        if box[3] - box[1] > canvas.winfo_height() + 4:
            if not scrollbar.winfo_ismapped():
                scrollbar.pack(side="right", fill="y")
        elif scrollbar.winfo_ismapped():
            scrollbar.pack_forget()

    canvas.bind("<Configure>", recenter)
    column.bind("<Configure>", stretch)

    def on_wheel(event: tk.Event) -> None:
        canvas.yview_scroll(int(-event.delta / 120), "units")

    win.bind_all("<MouseWheel>", on_wheel)

    def section(text: str) -> None:
        tk.Label(column, text=text, bg=BG, fg=MUTED, font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(4, 6))

    def card() -> tk.Frame:
        shell = tk.Frame(column, bg=LINE)
        shell.pack(fill="x", pady=(0, 12))
        inner = tk.Frame(shell, bg=CARD)
        inner.pack(fill="x", padx=1, pady=1)
        body = tk.Frame(inner, bg=CARD)
        body.pack(fill="x", padx=18, pady=14)
        return body

    def note(parent: tk.Misc, text: str) -> None:
        tk.Label(
            parent,
            text=text,
            bg=CARD,
            fg=MUTED,
            font=("Segoe UI", 10),
            wraplength=560,
            justify="left",
            anchor="w",
        ).pack(anchor="w", pady=(10, 0))

    section("Launch")
    launch_card = card()
    state_var = tk.StringVar(value="Checking the proxy")
    tk.Label(launch_card, textvariable=state_var, bg=CARD, fg=TEXT, font=("Segoe UI", 12)).pack(anchor="w")
    actions = tk.Frame(launch_card, bg=CARD)
    actions.pack(anchor="w", pady=(14, 0))
    launch_button = _button(actions, "Launch Incog", lambda: None, "primary")
    launch_button.pack(side="left")
    note(launch_card, "Opens Incog in the browser chosen below. Starts the proxy first when it is stopped.")

    browser_row = tk.Frame(launch_card, bg=CARD)
    browser_row.pack(fill="x", pady=(18, 0))
    tk.Label(browser_row, text="Browser", bg=CARD, fg=TEXT, font=("Segoe UI", 11)).pack(anchor="w")
    names = [label for _key, label in BROWSERS]
    current = dict(BROWSERS)[str(saved["browser"])]
    browser_var = tk.StringVar(value=current)
    style.configure(
        "Incog.TCombobox",
        fieldbackground=CARD,
        background=CARD,
        foreground=TEXT,
        arrowcolor=TEXT,
        bordercolor=LINE_STRONG,
        lightcolor=CARD,
        darkcolor=CARD,
        padding=8,
    )
    style.map(
        "Incog.TCombobox",
        fieldbackground=[("readonly", CARD)],
        foreground=[("readonly", TEXT)],
        selectbackground=[("readonly", CARD)],
        selectforeground=[("readonly", TEXT)],
    )
    win.option_add("*TCombobox*Listbox.background", CARD)
    win.option_add("*TCombobox*Listbox.foreground", TEXT)
    win.option_add("*TCombobox*Listbox.selectBackground", "#2a2a2a")
    win.option_add("*TCombobox*Listbox.selectForeground", TEXT)
    win.option_add("*TCombobox*Listbox.font", "Segoe UI 11")
    browser_box = ttk.Combobox(
        browser_row,
        textvariable=browser_var,
        values=names,
        state="readonly",
        style="Incog.TCombobox",
        font=("Segoe UI", 11),
    )
    browser_box.pack(anchor="w", fill="x", pady=(8, 0))

    def on_browser(_event: object | None = None) -> None:
        label = browser_var.get()
        choice = next(key for key, name in BROWSERS if name == label)
        data = load_settings()
        data["browser"] = choice
        save_settings(data)

    browser_box.bind("<<ComboboxSelected>>", on_browser)

    cmd_row = tk.Frame(launch_card, bg=CARD)
    cmd_row.pack(fill="x", pady=(18, 0))
    cmd_text = tk.Frame(cmd_row, bg=CARD)
    cmd_text.pack(side="left", fill="x", expand=True)
    tk.Label(cmd_text, text="Show command window", bg=CARD, fg=TEXT, font=("Segoe UI", 11, "bold")).pack(anchor="w")
    tk.Label(
        cmd_text,
        text="Off is the default. Turn it on to see the proxy log in a command window.",
        bg=CARD,
        fg=MUTED,
        font=("Segoe UI", 10),
        wraplength=520,
        justify="left",
    ).pack(anchor="w", pady=(4, 0))
    cmd_var = tk.BooleanVar(value=bool(saved["show_cmd"]))

    def on_cmd() -> None:
        show = bool(cmd_var.get())
        data = load_settings()
        data["show_cmd"] = show
        save_settings(data)
        set_command_window(show)

    _switch(cmd_row, cmd_var, on_cmd).pack(side="right", padx=(16, 0))

    busy = {"launch": False, "stop": False, "update": False}

    def refresh_status() -> None:
        if not win.winfo_exists():
            return
        if not busy["stop"] and not busy["launch"]:
            if launch.server_listening():
                state_var.set("Proxy is running")
                stop_button.configure(state="normal", text="Stop proxy")
            else:
                state_var.set("Proxy is stopped")
                stop_button.configure(state="disabled", text="Stop proxy")
        try:
            win.after(400, refresh_status)
        except tk.TclError:
            pass

    def on_launch() -> None:
        if busy["launch"]:
            return
        busy["launch"] = True
        launch_button.configure(state="disabled", text="Starting...")
        state_var.set("Starting the proxy")

        def work() -> None:
            error = start_proxy()

            def done() -> None:
                busy["launch"] = False
                if win.winfo_exists():
                    launch_button.configure(state="normal", text="Launch Incog")
                if error:
                    if error != "Incog start was cancelled.":
                        state_var.set(error)
                        message(error, warning=True, owner=win.winfo_id())
                    return
                open_site()

            ui(done)

        threading.Thread(target=work, daemon=True).start()

    launch_button.configure(command=on_launch)

    section("Proxy")
    proxy_card = card()

    def on_stop() -> None:
        if busy["stop"]:
            return
        busy["stop"] = True
        stop_button.configure(state="disabled", text="Stopping...")
        state_var.set("Stopping the proxy")

        def work() -> None:
            stop_proxy()

            def done() -> None:
                busy["stop"] = False
                if win.winfo_exists():
                    state_var.set("Proxy is stopped")
                    stop_button.configure(state="disabled", text="Stop proxy")

            ui(done)

        threading.Thread(target=work, daemon=True).start()

    stop_button = _button(proxy_card, "Stop proxy", on_stop, "ghost")
    if not launch.server_listening():
        stop_button.configure(state="disabled")
    stop_button.pack(anchor="w")
    note(proxy_card, "Stops the local proxy. The tray icon stays. Launch starts it again.")

    section("Update")
    update_card = card()

    def on_update() -> None:
        if busy["update"]:
            return
        busy["update"] = True
        update_button.configure(state="disabled", text="Updating...")

        def work() -> None:
            result = update_repository(launch.ROOT)

            def done() -> None:
                busy["update"] = False
                owner = win.winfo_id() if win.winfo_exists() else None
                if win.winfo_exists():
                    update_button.configure(state="normal", text="Update")
                message(result.text, warning=not result.ok, owner=owner)
                if result.ok and result.changed:
                    restart_tray()
                    if tray_hwnd:
                        user32.PostMessageW(tray_hwnd, WM_CLOSE, 0, 0)
                    if win.winfo_exists():
                        close()

            ui(done)

        threading.Thread(target=work, daemon=True).start()

    update_button = _button(update_card, "Update", on_update, "ghost")
    update_button.pack(anchor="w")
    note(
        update_card,
        "Replaces this folder with the latest copy of this branch on GitHub. New files are added and existing files are replaced.",
    )

    section("Tray")
    tray_card = card()

    def on_remove() -> None:
        owner = win.winfo_id()
        if not ask_yes(
            "Remove Incog from the tray?\n\nThe proxy stops. Run RUN.pyw again to bring it back.",
            owner,
        ):
            return
        remove_button.configure(state="disabled", text="Removing...")

        def work() -> None:
            stop_proxy()
            set_command_window(False)

            def done() -> None:
                if tray_hwnd:
                    user32.PostMessageW(tray_hwnd, WM_CLOSE, 0, 0)
                if win.winfo_exists():
                    close()

            ui(done)

        threading.Thread(target=work, daemon=True).start()

    remove_button = _button(tray_card, "Remove from tray", on_remove, "danger")
    remove_button.pack(anchor="w")
    note(tray_card, "Removes the icon and stops Incog. Run RUN.pyw again to bring it back.")

    tk.Frame(column, bg=BG, height=28).pack()
    try:
        win.attributes("-fullscreen", True)
    except tk.TclError:
        win.state("zoomed")
    win.update_idletasks()
    _settings_hwnd = int(win.winfo_id())
    win.lift()
    win.focus_force()
    win.attributes("-topmost", True)
    win.after(400, lambda: win.attributes("-topmost", False) if win.winfo_exists() else None)
    pump()
    refresh_status()
    return win


def open_settings(tray_hwnd: wintypes.HWND) -> None:
    global _options_window, _tray_hwnd
    if _settings_hwnd and user32.IsWindow(_settings_hwnd):
        user32.ShowWindow(_settings_hwnd, SW_SHOW)
        user32.SetForegroundWindow(_settings_hwnd)
        return
    if _options_window is not None:
        return
    _tray_hwnd = tray_hwnd
    try:
        _options_window = build_options_window(tray_hwnd)
    except Exception as exc:
        _options_window = None
        message(f"Could not open Options.\n\n{exc}", warning=True, owner=tray_hwnd)
        return
    user32.SetTimer(tray_hwnd, OPTIONS_TIMER, 50, None)
    _pump_options()


def show_menu(hwnd: wintypes.HWND) -> None:
    global _menu_at
    now = time.time()
    if now - _menu_at < 0.3:
        return
    _menu_at = now
    menu = user32.CreatePopupMenu()
    for command_id, label in TRAY_COMMANDS:
        user32.AppendMenuW(menu, MF_STRING, command_id, label)
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    user32.SetForegroundWindow(hwnd)
    user32.TrackPopupMenu.restype = ctypes.c_int
    command = user32.TrackPopupMenu(
        menu,
        TPM_RIGHTBUTTON | TPM_RETURNCMD,
        point.x,
        point.y,
        0,
        hwnd,
        None,
    )
    user32.PostMessageW(hwnd, WM_NULL, 0, 0)
    user32.DestroyMenu(menu)
    if command == ID_OPTIONS:
        open_settings(hwnd)
    elif command == ID_LAUNCH:
        threading.Thread(target=launch_incog, name="incog-launch", daemon=True).start()


def run_message_loop(icon: wintypes.HICON) -> None:
    global _proc_ref, _tray_hwnd

    def wndproc(hwnd, msg, wparam, lparam):
        if msg == WM_TIMER and int(wparam) == OPTIONS_TIMER:
            _pump_options()
            return 0
        if msg == WM_APP:
            event = int(lparam) & 0xFFFFFFFF
            if event in (WM_LBUTTONUP, WM_LBUTTONDBLCLK, WM_RBUTTONUP, 0x007B, 0x0400, 0x0401):
                show_menu(hwnd)
            return 0
        if msg == WM_DESTROY:
            user32.KillTimer(hwnd, OPTIONS_TIMER)
            notify(hwnd, NIM_DELETE, icon)
            user32.PostQuitMessage(0)
            return 0
        if msg == WM_CLOSE:
            user32.DestroyWindow(hwnd)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    _proc_ref = WNDPROC(wndproc)
    instance = kernel32.GetModuleHandleW(None)
    window_class = WNDCLASSW()
    window_class.lpfnWndProc = _proc_ref
    window_class.hInstance = instance
    window_class.lpszClassName = "IncogTray"
    if not user32.RegisterClassW(ctypes.byref(window_class)):
        error = ctypes.get_last_error()
        if error != 1410:  # class already registered
            raise OSError(f"RegisterClassW failed ({error})")
    hwnd = user32.CreateWindowExW(
        0, "IncogTray", "Incog", 0, 0, 0, 0, 0, None, None, instance, None
    )
    if not hwnd:
        raise OSError(f"CreateWindowExW failed ({ctypes.get_last_error()})")
    _tray_hwnd = hwnd
    if not notify(hwnd, NIM_ADD, icon):
        raise OSError(f"Could not add the notification icon ({ctypes.get_last_error()})")
    launch.log("Incog icon is in the notification area.")
    message_box = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(message_box), None, 0, 0) != 0:
        user32.TranslateMessage(ctypes.byref(message_box))
        user32.DispatchMessageW(ctypes.byref(message_box))


def claim_mutex(wait_seconds: float = 0) -> bool:
    """Return False when a tray icon is already running."""
    global _mutex
    deadline = time.time() + wait_seconds
    while True:
        kernel32.SetLastError(0)
        handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        already_running = ctypes.get_last_error() == ERROR_ALREADY_EXISTS
        if handle and not already_running:
            _mutex = handle
            return True
        if handle:
            kernel32.CloseHandle(handle)
        if time.time() >= deadline:
            return False
        time.sleep(0.2)


def setup_main() -> None:
    ensure_no_console()
    result = launch.install_git()
    message(result + "\n\nDouble-click RUN to put Incog in the notification area.")


def run_main() -> None:
    global _icon
    ensure_no_console()
    _enable_dpi()
    if load_settings()["show_cmd"]:
        set_command_window(True)
    wait = 15 if os.environ.get("INCOG_RESTART") == "1" else 0
    if not claim_mutex(wait):
        open_site()
        return
    error = start_proxy()
    if error:
        stop_proxy()
        message(error, warning=True)
        return
    try:
        _icon = load_icon()
        run_message_loop(_icon)
    except OSError as error:
        message(str(error), warning=True)
    finally:
        stop_proxy()
        if _icon:
            user32.DestroyIcon(_icon)
            _icon = None
