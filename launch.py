"""Launch Incog locally.

The first step is `winget install microsoft.git`. If the browser engine files
are not already on disk, they are downloaded. The process then serves the
Incog UI and a Wisp tunnel in Python. Ultraviolet, Scramjet, Epoxy, and
BareMux stay in the browser.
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


def main() -> None:
    install_git()
    serve()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
