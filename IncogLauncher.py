"""Incog launcher.

Double-click IncogLauncher.py, or the Incog shortcut beside it.
The shortcut uses the Incog hat. The launcher opens on Launch, and the
tray icon stays. Left-click or right-click that icon for Options and Launch.
"""

from __future__ import annotations

import base64
import hashlib
import http.server
import io
import ipaddress
import itertools
import json
import os
import queue
import re
import shutil
import socket
import socketserver
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import traceback
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "public"
HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "3000"))
BUFFER_SIZE = 128
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
CGNAT = ipaddress.ip_network("100.64.0.0/10")

MOUNTS = (
    ("/uv/", ROOT / "engines/@titaniumnetwork-dev/ultraviolet/dist"),
    ("/epoxy/", ROOT / "engines/@mercuryworkshop/epoxy-transport/dist"),
    ("/baremux/", ROOT / "engines/@mercuryworkshop/bare-mux/dist"),
    ("/scram/", ROOT / "engines/@mercuryworkshop/scramjet/dist"),
)
# Browser bundles. Integrity values are pinned here.
ENGINE_PACKAGES = (
    (
        "https://registry.npmjs.org/@titaniumnetwork-dev/ultraviolet/-/ultraviolet-3.2.10.tgz",
        "sha512-Sf0Leb+NMEwFA8EQxCLW/wJW6TNR/EITBPKHadiq4DNOEbgXJdmIW8PKmsNkyOvAIN6o2peE86S6qxQt6ft1Ew==",
        "engines/@titaniumnetwork-dev/ultraviolet",
        "dist/uv.bundle.js",
    ),
    (
        "https://registry.npmjs.org/@mercuryworkshop/epoxy-transport/-/epoxy-transport-2.1.28.tgz",
        "sha512-lv/Kfdn37y8ZCXQaIT3Ebj4OSztBqeXdbR9rchbHQBKIw/fNSQJLGNBHV5ScXSzqt7NCwv8ZiZx7urRyk7Ua/Q==",
        "engines/@mercuryworkshop/epoxy-transport",
        "dist/index.mjs",
    ),
    (
        "https://registry.npmjs.org/@mercuryworkshop/bare-mux/-/bare-mux-2.1.9.tgz",
        "sha512-fiOqWm3VP0Bl8T+0l+qnb7ab9zO+PpKVbtJvOnMsefUv6kWIaoDtqyr9hd/t4gA8oBwgtyZVqIwO2J9nKY9ylw==",
        "engines/@mercuryworkshop/bare-mux",
        "dist/worker.js",
    ),
    (
        "https://registry.npmjs.org/@mercuryworkshop/scramjet/-/scramjet-1.1.0.tgz",
        "sha512-T/9GZqAQX42eYr/t6VGR2m9J4BtIuncRkANo8hBVTGskrr522yuhaADhSu+65DYlhUyQnLUjDikuNYzlgv0Ejw==",
        "engines/@mercuryworkshop/scramjet",
        "dist/scramjet.wasm.wasm",
    ),
)
REQUIRED = (
    PUBLIC / "index.html",
    PUBLIC / "sw.js",
    *(ROOT / folder / marker for _url, _integrity, folder, marker in ENGINE_PACKAGES),
)
HOST_BLOCK = (
    re.compile(r"^(.*\.)?localhost$", re.I),
    re.compile(r"^(.*\.)?local$", re.I),
    re.compile(r"^(.*\.)?internal$", re.I),
    re.compile(r"^metadata\.google\.internal$", re.I),
    re.compile(r"^metadata\.goog$", re.I),
    re.compile(r"^metadata$", re.I),
    re.compile(r"^kubernetes(\.default(\.svc(\.cluster\.local)?)?)?$", re.I),
)
MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".map": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".txt": "text/plain; charset=utf-8",
    ".wasm": "application/wasm",
    ".woff2": "font/woff2",
}

CONNECT = 0x01
DATA = 0x02
CONTINUE = 0x03
CLOSE = 0x04
INFO = 0x05
TCP = 0x01
UDP = 0x02
VOLUNTARY = 0x02
NETWORK = 0x03
UNREACHABLE = 0x42
NO_RESPONSE = 0x43
REFUSED = 0x44
HOST_BLOCKED = 0x48

_conn_ids = itertools.count(1)


def _next_id() -> int:
    return next(_conn_ids)


LOG_PATH = Path(os.environ.get("TEMP", ".")) / "incog-py.log"


def log(message: str) -> None:
    try:
        print(message, flush=True)
    except Exception:
        pass
    try:
        with LOG_PATH.open("a", encoding="utf-8") as handle:
            handle.write(message + "\n")
    except OSError:
        pass


def install_git() -> str:
    """Run `winget install microsoft.git` before the proxy starts."""
    command = [
        "winget",
        "install",
        "microsoft.git",
        "--accept-package-agreements",
        "--accept-source-agreements",
        "--disable-interactivity",
    ]
    log("Running: winget install microsoft.git")
    # pythonw has no console. Give winget a hidden window so it can still run.
    flags = 0
    if sys.stdout is None or not getattr(sys.stdout, "isatty", lambda: False)():
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        completed = subprocess.run(command, check=False, creationflags=flags)
    except FileNotFoundError:
        message = "winget was not found. Continuing so the proxy can still start."
        log(message)
        return message
    code = completed.returncode
    # 0x8A15002B update not applicable, 0x8A150061 already installed.
    if code in (0, -1978335189, -1978335135, 2316632107, 2316632161):
        message = "Git install step finished."
        log(message)
        return message
    message = f"winget install microsoft.git exited {code}. The proxy will still start."
    log(message)
    return message


def ip_blocked(value: str) -> bool:
    text = value.strip().strip("[]").split("%", 1)[0]
    if text.lower().startswith("::ffff:"):
        text = text[7:]
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip.version == 4 and ip in CGNAT:
        return True
    return (
        ip.is_multicast
        or ip.is_loopback
        or ip.is_unspecified
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_private
        or not ip.is_global
    )


def name_blocked(hostname: str) -> bool:
    host = hostname.strip().strip("[]").rstrip(".").lower()
    if not host:
        return True
    return any(pattern.search(host) for pattern in HOST_BLOCK)


def lookup_public_ip(hostname: str) -> str:
    host = hostname.strip().strip("[]").rstrip(".")
    if name_blocked(host):
        raise PermissionError(host)
    literal = host.split("%", 1)[0]
    try:
        ipaddress.ip_address(literal)
    except ValueError:
        literal = ""
    if literal:
        if ip_blocked(literal):
            raise PermissionError(host)
        return literal
    for family in (socket.AF_INET, socket.AF_INET6):
        try:
            infos = socket.getaddrinfo(host, None, family, socket.SOCK_STREAM)
        except socket.gaierror:
            continue
        if not infos:
            continue
        address = infos[0][4][0]
        if ip_blocked(address):
            raise PermissionError(host)
        return address
    raise socket.gaierror(f"no address for {host}")


def packet(kind: int, stream_id: int, payload: bytes = b"") -> bytes:
    return struct.pack("<BI", kind, stream_id) + payload


def info_packet() -> bytes:
    # Wisp v2 INFO plus the UDP extension, matching wisp-js defaults.
    extensions = struct.pack("<bI", 0x01, 0)
    return packet(INFO, 0, struct.pack("<BB", 2, 0) + extensions)


def content_type(path: Path) -> str:
    name = path.name.lower()
    if name.endswith(".wasm"):
        return "application/wasm"
    return MIME.get(path.suffix.lower(), "application/octet-stream")


def safe_file(root: Path, relative: str) -> Path | None:
    parts = []
    for part in relative.replace("\\", "/").split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            return None
        parts.append(part)
    if not parts:
        return None
    candidate = root.joinpath(*parts).resolve()
    root_resolved = root.resolve()
    if candidate != root_resolved and root_resolved not in candidate.parents:
        return None
    return candidate if candidate.is_file() else None


