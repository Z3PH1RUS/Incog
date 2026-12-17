"""Windows notification-area icon for the Python Incog proxy.

Double-click RUN.pyw. Left-click or Launch opens the browser.
Right-click Update replaces this folder with the latest GitHub copy of the
same branch. Right-click Close stops the proxy and removes the icon.
"""

from __future__ import annotations

import ctypes
import os
import shutil
import struct
import subprocess
import sys
import threading
import time
import webbrowser
from ctypes import wintypes
from pathlib import Path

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
WM_APP = 0x8000
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
MF_STRING = 0
TPM_RIGHTBUTTON = 0x0002
TPM_RETURNCMD = 0x0100
SW_HIDE = 0
IDI_APPLICATION = 32512
ERROR_ALREADY_EXISTS = 183
MB_ICONINFORMATION = 0x40
MB_ICONWARNING = 0x30
MB_TOPMOST = 0x00040000
ID_LAUNCH = 1
ID_UPDATE = 2
ID_CLOSE = 3
MUTEX_NAME = "Local\\IncogTray"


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

_proc_ref: WNDPROC | None = None
_mutex = None
_icon = None


def message(text: str, warning: bool = False, owner: wintypes.HWND | None = None) -> None:
    launch.log(text)
    flags = MB_TOPMOST | (MB_ICONWARNING if warning else MB_ICONINFORMATION)
    user32.MessageBoxW(owner, text, "Incog", flags)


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


def apply_update(hwnd: wintypes.HWND) -> None:
    result = update_repository(launch.ROOT)
    message(result.text, warning=not result.ok, owner=hwnd)
    if result.ok and result.changed:
        restart_tray()
        user32.DestroyWindow(hwnd)


def show_menu(hwnd: wintypes.HWND) -> None:
    menu = user32.CreatePopupMenu()
    user32.AppendMenuW(menu, MF_STRING, ID_LAUNCH, "Launch")
    user32.AppendMenuW(menu, MF_STRING, ID_UPDATE, "Update")
    user32.AppendMenuW(menu, MF_STRING, ID_CLOSE, "Close")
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
    if command == ID_LAUNCH:
        open_site()
    elif command == ID_UPDATE:
        apply_update(hwnd)
    elif command == ID_CLOSE:
        user32.DestroyWindow(hwnd)


def run_message_loop(icon: wintypes.HICON) -> None:
    global _proc_ref

    def wndproc(hwnd, msg, wparam, lparam):
        if msg == WM_APP:
            event = int(lparam) & 0xFFFFFFFF
            if event in (WM_LBUTTONUP, WM_LBUTTONDBLCLK, 0x0400):
                open_site()
            elif event == WM_RBUTTONUP:
                show_menu(hwnd)
            return 0
        if msg == WM_DESTROY:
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
    wait = 15 if os.environ.get("INCOG_RESTART") == "1" else 0
    if not claim_mutex(wait):
        open_site()
        return
    failure: list[str] = []

    def serve() -> None:
        try:
            launch.serve(open_browser=False)
        except SystemExit as exc:
            failure.append(str(exc) or "Incog stopped.")
        except Exception as exc:
            failure.append(str(exc))

    thread = threading.Thread(target=serve, name="incog", daemon=True)
    thread.start()
    deadline = time.time() + 120
    while time.time() < deadline:
        if failure:
            message(failure[0], warning=True)
            return
        if launch.server_listening():
            break
        time.sleep(0.1)
    else:
        launch.stop_server()
        message("Incog did not start. See %TEMP%\\incog-py.log", warning=True)
        return
    try:
        _icon = load_icon()
        run_message_loop(_icon)
    except OSError as error:
        message(str(error), warning=True)
    finally:
        launch.stop_server()
        thread.join(timeout=5)
        if _icon:
            user32.DestroyIcon(_icon)
            _icon = None
