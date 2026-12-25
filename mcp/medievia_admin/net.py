"""Loopback-only TCP helpers and scripted bot (player) sessions."""
from __future__ import annotations

import asyncio
import ipaddress
import re
import secrets
import time

IAC, DONT, DO, WONT, WILL, SB, SE = 255, 254, 253, 252, 251, 250, 240
MAX_TRANSCRIPT = 64 * 1024
MAX_READ = 16 * 1024
MAX_SESSIONS = 8
MAX_CMD = 256
ANSI_RE = re.compile(rb"\x1b\[[0-9;]*[A-Za-z]")


class NetError(ValueError):
    pass


def validate_target(host: str, port: int, allowed_ports: set[int] | None = None) -> tuple[str, int]:
    """Accept only numeric loopback literals. Hostnames (even 'localhost') are refused
    so DNS/hosts-file tricks can never redirect traffic off this machine."""
    try:
        ip = ipaddress.ip_address(str(host).strip())
    except ValueError:
        raise NetError("host must be a numeric loopback address such as 127.0.0.1 or ::1") from None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if not ip.is_loopback:
        raise NetError(f"refusing non-loopback target {ip}")
    port = int(port)
    if not 1 <= port <= 65535:
        raise NetError("invalid port")
    if allowed_ports is not None and port not in allowed_ports:
        raise NetError(f"port {port} not in allowed_ports {sorted(allowed_ports)}")
    return str(ip), port


def strip_telnet(data: bytes) -> bytes:
    out, i, n = bytearray(), 0, len(data)
    while i < n:
        b = data[i]
        if b != IAC:
            out.append(b); i += 1; continue
        if i + 1 >= n:
            break
        cmd = data[i + 1]
        if cmd == IAC:
            out.append(IAC); i += 2
        elif cmd in (DO, DONT, WILL, WONT):
            i += 3
        elif cmd == SB:
            end = data.find(bytes([IAC, SE]), i + 2)
            i = n if end < 0 else end + 2
        else:
            i += 2
    return ANSI_RE.sub(b"", bytes(out))


async def port_open(host: str, port: int, timeout: float = 1.0) -> bool:
    host, port = validate_target(host, port)
    try:
        _, w = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
    except (OSError, asyncio.TimeoutError):
        return False
    w.close()
    try:
        await w.wait_closed()
    except OSError:
        pass
    return True