def resolve_static(url_path: str) -> Path | None:
    relative = url_path.lstrip("/")
    if not relative or relative.endswith("/"):
        relative = f"{relative}index.html"
    public_hit = safe_file(PUBLIC, relative)
    if public_hit:
        return public_hit
    if "." not in Path(relative).name:
        public_hit = safe_file(PUBLIC, relative + ".html")
        if public_hit:
            return public_hit
    for prefix, root in MOUNTS:
        if not url_path.startswith(prefix):
            continue
        mounted = url_path[len(prefix) :]
        if not mounted or mounted.endswith("/"):
            mounted = f"{mounted}index.html"
        return safe_file(root, mounted)
    return None


def fallback_blocked(url_path: str) -> bool:
    return (
        url_path.startswith("/uv/")
        or url_path.startswith("/scramjet/")
        or url_path.startswith("/wisp/")
        or url_path.startswith("/api/")
    )


class Stream:
    def __init__(self, stream_id: int, hostname: str, port: int, kind: int):
        self.stream_id = stream_id
        self.hostname = hostname
        self.port = port
        self.kind = kind
        self.queue: queue.Queue[bytes | None] = queue.Queue(maxsize=BUFFER_SIZE * 2)
        self.ready = threading.Event()
        self.sock: socket.socket | None = None
        self.packets = 0
        self.closed = False


class WispConnection:
    def __init__(self, rfile, wfile, version: int):
        self.rfile = rfile
        self.wfile = wfile
        self.version = version
        self.lock = threading.RLock()
        self.streams: dict[int, Stream] = {}
        self.alive = True
        self.conn_id = f"{_next_id():08x}"

    def send_frame(self, opcode: int, payload: bytes) -> None:
        size = len(payload)
        header = bytes([0x80 | opcode])
        if size < 126:
            header += bytes([size])
        elif size < 65536:
            header += bytes([126]) + struct.pack("!H", size)
        else:
            header += bytes([127]) + struct.pack("!Q", size)
        with self.lock:
            if not self.alive:
                return
            self.wfile.write(header + payload)
            self.wfile.flush()

    def send_packet(self, payload: bytes) -> None:
        self.send_frame(0x02, payload)

    def send_close(self, stream_id: int, reason: int) -> None:
        self.send_packet(packet(CLOSE, stream_id, bytes([reason])))

    def send_stream_data(self, stream: Stream, data: bytes) -> bool:
        with self.lock:
            if not self.alive or stream.closed:
                return False
            self.send_frame(0x02, packet(DATA, stream.stream_id, data))
            return True

    def advertise(self, stream: Stream) -> None:
        if stream.kind != TCP:
            return
        free = max(0, stream.queue.maxsize - stream.queue.qsize())
        credit = min(BUFFER_SIZE, free)
        try:
            self.send_packet(packet(CONTINUE, stream.stream_id, struct.pack("<I", credit)))
        except OSError:
            self.alive = False

    def read_exact(self, size: int) -> bytes:
        chunks = []
        remaining = size
        while remaining:
            chunk = self.rfile.read(remaining)
            if not chunk:
                raise ConnectionError("websocket closed")
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def read_frame(self) -> tuple[int, int, bytes]:
        first, second = self.read_exact(2)
        opcode = first & 0x0F
        fin = first & 0x80
        length = second & 0x7F
        if length == 126:
            length = struct.unpack("!H", self.read_exact(2))[0]
        elif length == 127:
            length = struct.unpack("!Q", self.read_exact(8))[0]
        if length > 16 * 1024 * 1024:
            raise ValueError("websocket frame is too large")
        mask = self.read_exact(4) if second & 0x80 else b""
        payload = self.read_exact(length) if length else b""
        if mask:
            payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        return fin, opcode, payload

    def read_message(self) -> bytes | None:
        parts: list[bytes] = []
        opcode = None
        while self.alive:
            fin, op, payload = self.read_frame()
            if op == 0x08:
                self.alive = False
                code = struct.unpack("!H", payload[:2])[0] if len(payload) >= 2 else 0
                log(f"({self.conn_id}) websocket close {code}")
                try:
                    self.send_frame(0x08, payload[:2])
                except OSError:
                    pass
                return None
            if op == 0x09:
                self.send_frame(0x0A, payload)
                continue
            if op == 0x0A:
                continue
            if op == 0x00:
                parts.append(payload)
            elif op in (0x01, 0x02):
                opcode = op
                parts = [payload]
            if fin:
                if opcode == 0x01:
                    log(f"({self.conn_id}) ignored a text websocket frame")
                    parts = []
                    opcode = None
                    continue
                return b"".join(parts)
        return None

    def cleanup(self) -> None:
        self.alive = False
        for stream in list(self.streams.values()):
            self.drop_stream(stream, notify=False)
        self.streams.clear()

    def drop_stream(self, stream: Stream, notify: bool, reason: int = VOLUNTARY) -> None:
        with self.lock:
            already = stream.closed
            stream.closed = True
        stream.ready.set()
        try:
            stream.queue.put_nowait(None)
        except queue.Full:
            pass
        sock = stream.sock
        stream.sock = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        if notify and not already:
            self.send_close(stream.stream_id, reason)

    def open_stream(self, stream: Stream) -> None:
        def pump_down() -> None:
            sock = stream.sock
            if sock is None:
                return
            try:
                while self.alive and not stream.closed:
                    data = sock.recv(65535 if stream.kind == UDP else 65536)
                    if not data:
                        self.drop_stream(stream, notify=True, reason=VOLUNTARY)
                        self.streams.pop(stream.stream_id, None)
                        return
                    step = len(data) if stream.kind == UDP else 16384
                    for offset in range(0, len(data), step):
                        if not self.send_stream_data(stream, data[offset : offset + step]):
                            return
            except OSError:
                if self.alive and not stream.closed:
                    self.drop_stream(stream, notify=True, reason=NETWORK)
                    self.streams.pop(stream.stream_id, None)

        def pump_up() -> None:
            if not stream.ready.wait(30) or stream.sock is None:
                return
            try:
                while self.alive and not stream.closed:
                    try:
                        item = stream.queue.get(timeout=0.5)
                    except queue.Empty:
                        continue
                    if item is None or stream.closed or stream.sock is None:
                        return
                    stream.sock.sendall(item)
                    self.advertise(stream)
            except OSError:
                if self.alive and not stream.closed:
                    self.drop_stream(stream, notify=True, reason=NETWORK)
                    self.streams.pop(stream.stream_id, None)

        def worker() -> None:
            reason = NETWORK
            try:
                if name_blocked(stream.hostname) or not (0 < stream.port < 65536):
                    reason = HOST_BLOCKED
                    raise PermissionError(stream.hostname)
                if stream.kind not in (TCP, UDP):
                    reason = HOST_BLOCKED
                    raise PermissionError("stream type")
                address = lookup_public_ip(stream.hostname)
                ip = ipaddress.ip_address(address.split("%", 1)[0])
                family = socket.AF_INET6 if ip.version == 6 else socket.AF_INET
                kind = socket.SOCK_DGRAM if stream.kind == UDP else socket.SOCK_STREAM
                sock = socket.socket(family, kind)
                sock.settimeout(20)
                target = (address, stream.port, 0, 0) if ip.version == 6 else (address, stream.port)
                try:
                    sock.connect(target)
                except ConnectionRefusedError:
                    reason = REFUSED
                    raise
                except socket.timeout:
                    reason = NO_RESPONSE
                    raise
                except OSError:
                    reason = UNREACHABLE
                    raise
                sock.settimeout(None)
                if stream.kind == TCP:
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                if stream.closed:
                    sock.close()
                    return
                stream.sock = sock
                stream.ready.set()
                threading.Thread(target=pump_down, name=f"wisp-{stream.stream_id}-down", daemon=True).start()
                pump_up()
                return
            except PermissionError:
                reason = HOST_BLOCKED
                log(f"({self.conn_id}) blocked {stream.hostname}:{stream.port}")
            except socket.gaierror as error:
                reason = UNREACHABLE
                log(f"({self.conn_id}) {stream.hostname}:{stream.port} failed ({error})")
            except OSError as error:
                log(f"({self.conn_id}) {stream.hostname}:{stream.port} failed ({error})")
            if not stream.closed:
                self.drop_stream(stream, notify=True, reason=reason)
                self.streams.pop(stream.stream_id, None)

        threading.Thread(target=worker, name=f"wisp-{stream.stream_id}", daemon=True).start()

    def handle_packet(self, blob: bytes) -> None:
        if len(blob) < 5:
            return
        kind, stream_id = struct.unpack_from("<BI", blob, 0)
        payload = blob[5:]
        if kind == INFO:
            return
        if kind == CONNECT:
            if len(payload) < 3:
                return
            stream_type, port = struct.unpack_from("<BH", payload, 0)
            hostname = payload[3:].decode("utf-8", "replace").strip()
            previous = self.streams.pop(stream_id, None)
            if previous:
                self.drop_stream(previous, notify=False)
            log(f"({self.conn_id}) opening stream to {hostname}:{port}")
            stream = Stream(stream_id, hostname, port, stream_type)
            self.streams[stream_id] = stream
            self.open_stream(stream)
            return
        stream = self.streams.get(stream_id)
        if stream is None:
            return
        if kind == DATA:
            if stream.closed:
                return
            try:
                stream.queue.put_nowait(payload)
            except queue.Full:
                log(f"({self.conn_id}) stream {stream_id} overflow, closing that stream")
                self.drop_stream(stream, notify=True, reason=NETWORK)
                self.streams.pop(stream_id, None)
                return
            self.advertise(stream)
            return
        if kind == CLOSE:
            self.streams.pop(stream_id, None)
            reason = payload[0] if payload else VOLUNTARY
            log(f"({self.conn_id}) closing stream to {stream.hostname} for reason {reason}")
            self.drop_stream(stream, notify=True, reason=reason)

    def run(self) -> None:
        log(f"({self.conn_id}) wisp v{self.version} connection")
        try:
            # Epoxy's mux wants a stream-0 CONTINUE before it will open TCP.
            # Wisp v2 also needs the INFO packet; send it immediately so neither
            # side waits on the other.
            self.send_packet(packet(CONTINUE, 0, struct.pack("<I", BUFFER_SIZE)))
            if self.version == 2:
                self.send_packet(info_packet())
            while self.alive:
                incoming = self.read_message()
                if incoming is None:
                    break
                if incoming:
                    self.handle_packet(incoming)
        except Exception as error:
            log(f"({self.conn_id}) connection ended ({type(error).__name__}: {error})")
            log(traceback.format_exc().rstrip())
        finally:
            self.cleanup()
            log(f"({self.conn_id}) wisp connection closed")