class BotSession:
    def __init__(self, sid, reader, writer, host, port, secrets_):
        self.id, self.reader, self.writer = sid, reader, writer
        self.host, self.port = host, port
        self.secrets = [s for s in secrets_ if s]
        self.transcript = bytearray()
        self.created = time.time()
        self.closed = False
        self._telnet_state = "data"
        self._redact_pending = ""

    def redact(self, text: str) -> str:
        for s in self.secrets:
            text = text.replace(s, "[REDACTED]")
        return text

    def _filter_telnet(self, data: bytes) -> bytes:
        out = bytearray()
        for b in data:
            state = self._telnet_state
            if state == "data":
                if b == IAC:
                    self._telnet_state = "iac"
                else:
                    out.append(b)
            elif state == "iac":
                if b == IAC:
                    out.append(b)
                    self._telnet_state = "data"
                elif b in (DO, DONT, WILL, WONT):
                    self._telnet_state = "option"
                elif b == SB:
                    self._telnet_state = "sub"
                else:
                    self._telnet_state = "data"
            elif state == "option":
                self._telnet_state = "data"
            elif state == "sub":
                if b == IAC:
                    self._telnet_state = "sub_iac"
            elif state == "sub_iac":
                self._telnet_state = "data" if b == SE else "sub"
        return ANSI_RE.sub(b"", bytes(out))

    def _redact_stream(self, text: str, final: bool = False) -> str:
        data = self._redact_pending + text
        output = []
        while data:
            match = next((s for s in self.secrets if data.startswith(s)), None)
            if match:
                output.append("[REDACTED]")
                data = data[len(match):]
            elif any(s.startswith(data) for s in self.secrets):
                if final:
                    output.append("[REDACTED]")
                    data = ""
                break
            else:
                output.append(data[0])
                data = data[1:]
        self._redact_pending = data
        return "".join(output)

    def _log(self, data: bytes):
        self.transcript += data
        if len(self.transcript) > MAX_TRANSCRIPT:
            del self.transcript[: len(self.transcript) - MAX_TRANSCRIPT]

    async def read(self, wait: float = 0.5, until: str | None = None, max_bytes: int = MAX_READ) -> str:
        wait = max(0.0, min(float(wait), 10.0))
        buf = bytearray()
        deadline = asyncio.get_running_loop().time() + wait
        while len(buf) < max_bytes:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                break
            try:
                chunk = await asyncio.wait_for(self.reader.read(min(4096, max_bytes - len(buf))), remaining)
            except asyncio.TimeoutError:
                break
            if not chunk:
                self.closed = True
                break
            buf += self._filter_telnet(chunk)
            if until and until.encode() in buf:
                break
        text = self._redact_stream(bytes(buf).decode("latin-1"), final=self.closed)
        self._log(text.encode("latin-1"))  # store only redacted text
        return text

    async def send(self, line: str, *, secret: bool = False):
        if self.closed:
            raise NetError("session closed")
        if len(line) > MAX_CMD or any(c in line for c in "\r\n\x00") or not line.isprintable():
            raise NetError(f"command must be one printable line of <= {MAX_CMD} chars")
        self.writer.write(line.encode("latin-1") + b"\r\n")
        await self.writer.drain()
        self._log(b"> " + (b"[REDACTED]" if secret else self.redact(line).encode("latin-1")) + b"\n")

    async def close(self):
        self.closed = True
        self.writer.close()
        try:
            await self.writer.wait_closed()
        except OSError:
            pass

    def info(self) -> dict:
        return {"session": self.id, "target": f"{self.host}:{self.port}", "closed": self.closed,
                "age_seconds": int(time.time() - self.created), "transcript_bytes": len(self.transcript)}


class SessionManager:
    def __init__(self, allowed_ports: set[int] | None = None, max_sessions: int = MAX_SESSIONS):
        self.allowed_ports = allowed_ports
        self.max_sessions = max_sessions
        self.sessions: dict[str, BotSession] = {}
        self._open_lock = asyncio.Lock()

    def get(self, sid: str) -> BotSession:
        try:
            return self.sessions[sid]
        except KeyError:
            raise NetError(f"unknown session {sid}") from None

    async def open(self, host: str, port: int, name: str | None = None, password: str | None = None,
                   timeout: float = 5.0) -> tuple[BotSession, str]:
        host, port = validate_target(host, port, self.allowed_ports)
        async with self._open_lock:
            for sid, existing in list(self.sessions.items()):
                if existing.closed:
                    await existing.close()
                    del self.sessions[sid]
            if len(self.sessions) >= self.max_sessions:
                raise NetError("too many open sessions")
            try:
                r, w = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
            except (OSError, asyncio.TimeoutError) as e:
                raise NetError(f"cannot connect to {host}:{port}: {e.__class__.__name__}") from None
            s = BotSession(secrets.token_hex(4), r, w, host, port, [password] if password else [])
            self.sessions[s.id] = s
            try:
                text = await s.read(2.0, until="known on Medievia?")
                if name:
                    await s.send(name)
                    text += await s.read(2.0, until="Password:")
                    if password:
                        await s.send(password, secret=True)
                        text += await s.read(2.0)
                return s, text
            except BaseException:
                await s.close()
                self.sessions.pop(s.id, None)
                raise

    async def close(self, sid: str):
        s = self.get(sid)
        await s.close()
        del self.sessions[sid]

    async def close_all(self):
        for sid in list(self.sessions):
            await self.close(sid)