def validate_public_url(raw: str):
    value = raw.strip()
    if not re.match(r"^[a-zA-Z][a-zA-Z+\-.]*:", value):
        value = f"https://{value}"
    parsed = urllib.parse.urlsplit(value)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Enter a valid http(s) URL.")
    host = parsed.hostname
    if name_blocked(host):
        raise ValueError("That host cannot be used.")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        if ip_blocked(host):
            raise ValueError("That host cannot be used.")
        return urllib.parse.urlunsplit(parsed)
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as error:
        raise ValueError("That host cannot be used.") from error
    if not infos or any(ip_blocked(item[4][0]) for item in infos):
        raise ValueError("That host cannot be used.")
    return urllib.parse.urlunsplit(parsed)


class GuardRedirect(urllib.request.HTTPRedirectHandler):
    max_redirections = 3

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_with_curl(url: str, accept: str) -> tuple[str, bytes, str]:
    """Fetch through curl so Windows can use the OS certificate store."""
    current = validate_public_url(url)
    curl = shutil.which("curl.exe") or shutil.which("curl")
    if not curl:
        raise OSError("curl is not available")
    for _ in range(4):
        current = validate_public_url(current)
        parsed = urllib.parse.urlsplit(current)
        host = parsed.hostname or ""
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        address = lookup_public_ip(host)
        pinned = f"[{address}]" if ":" in address else address
        with tempfile.TemporaryDirectory() as folder:
            header_path = str(Path(folder) / "headers")
            body_path = str(Path(folder) / "body")
            completed = subprocess.run(
                [
                    curl,
                    "-sS",
                    "--max-redirs",
                    "0",
                    "--max-time",
                    "5",
                    "-A",
                    "IncogCloak/1.0",
                    "-H",
                    f"Accept: {accept}",
                    "--resolve",
                    f"{host}:{port}:{pinned}",
                    "-D",
                    header_path,
                    "-o",
                    body_path,
                    current,
                ],
                check=False,
                capture_output=True,
                timeout=8,
            )
            if completed.returncode != 0:
                detail = completed.stderr.decode("utf-8", "replace").strip()
                raise OSError(detail or "Could not read that site.")
            header_text = Path(header_path).read_text("utf-8", "replace")
            blocks = [block for block in header_text.split("\r\n\r\n") if block.strip()]
            header_block = blocks[-1] if blocks else ""
            status_line = header_block.splitlines()[0] if header_block else ""
            try:
                status = int(status_line.split()[1])
            except (IndexError, ValueError) as error:
                raise OSError("Could not read that site.") from error
            headers = {}
            for line in header_block.splitlines()[1:]:
                if ":" in line:
                    key, value = line.split(":", 1)
                    headers[key.strip().lower()] = value.strip()
            if 300 <= status < 400 and headers.get("location"):
                current = urllib.parse.urljoin(current, headers["location"])
                continue
            if status >= 400:
                raise OSError("Could not read that site.")
            body = Path(body_path).read_bytes()[:200_000]
            return current, body, headers.get("content-type", "")
    raise ValueError("Too many redirects.")


def fetch_with_urllib(url: str, accept: str) -> tuple[str, bytes, str]:
    current = validate_public_url(url)
    opener = urllib.request.build_opener(GuardRedirect)
    request = urllib.request.Request(
        current,
        headers={"Accept": accept, "User-Agent": "IncogCloak/1.0"},
        method="GET",
    )
    with opener.open(request, timeout=5) as response:
        final = response.geturl()
        validate_public_url(final)
        body = response.read(200_000)
        kind = response.headers.get("Content-Type", "")
        return final, body, kind


def fetch_public(url: str, accept: str) -> tuple[str, bytes, str]:
    if os.name == "nt" and (shutil.which("curl.exe") or shutil.which("curl")):
        return fetch_with_curl(url, accept)
    return fetch_with_urllib(url, accept)


def cloak_meta(raw: str) -> dict:
    final, body, _kind = fetch_public(raw, "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5")
    html = body.decode("utf-8", "replace")
    title_match = re.search(r"<title[^>]*>([^<]*)</title>", html, re.I)
    title = re.sub(r"\s+", " ", title_match.group(1) if title_match else "").strip()
    host = urllib.parse.urlsplit(final).hostname or "Cloaked tab"
    if not title:
        title = host.removeprefix("www.") or "Cloaked tab"
    title = title[:120]
    icon = ""
    for tag in re.findall(r"<link\b[^>]*>", html, re.I):
        if not re.search(r"rel\s*=\s*['\"][^'\"]*icon", tag, re.I):
            continue
        href = re.search(r"href\s*=\s*['\"]([^'\"]+)", tag, re.I)
        if not href:
            continue
        try:
            icon_url = urllib.parse.urljoin(final, href.group(1))
            _location, data, kind = fetch_public(icon_url, "image/*,*/*;q=0.8")
            mime = kind.split(";", 1)[0].strip() or "image/png"
            if mime.startswith("image/") and data:
                icon = f"data:{mime};base64,{base64.b64encode(data[:80_000]).decode()}"
                break
        except (urllib.error.URLError, ValueError, TimeoutError, OSError):
            continue
    if not icon:
        letter = (host.removeprefix("www.")[:1] or "?").upper()
        svg = (
            "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'>"
            "<rect width='64' height='64' rx='14' fill='#111'/>"
            f"<text x='32' y='42' text-anchor='middle' font-size='30' fill='#eee' "
            f"font-family='sans-serif'>{letter}</text></svg>"
        )
        icon = "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()
    return {"ok": True, "url": final, "title": title, "icon": icon}


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "Incog"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    def handle(self) -> None:
        try:
            super().handle()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            pass

    def log_message(self, fmt: str, *args) -> None:
        code = str(args[1]) if len(args) > 1 else ""
        if code not in {"200", "304"}:
            log(f"{self.address_string()} {fmt % args}")

    def version_string(self) -> str:
        return "Incog"

    def security_headers(self) -> None:
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")

    def send_bytes(self, status: int, body: bytes, mime: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.security_headers()
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_file(self, path: Path, extra: dict[str, str] | None = None) -> None:
        body = path.read_bytes()
        self.send_bytes(200, body, content_type(path), extra)

    def handle_cloak(self, query: str) -> None:
        raw = urllib.parse.parse_qs(query).get("url", [""])[0]
        try:
            payload = cloak_meta(raw)
            status = 200
        except ValueError as error:
            payload = {"ok": False, "error": str(error) or "Could not copy that site."}
            status = 400
        except (urllib.error.URLError, TimeoutError, OSError):
            payload = {"ok": False, "error": "Could not copy that site."}
            status = 400
        self.send_bytes(status, json.dumps(payload).encode(), "application/json")

    def handle_http(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        url_path = urllib.parse.unquote(parsed.path or "/")
        if url_path == "/health":
            body = json.dumps(
                {
                    "ok": True,
                    "name": "incog",
                    "engines": ["ultraviolet", "scramjet"],
                    "transport": "wisp+epoxy",
                    "runtime": "python",
                }
            ).encode()
            self.send_bytes(200, body, "application/json")
            return
        if url_path == "/api/cloak":
            self.handle_cloak(parsed.query)
            return
        if url_path.startswith("/api/"):
            self.send_bytes(404, b"Not found", "text/plain; charset=utf-8")
            return
        if url_path == "/sw.js":
            self.send_file(
                PUBLIC / "sw.js",
                {"Service-Worker-Allowed": "/", "Cache-Control": "no-store"},
            )
            return
        found = resolve_static(url_path)
        if found:
            self.send_file(found)
            return
        if self.command == "GET" and not fallback_blocked(url_path):
            self.send_file(PUBLIC / "index.html")
            return
        self.send_bytes(404, b"Not found", "text/plain; charset=utf-8")

    def websocket_protocol(self) -> str:
        raw = self.headers.get("Sec-WebSocket-Protocol", "")
        protocols = [part.strip().strip('"') for part in raw.split(",") if part.strip()]
        return protocols[0] if protocols else ""

    def handle_wisp(self) -> None:
        self.close_connection = True
        key = self.headers.get("Sec-WebSocket-Key", "")
        if not key:
            self.send_bytes(400, b"Missing websocket key", "text/plain; charset=utf-8")
            return
        accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()
        protocol = self.websocket_protocol()
        lines = [
            "HTTP/1.1 101 Switching Protocols",
            "Upgrade: websocket",
            "Connection: Upgrade",
            f"Sec-WebSocket-Accept: {accept}",
        ]
        if protocol:
            lines.append(f"Sec-WebSocket-Protocol: {protocol}")
        self.wfile.write(("\r\n".join(lines) + "\r\n\r\n").encode())
        self.wfile.flush()
        version = 2 if protocol else 1
        WispConnection(self.rfile, self.wfile, version).run()

    def do_GET(self) -> None:
        upgrade = self.headers.get("Upgrade", "")
        connection = self.headers.get("Connection", "")
        path = urllib.parse.urlsplit(self.path).path
        if upgrade or "upgrade" in connection.lower():
            log(
                f"upgrade path={path!r} upgrade={upgrade!r} connection={connection!r} "
                f"protocol={self.headers.get('Sec-WebSocket-Protocol', '')!r}"
            )
        if "websocket" in upgrade.lower() and "upgrade" in connection.lower():
            if path.rstrip("/") == "/wisp" or path.endswith("/wisp/"):
                self.handle_wisp()
                return
            self.close_connection = True
            self.send_bytes(404, b"Not found", "text/plain; charset=utf-8")
            return
        self.handle_http()

    do_HEAD = do_GET


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def sha512_b64(data: bytes) -> str:
    return base64.b64encode(hashlib.sha512(data).digest()).decode()


def download_bytes(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "IncogLaunch/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return response.read()
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        curl = shutil.which("curl.exe") or shutil.which("curl")
        if not curl:
            raise SystemExit(f"Could not download {url} ({error}).") from error
        with tempfile.TemporaryDirectory() as folder:
            target = str(Path(folder) / "package.tgz")
            completed = subprocess.run(
                [curl, "-fsSL", "--max-time", "120", "-o", target, url],
                check=False,
                capture_output=True,
                timeout=130,
            )
            if completed.returncode != 0:
                detail = completed.stderr.decode("utf-8", "replace").strip()
                raise SystemExit(detail or f"Could not download {url}.")
            return Path(target).read_bytes()


def extract_npm_tarball(data: bytes, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive.getmembers():
            name = member.name.replace("\\", "/")
            if not name.startswith("package/") or member.issym() or member.islnk():
                continue
            relative = name[len("package/") :]
            parts = []
            for part in relative.split("/"):
                if part in ("", "."):
                    continue
                if part == "..":
                    parts = []
                    break
                parts.append(part)
            if not parts:
                continue
            target = destination.joinpath(*parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if not member.isreg():
                continue
            source = archive.extractfile(member)
            if source is None:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read())


def engine_stamp() -> str:
    return "\n".join(
        f"{folder} {integrity} {marker}"
        for _url, integrity, folder, marker in ENGINE_PACKAGES
    )


def fetch_engines() -> None:
    stamp_path = ROOT / "engines" / ".incog-engine-stamp"
    current = engine_stamp()
    saved = stamp_path.read_text(encoding="utf-8") if stamp_path.is_file() else ""
    markers_ready = all(
        (ROOT / folder / marker).is_file()
        for _url, _integrity, folder, marker in ENGINE_PACKAGES
    )
    if markers_ready and saved == current:
        return
    if markers_ready and not saved:
        stamp_path.parent.mkdir(parents=True, exist_ok=True)
        stamp_path.write_text(current, encoding="utf-8")
        return
    refresh_all = bool(saved) and saved != current
    for url, integrity, folder, marker in ENGINE_PACKAGES:
        destination = ROOT / folder
        if not refresh_all and (destination / marker).is_file():
            continue
        if refresh_all and destination.exists():
            shutil.rmtree(destination)
        log(f"Downloading {url}")
        payload = download_bytes(url)
        expected = integrity.split("-", 1)[1]
        if sha512_b64(payload) != expected:
            raise SystemExit(f"Integrity check failed for {url}")
        extract_npm_tarball(payload, destination)
    stamp_path.parent.mkdir(parents=True, exist_ok=True)
    stamp_path.write_text(current, encoding="utf-8")


def ensure_assets() -> None:
    repo_files = [PUBLIC / "index.html", PUBLIC / "sw.js"]
    missing_repo = [str(path.relative_to(ROOT)) for path in repo_files if not path.is_file()]
    if missing_repo:
        raise SystemExit("This folder is not a complete Incog checkout. Missing " + ", ".join(missing_repo))
    fetch_engines()
    missing = [str(path.relative_to(ROOT)) for path in REQUIRED if not path.is_file()]
    if missing:
        raise SystemExit("Engine files are still missing after download: " + ", ".join(missing))


_httpd: "Server | None" = None
_ready = threading.Event()


def local_url(host: str = HOST, port: int = PORT) -> str:
    shown = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    return f"http://{shown}:{port}"


def server_listening() -> bool:
    return _ready.is_set()


def stop_server() -> None:
    httpd = _httpd
    if httpd is not None:
        httpd.shutdown()


def serve(
    host: str = HOST,
    port: int = PORT,
    open_browser: bool = True,
    cancel: threading.Event | None = None,
) -> None:
    global _httpd

    def cancelled() -> bool:
        return cancel is not None and cancel.is_set()

    _ready.clear()
    ensure_assets()
    if cancelled():
        log("Incog start was cancelled.")
        return
    try:
        httpd = Server((host, port), Handler)
    except OSError as error:
        raise SystemExit(f"Could not listen on {host}:{port} ({error}).") from error
    if cancelled():
        httpd.server_close()
        log("Incog start was cancelled.")
        return
    _httpd = httpd
    url = local_url(host, port)
    log(f"Incog ready at {url}")
    log("Engines: Ultraviolet + Scramjet over Wisp/Epoxy")
    log("Runtime: Python.")
    if open_browser:
        log("Leave this window open. Closing it stops Incog.")
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    else:
        log("Running in the notification area. Click the icon for Options and Launch.")
    _ready.set()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        log("Stopping.")
    finally:
        _ready.clear()
        httpd.server_close()
        if _httpd is httpd:
            _httpd = None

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
WM_OPEN_TAB = WM_APP + 1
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
    log(text)
    flags = MB_TOPMOST | (MB_ICONWARNING if warning else MB_ICONINFORMATION)
    user32.MessageBoxW(owner, text, "Incog", flags)


def ask_yes(text: str, owner: wintypes.HWND | None = None) -> bool:
    flags = MB_TOPMOST | MB_YESNO | MB_ICONWARNING
    return user32.MessageBoxW(owner, text, "Incog", flags) == IDYES


def settings_path() -> Path:
    root = os.environ.get("APPDATA") or os.environ.get("TEMP") or "."
    return Path(root) / "Incog" / "settings.json"


def load_settings() -> dict[str, object]:
    data: dict[str, object] = {
        "show_cmd": False,
        "browser": "default",
        "setup_done": False,
        "quick_launch": False,
    }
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
    if isinstance(stored.get("setup_done"), bool):
        data["setup_done"] = stored["setup_done"]
    if isinstance(stored.get("quick_launch"), bool):
        data["quick_launch"] = stored["quick_launch"]
    return data


def save_settings(data: dict[str, object]) -> None:
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    browser = data.get("browser", "default")
    if browser not in dict(BROWSERS):
        browser = "default"
    path.write_text(
        json.dumps(
            {
                "show_cmd": bool(data.get("show_cmd", False)),
                "browser": browser,
                "setup_done": bool(data.get("setup_done", False)),
                "quick_launch": bool(data.get("quick_launch", False)),
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def _stdio_to_console() -> None:
    sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
    sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)


def _stdio_to_null() -> None:
    sink = open(os.devnull, "w", encoding="utf-8")
    sys.stdout = sink
    sys.stderr = sink


def _replay_log() -> None:
    try:
        text = LOG_PATH.read_text(encoding="utf-8", errors="replace")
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
                log(f"Could not open a command window ({ctypes.get_last_error()}).")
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
            log(f"Could not attach the command window: {error}")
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
    url = local_url()
    if choice != "default":
        label = dict(BROWSERS)[choice]
        for path in browser_executables(choice):
            if path.is_file():
                subprocess.Popen([str(path), url], close_fds=True)
                log(f"Opened {url} in {label}.")
                return
        message(f"{label} is not installed. Opening the default browser.", warning=True)
    webbrowser.open(url)


def _wait_for_proxy(thread: threading.Thread | None, cancel: threading.Event | None) -> str | None:
    deadline = time.time() + 120
    while time.time() < deadline:
        if server_listening():
            return None
        if _server_error:
            return _server_error[0]
        if cancel is not None and cancel.is_set():
            return "Incog start was cancelled."
        time.sleep(0.1)
    if cancel is not None:
        cancel.set()
    stop_server()
    if thread is not None:
        thread.join(timeout=5)
    return _server_error[0] if _server_error else "Incog did not start. See %TEMP%\\incog-py.log"


def start_proxy() -> str | None:
    """Start the local proxy when it is not already running."""
    global _server_thread, _cancel
    with _server_lock:
        if server_listening():
            return None
        old = _server_thread
        old_cancel = _cancel
    if old is not None and old.is_alive():
        if old_cancel is not None and old_cancel.is_set():
            old.join(timeout=8)
        else:
            return _wait_for_proxy(old, old_cancel)
    with _server_lock:
        if server_listening():
            return None
        if _server_thread is not None and _server_thread.is_alive():
            thread = _server_thread
            cancel = _cancel
        else:
            cancel = threading.Event()
            _cancel = cancel
            _server_error.clear()

            def run_server() -> None:
                try:
                    serve(open_browser=False, cancel=cancel)
                except SystemExit as exc:
                    _server_error.append(str(exc) or "Incog stopped.")
                except Exception as exc:
                    _server_error.append(str(exc))

            thread = threading.Thread(target=run_server, name="incog", daemon=True)
            _server_thread = thread
            thread.start()
    return _wait_for_proxy(thread, cancel)


def stop_proxy() -> None:
    cancel = _cancel
    if cancel is not None:
        cancel.set()
    stop_server()
    thread = _server_thread
    if thread is not None and thread is not threading.current_thread():
        thread.join(timeout=8)


def launch_incog() -> None:
    if not is_ready():
        request_tab("launch")
        return
    error = start_proxy()
    if error:
        if error != "Incog start was cancelled.":
            message(error, warning=True)
        else:
            log(error)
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
    png = PUBLIC / "favicon.png"
    ico = Path(os.environ.get("TEMP", ".")) / "incog-tray.ico"
    if png.is_file():
        png_to_ico(png, ico)
        handle = user32.LoadImageW(None, str(ico), IMAGE_ICON, 0, 0, LR_LOADFROMFILE)
        if handle:
            log(f"Tray icon loaded from {png.name}")
            return handle
        log(f"LoadImage failed ({ctypes.get_last_error()}), using the default icon.")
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
        return UpdateResult(False, False, "Git is not installed. Open Setup and Update and choose Install Git.")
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
        [str(pythonw), str(ROOT / "IncogLauncher.py")],
        cwd=str(ROOT),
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


_pending_tab = "launch"
_TAB_NAMES = ("home", "launch", "proxy", "setup")


def is_ready() -> bool:
    return bool(load_settings().get("setup_done"))


def run_setup() -> str:
    """Install Git with winget, then remember that setup finished."""
    text = install_git()
    ready = find_git() is not None
    data = load_settings()
    data["setup_done"] = ready
    save_settings(data)
    if ready:
        return text + "\n\nGit is installed. You can launch Incog."
    return text


def write_icon_file() -> Path | None:
    png = PUBLIC / "favicon.png"
    ico = ROOT / "incog.ico"
    if not png.is_file():
        return None
    try:
        png_to_ico(png, ico)
    except (OSError, ValueError):
        return None
    return ico


def install_shortcut() -> None:
    """Put an Incog shortcut beside this file so Explorer shows the hat."""
    ico = write_icon_file()
    script = ROOT / "IncogLauncher.py"
    if ico is None or not script.is_file():
        return
    pythonw = Path(sys.executable)
    if pythonw.name.lower() == "python.exe":
        candidate = pythonw.with_name("pythonw.exe")
        if candidate.is_file():
            pythonw = candidate
    link = ROOT / "Incog.lnk"

    def quoted(value: str) -> str:
        return value.replace("'", "''")

    ps1 = Path(os.environ.get("TEMP", ".")) / "incog-shortcut.ps1"
    ps1.write_text(
        "$shell = New-Object -ComObject WScript.Shell\n"
        f"$sc = $shell.CreateShortcut('{quoted(str(link))}')\n"
        f"$sc.TargetPath = '{quoted(str(pythonw))}'\n"
        f"$sc.Arguments = '\"{quoted(str(script))}\"'\n"
        f"$sc.WorkingDirectory = '{quoted(str(ROOT))}'\n"
        f"$sc.IconLocation = '{quoted(str(ico))},0'\n"
        "$sc.Description = 'Incog'\n"
        "$sc.Save()\n",
        encoding="utf-8",
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", str(ps1)],
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        check=False,
    )


def request_tab(tab: str) -> None:
    hwnd = _tray_hwnd
    if not hwnd:
        return
    index = _TAB_NAMES.index(tab) if tab in _TAB_NAMES else 0
    user32.PostMessageW(hwnd, WM_OPEN_TAB, index, 0)


def paint_button(button: tk.Button, kind: str, enabled: bool) -> None:
    styles = {
        "primary": ("#f2f2f2", "#000000", "#ffffff"),
        "ghost": ("#1c1c1c", TEXT, "#2a2a2a"),
        "danger": (DANGER_BG, DANGER, "#3a1c1c"),
    }
    bg, fg, _hover = styles[kind]
    if enabled:
        button.configure(state="normal", bg=bg, fg=fg, highlightbackground=bg if kind == "primary" else LINE_STRONG)
        return
    button.configure(state="disabled", bg="#161616", fg=FAINT, highlightbackground="#161616")


def _dark_title(win: tk.Tk) -> None:
    try:
        get_ancestor = ctypes.windll.user32.GetAncestor
        get_ancestor.argtypes = [wintypes.HWND, wintypes.UINT]
        get_ancestor.restype = wintypes.HWND
        hwnd = get_ancestor(int(win.winfo_id()), 2) or int(win.winfo_id())
        value = ctypes.c_int(1)
        dwm = ctypes.windll.dwmapi
        dwm.DwmSetWindowAttribute.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        dwm.DwmSetWindowAttribute.restype = ctypes.c_long
        for attribute in (20, 19):
            dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:
        pass


def _place_launcher(win: tk.Tk) -> None:
    win.update_idletasks()
    rect = wintypes.RECT()
    if not user32.SystemParametersInfoW(48, 0, ctypes.byref(rect), 0):
        rect.left, rect.top = 0, 0
        rect.right, rect.bottom = win.winfo_screenwidth(), win.winfo_screenheight()
    work_w = max(860, rect.right - rect.left)
    work_h = max(560, rect.bottom - rect.top)
    width = min(1100, work_w - 24)
    height = min(680, work_h - 24)
    x = rect.left + max(0, (work_w - width) // 2)
    y = rect.top + max(0, (work_h - height) // 2)
    win.geometry(f"{width}x{height}+{x}+{y}")


def build_options_window(tray_hwnd: wintypes.HWND | int | None) -> tk.Tk:
    """Incog launcher window. Closing it leaves the tray icon running."""
    global _settings_hwnd
    _enable_dpi()
    saved = load_settings()
    win = tk.Tk()
    win.title("Incog")
    win.configure(bg=BG)
    win.minsize(860, 560)
    ico = write_icon_file()
    png = PUBLIC / "favicon.png"
    if ico is not None:
        try:
            win.iconbitmap(str(ico))
        except tk.TclError:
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
        try:
            win.after(80, pump)
        except tk.TclError:
            pass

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

    style = ttk.Style(win)
    style.theme_use("clam")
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
        fieldbackground=[("readonly", CARD), ("disabled", "#101010")],
        foreground=[("readonly", TEXT), ("disabled", FAINT)],
        selectbackground=[("readonly", CARD)],
        selectforeground=[("readonly", TEXT)],
    )
    win.option_add("*TCombobox*Listbox.background", CARD)
    win.option_add("*TCombobox*Listbox.foreground", TEXT)
    win.option_add("*TCombobox*Listbox.selectBackground", "#2a2a2a")
    win.option_add("*TCombobox*Listbox.selectForeground", TEXT)
    win.option_add("*TCombobox*Listbox.font", "Segoe UI 11")

    shell = tk.Frame(win, bg=BAR)
    shell.pack(fill="both", expand=True)
    side = tk.Frame(shell, bg=BAR, width=212)
    side.pack(side="left", fill="y")
    side.pack_propagate(False)
    main = tk.Frame(shell, bg=BG)
    main.pack(side="left", fill="both", expand=True)

    word = tk.Frame(side, bg=BAR)
    word.pack(fill="x", padx=18, pady=(22, 8))
    if png.is_file():
        try:
            mark = tk.PhotoImage(file=str(png)).subsample(10, 10)
            win._incog_mark = mark  # type: ignore[attr-defined]
            tk.Label(word, image=mark, bg=BAR).pack(anchor="w")
        except tk.TclError:
            pass
    tk.Label(
        word,
        text="INCOG",
        bg=BAR,
        fg=TEXT,
        font=("Segoe UI", 28, "bold italic"),
    ).pack(anchor="w", pady=(10, 0))
    tk.Label(
        word,
        text="LOCAL",
        bg=TEXT,
        fg="#000000",
        font=("Segoe UI", 8, "bold"),
        padx=6,
        pady=1,
    ).pack(anchor="w", pady=(8, 0))

    nav = tk.Frame(side, bg=BAR)
    nav.pack(fill="both", expand=True, padx=10, pady=(18, 0))
    tab_rows: dict[str, tuple[tk.Frame, tk.Frame, tk.Label]] = {}
    labels = (
        ("home", "Home"),
        ("launch", "Launch"),
        ("proxy", "Proxy"),
        ("setup", "Setup and Update"),
    )

    def restyle(selected: str) -> None:
        for key, (row, accent, label) in tab_rows.items():
            on = key == selected
            bg = "#1c1c1c" if on else BAR
            row.configure(bg=bg)
            accent.configure(bg="#f2f2f2" if on else BAR)
            label.configure(bg=bg, fg=TEXT if on else MUTED)

    header = tk.Frame(main, bg=BG)
    header.pack(fill="x", padx=28, pady=(22, 0))
    title_var = tk.StringVar(value="Home")
    tk.Label(header, textvariable=title_var, bg=BG, fg=TEXT, font=("Segoe UI", 28, "bold")).pack(side="left")
    _button(header, "Close", close, "ghost").pack(side="right")

    footer = tk.Frame(main, bg=BAR, height=72)
    footer.pack(side="bottom", fill="x")
    footer.pack_propagate(False)
    tk.Frame(main, bg=LINE, height=1).pack(side="bottom", fill="x")
    foot_var = tk.StringVar(value="Checking the proxy")
    tk.Label(footer, textvariable=foot_var, bg=BAR, fg=MUTED, font=("Segoe UI", 11)).pack(side="left", padx=22)

    host = tk.Frame(main, bg=BG)
    host.pack(fill="both", expand=True)
    pages: dict[str, tk.Frame] = {}
    titles = {
        "home": "Home",
        "launch": "Launch",
        "proxy": "Proxy",
        "setup": "Setup and Update",
    }

    def make_page() -> tuple[tk.Frame, tk.Frame]:
        frame = tk.Frame(host, bg=BG)
        inner = tk.Frame(frame, bg=BG)
        inner.pack(fill="both", expand=True, padx=32, pady=24)
        return frame, inner

    def show_tab(tab: str) -> None:
        if tab not in pages:
            tab = "home"
        for frame in pages.values():
            frame.pack_forget()
        pages[tab].pack(fill="both", expand=True)
        title_var.set(titles[tab])
        restyle(tab)

    for key, text in labels:
        row = tk.Frame(nav, bg=BAR, cursor="hand2")
        row.pack(fill="x")
        accent = tk.Frame(row, bg=BAR, width=3)
        accent.pack(side="left", fill="y")
        label = tk.Label(
            row,
            text=text,
            bg=BAR,
            fg=MUTED,
            font=("Segoe UI", 11),
            anchor="w",
            padx=12,
            pady=10,
            cursor="hand2",
        )
        label.pack(side="left", fill="x", expand=True)
        row.bind("<Button-1>", lambda _event, name=key: show_tab(name))
        label.bind("<Button-1>", lambda _event, name=key: show_tab(name))
        tab_rows[key] = (row, accent, label)

    def card(parent: tk.Misc) -> tk.Frame:
        shell_card = tk.Frame(parent, bg=LINE)
        shell_card.pack(fill="x", pady=(0, 14))
        inner = tk.Frame(shell_card, bg=CARD)
        inner.pack(fill="x", padx=1, pady=1)
        body = tk.Frame(inner, bg=CARD)
        body.pack(fill="x", padx=18, pady=16)
        return body

    def note(parent: tk.Misc, text: str) -> tk.Label:
        label = tk.Label(
            parent,
            text=text,
            bg=CARD,
            fg=MUTED,
            font=("Segoe UI", 10),
            wraplength=560,
            justify="left",
            anchor="w",
        )
        label.pack(anchor="w", pady=(8, 0))
        return label

    home_page, home = make_page()
    launch_page, launch_page_body = make_page()
    proxy_page, proxy_body = make_page()
    setup_page, setup_body = make_page()
    pages["home"] = home_page
    pages["launch"] = launch_page
    pages["proxy"] = proxy_page
    pages["setup"] = setup_page

    home_top = tk.Frame(home, bg=BG)
    home_top.pack(anchor="w")
    if png.is_file():
        try:
            large = tk.PhotoImage(file=str(png)).subsample(4, 4)
            win._incog_large = large  # type: ignore[attr-defined]
            tk.Label(home_top, image=large, bg=BG).pack(side="left")
        except tk.TclError:
            pass
    home_copy = tk.Frame(home_top, bg=BG)
    home_copy.pack(side="left", padx=(16, 0))
    tk.Label(home_copy, text="Incog", bg=BG, fg=TEXT, font=("Segoe UI", 28, "bold")).pack(anchor="w")
    tk.Label(
        home_copy,
        text="A local privacy proxy on this computer.",
        bg=BG,
        fg=MUTED,
        font=("Segoe UI", 12),
    ).pack(anchor="w", pady=(4, 0))

    state_var = tk.StringVar(value="Checking the proxy")
    home_card = card(home)
    tk.Label(home_card, textvariable=state_var, bg=CARD, fg=TEXT, font=("Segoe UI", 13)).pack(anchor="w")
    home_gate = tk.Label(
        home_card,
        text="",
        bg=CARD,
        fg=TEXT,
        font=("Segoe UI", 11),
        wraplength=560,
        justify="left",
        anchor="w",
    )
    home_gate.pack(anchor="w", pady=(8, 0))

    busy = {"launch": False, "stop": False, "update": False, "setup": False, "restart": False}

    def on_remove() -> None:
        owner = win.winfo_id()
        if not ask_yes(
            "Remove Incog from the tray?\n\nThe proxy stops. Run IncogLauncher.py again to bring it back.",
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

    remove_button = _button(home_card, "Remove from tray", on_remove, "danger")
    remove_button.pack(anchor="w", pady=(14, 0))
    note(home_card, "Removes the icon and stops Incog. Run IncogLauncher.py again to bring it back.")

    gate_var = tk.StringVar(value="To launch please go to the setup tab.")
    launch_card = card(launch_page_body)
    gate_label = tk.Label(
        launch_card,
        textvariable=gate_var,
        bg=CARD,
        fg=TEXT,
        font=("Segoe UI", 13),
        wraplength=560,
        justify="left",
        anchor="w",
    )
    gate_label.pack(anchor="w")
    names = [label for _key, label in BROWSERS]
    current = dict(BROWSERS).get(str(saved["browser"]), "Default browser")
    browser_var = tk.StringVar(value=current)
    tk.Label(launch_card, text="Browser", bg=CARD, fg=TEXT, font=("Segoe UI", 11)).pack(anchor="w", pady=(16, 0))
    browser_box = ttk.Combobox(
        launch_card,
        textvariable=browser_var,
        values=names,
        state="readonly",
        style="Incog.TCombobox",
        font=("Segoe UI", 11),
    )
    browser_box.pack(anchor="w", fill="x", pady=(8, 0))

    def on_browser(_event: object | None = None) -> None:
        if not is_ready():
            return
        label = browser_var.get()
        choice = next(key for key, name in BROWSERS if name == label)
        data = load_settings()
        data["browser"] = choice
        save_settings(data)

    browser_box.bind("<<ComboboxSelected>>", on_browser)
    quick_row = tk.Frame(launch_card, bg=CARD)
    quick_row.pack(fill="x", pady=(16, 0))
    quick_text = tk.Frame(quick_row, bg=CARD)
    quick_text.pack(side="left", fill="x", expand=True)
    tk.Label(quick_text, text="Quick launch", bg=CARD, fg=TEXT, font=("Segoe UI", 11, "bold")).pack(anchor="w")
    tk.Label(
        quick_text,
        text="Off is the default. Turn it on and a right-click on the tray icon opens the browser. Left-click still opens Options and Launch.",
        bg=CARD,
        fg=MUTED,
        font=("Segoe UI", 10),
        wraplength=460,
        justify="left",
    ).pack(anchor="w", pady=(4, 0))
    quick_var = tk.BooleanVar(value=bool(saved.get("quick_launch")))

    def on_quick() -> None:
        data = load_settings()
        data["quick_launch"] = bool(quick_var.get())
        save_settings(data)

    _switch(quick_row, quick_var, on_quick).pack(side="right", padx=(16, 0))
    launch_button = _button(footer, "Launch", lambda: None, "primary")
    launch_button.configure(font=("Segoe UI", 13, "bold"), padx=28, pady=8)
    launch_button.pack(side="right", padx=16, pady=14)

    def apply_gate() -> None:
        ready = is_ready()
        if ready:
            gate_var.set("Opens Incog in the browser chosen below. Starts the proxy first when it is stopped.")
            gate_label.configure(fg=MUTED)
            home_gate.configure(text="")
            foot_var.set("Ready to launch")
            browser_box.configure(state="readonly")
            if not busy["launch"]:
                launch_button.configure(text="Launch")
                paint_button(launch_button, "primary", True)
        else:
            gate_var.set("To launch please go to the setup tab.")
            gate_label.configure(fg=TEXT)
            home_gate.configure(text="To launch please go to the setup tab.")
            foot_var.set("To launch please go to the setup tab.")
            browser_box.configure(state="disabled")
            paint_button(launch_button, "primary", False)

    def on_launch() -> None:
        if not is_ready() or busy["launch"]:
            apply_gate()
            return
        busy["launch"] = True
        paint_button(launch_button, "primary", False)
        launch_button.configure(text="Starting...")
        state_var.set("Starting the proxy")

        def work() -> None:
            error = start_proxy()

            def done() -> None:
                busy["launch"] = False
                if win.winfo_exists():
                    launch_button.configure(text="Launch")
                    apply_gate()
                if error:
                    if error != "Incog start was cancelled.":
                        state_var.set(error)
                        message(error, warning=True, owner=win.winfo_id())
                    return
                open_site()

            ui(done)

        threading.Thread(target=work, daemon=True).start()

    launch_button.configure(command=on_launch)

    proxy_card = card(proxy_body)
    cmd_row = tk.Frame(proxy_card, bg=CARD)
    cmd_row.pack(fill="x")
    cmd_text = tk.Frame(cmd_row, bg=CARD)
    cmd_text.pack(side="left", fill="x", expand=True)
    tk.Label(cmd_text, text="Show command window", bg=CARD, fg=TEXT, font=("Segoe UI", 11, "bold")).pack(anchor="w")
    tk.Label(
        cmd_text,
        text="Off is the default. Turn it on to see the proxy log in a command window.",
        bg=CARD,
        fg=MUTED,
        font=("Segoe UI", 10),
        wraplength=460,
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

    address_var = tk.StringVar(value=local_url())
    tk.Label(proxy_card, text="Address", bg=CARD, fg=TEXT, font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(16, 0))
    tk.Label(proxy_card, textvariable=address_var, bg=CARD, fg=MUTED, font=("Segoe UI", 11)).pack(anchor="w", pady=(4, 0))

    def copy_address() -> None:
        url = local_url()
        address_var.set(url)
        win.clipboard_clear()
        win.clipboard_append(url)
        state_var.set("Copied the address")

    def open_log() -> None:
        if LOG_PATH.is_file():
            os.startfile(LOG_PATH)
            return
        message("The log file is not there yet.", owner=win.winfo_id())

    def open_folder() -> None:
        os.startfile(ROOT)

    proxy_actions = tk.Frame(proxy_card, bg=CARD)
    proxy_actions.pack(anchor="w", pady=(16, 0))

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
                    stop_button.configure(text="Stop proxy", state="disabled")

            ui(done)

        threading.Thread(target=work, daemon=True).start()

    def on_restart() -> None:
        if busy["restart"] or busy["stop"] or busy["launch"]:
            return
        busy["restart"] = True
        restart_button.configure(state="disabled", text="Restarting...")
        state_var.set("Restarting the proxy")

        def work() -> None:
            stop_proxy()
            error = start_proxy()

            def done() -> None:
                busy["restart"] = False
                if win.winfo_exists():
                    restart_button.configure(state="normal", text="Restart proxy")
                if error and error != "Incog start was cancelled.":
                    state_var.set(error)
                    message(error, warning=True, owner=win.winfo_id())

            ui(done)

        threading.Thread(target=work, daemon=True).start()

    stop_button = _button(proxy_actions, "Stop proxy", on_stop, "ghost")
    stop_button.pack(side="left", padx=(0, 8))
    restart_button = _button(proxy_actions, "Restart proxy", on_restart, "ghost")
    restart_button.pack(side="left", padx=(0, 8))
    _button(proxy_actions, "Copy address", copy_address, "ghost").pack(side="left", padx=(0, 8))
    more = tk.Frame(proxy_card, bg=CARD)
    more.pack(anchor="w", pady=(10, 0))
    _button(more, "Open log", open_log, "ghost").pack(side="left", padx=(0, 8))
    _button(more, "Open folder", open_folder, "ghost").pack(side="left")
    note(proxy_card, "Stop leaves the tray icon in place. Launch starts the proxy again.")

    setup_card = card(setup_body)
    setup_status = tk.StringVar(value="Checking Git")
    tk.Label(setup_card, textvariable=setup_status, bg=CARD, fg=TEXT, font=("Segoe UI", 13)).pack(anchor="w")
    setup_result = tk.StringVar(value="")
    tk.Label(
        setup_card,
        textvariable=setup_result,
        bg=CARD,
        fg=MUTED,
        font=("Segoe UI", 10),
        wraplength=560,
        justify="left",
        anchor="w",
    ).pack(anchor="w", pady=(8, 0))

    def refresh_git_status() -> None:
        if find_git() is not None and is_ready():
            setup_status.set("Git is installed.")
        elif find_git() is not None:
            setup_status.set("Git is on this computer. Run setup to finish.")
        else:
            setup_status.set("Git is not installed.")

    def on_setup() -> None:
        if busy["setup"]:
            return
        busy["setup"] = True
        setup_button.configure(state="disabled", text="Installing...")
        setup_result.set("Running winget install microsoft.git")

        def work() -> None:
            text = run_setup()

            def done() -> None:
                busy["setup"] = False
                if win.winfo_exists():
                    setup_button.configure(state="normal", text="Install Git")
                    setup_result.set(text)
                    refresh_git_status()
                    apply_gate()

            ui(done)

        threading.Thread(target=work, daemon=True).start()

    def on_update() -> None:
        if busy["update"]:
            return
        busy["update"] = True
        update_button.configure(state="disabled", text="Updating...")

        def work() -> None:
            result = update_repository(ROOT)

            def done() -> None:
                busy["update"] = False
                owner = win.winfo_id() if win.winfo_exists() else None
                if win.winfo_exists() and not (result.ok and result.changed):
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

    setup_actions = tk.Frame(setup_card, bg=CARD)
    setup_actions.pack(anchor="w", pady=(16, 0))
    setup_button = _button(setup_actions, "Install Git", on_setup, "primary")
    setup_button.pack(side="left", padx=(0, 8))
    update_button = _button(setup_actions, "Update", on_update, "ghost")
    update_button.pack(side="left")
    note(setup_card, "Install Git runs winget install microsoft.git. Update replaces this folder with the latest copy of this branch, then relaunches Incog.")

    def refresh_status() -> None:
        if not win.winfo_exists():
            return
        if not busy["stop"] and not busy["launch"] and not busy["restart"]:
            apply_gate()
            if server_listening():
                state_var.set("Proxy is running")
                stop_button.configure(state="normal", text="Stop proxy")
            else:
                state_var.set("Proxy is stopped")
                stop_button.configure(state="disabled", text="Stop proxy")
            if is_ready() and not busy["launch"]:
                foot_var.set("Proxy is running" if server_listening() else "Proxy is stopped")
        try:
            win.after(400, refresh_status)
        except tk.TclError:
            pass

    if not server_listening():
        stop_button.configure(state="disabled")
    apply_gate()
    refresh_git_status()
    win._show_tab = show_tab  # type: ignore[attr-defined]

    _place_launcher(win)
    win.update_idletasks()
    _dark_title(win)
    _settings_hwnd = int(win.winfo_id())
    show_tab(_pending_tab if _pending_tab in pages else "launch")
    win.lift()
    win.focus_force()
    win.attributes("-topmost", True)
    win.after(400, lambda: win.attributes("-topmost", False) if win.winfo_exists() else None)
    pump()
    refresh_status()
    return win

def open_settings(tray_hwnd: wintypes.HWND, tab: str = "launch") -> None:
    global _options_window, _tray_hwnd, _pending_tab
    _pending_tab = tab if tab in _TAB_NAMES else "launch"
    if _settings_hwnd and user32.IsWindow(_settings_hwnd):
        user32.ShowWindow(_settings_hwnd, SW_SHOW)
        user32.SetForegroundWindow(_settings_hwnd)
        show = getattr(_options_window, "_show_tab", None)
        if show is not None:
            try:
                show(_pending_tab)
            except tk.TclError:
                pass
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


def handle_tray_click(hwnd: wintypes.HWND, event: int) -> None:
    """Left-click opens the menu. Right-click does too, unless Quick launch is on."""
    global _menu_at
    right = event in (WM_RBUTTONUP, 0x007B)
    if right and bool(load_settings().get("quick_launch")):
        now = time.time()
        if now - _menu_at < 0.3:
            return
        _menu_at = now
        threading.Thread(target=launch_incog, name="incog-launch", daemon=True).start()
        return
    if event in (WM_LBUTTONUP, WM_LBUTTONDBLCLK, WM_RBUTTONUP, 0x007B, 0x0400, 0x0401):
        show_menu(hwnd)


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
        if msg == WM_OPEN_TAB:
            index = int(wparam)
            tab = _TAB_NAMES[index] if 0 <= index < len(_TAB_NAMES) else "launch"
            open_settings(hwnd, tab)
            return 0
        if msg == WM_APP:
            event = int(lparam) & 0xFFFFFFFF
            handle_tray_click(hwnd, event)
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
    log("Incog icon is in the notification area.")
    open_settings(hwnd, "launch")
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


def run_main() -> None:
    global _icon
    ensure_no_console()
    _enable_dpi()
    install_shortcut()
    if load_settings()["show_cmd"]:
        set_command_window(True)
    wait = 15 if os.environ.get("INCOG_RESTART") == "1" else 0
    if not claim_mutex(wait):
        if is_ready():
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


if __name__ == "__main__":
    try:
        run_main()
    except KeyboardInterrupt:
        sys.exit(0)
