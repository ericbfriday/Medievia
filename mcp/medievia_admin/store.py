"""Safe, confined access to the game's save/ directory and backups."""
from __future__ import annotations

import fcntl
import io
import os
import secrets
import stat
import tarfile
import time
from contextlib import contextmanager, nullcontext
from pathlib import Path

from . import pfile

MAX_PFILE_BYTES = 1 << 20  # real files are ~2-3 KiB; refuse anything absurd


class StoreError(ValueError):
    pass


class SaveStore:
    def __init__(self, save_dir: Path, backup_dir: Path, max_backups: int = 20):
        self.save_dir = Path(save_dir).resolve()
        self.backup_dir = Path(backup_dir).resolve()
        if not 1 <= max_backups <= 1000:
            raise StoreError("max_backups must be 1-1000")
        self.max_backups = max_backups
        if not self.save_dir.is_dir():
            raise StoreError(f"save_dir does not exist: {self.save_dir}")
        if self.backup_dir == self.save_dir or self.save_dir in self.backup_dir.parents:
            raise StoreError("backup_dir must not be inside save_dir")

    # ---- paths -------------------------------------------------------
    def path_for(self, name: str) -> Path:
        pfile.validate_name(name)
        p = self.save_dir / name[0].lower() / name
        if p.parent.resolve().parent != self.save_dir:
            raise StoreError("save path escapes save_dir")
        return p

    @contextmanager
    def _lock(self):
        with open(self.save_dir / ".mcp-admin.lock", "a") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)

    def _read(self, p: Path) -> bytes:
        try:
            st = os.lstat(p)
        except FileNotFoundError:
            raise StoreError(f"no such player: {p.name}") from None
        if not stat.S_ISREG(st.st_mode):
            raise StoreError("refusing non-regular file or symlink")
        if st.st_size > MAX_PFILE_BYTES:
            raise StoreError("player file too large")
        fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as fh:
            return fh.read(MAX_PFILE_BYTES + 1)

    def _atomic_write(self, p: Path, data: bytes, mode: int = 0o644, *, exclusive: bool = False) -> None:
        p.parent.mkdir(mode=0o755, exist_ok=True)
        if p.parent.is_symlink():
            raise StoreError("refusing symlinked letter directory")
        tmp = p.parent / f".{p.name}.{secrets.token_hex(6)}.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            if exclusive:
                os.link(tmp, p)  # atomic refusal if any destination already exists
                tmp.unlink()
            else:
                os.replace(tmp, p)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise

    # ---- players -----------------------------------------------------
    def list_players(self, prefix: str = "", limit: int = 200) -> list[str]:
        limit = max(1, min(int(limit), 1000))
        out = []
        for d in sorted(self.save_dir.iterdir()):
            if not d.is_dir() or d.is_symlink() or len(d.name) != 1:
                continue
            for f in sorted(d.iterdir()):
                if f.is_file() and not f.is_symlink() and pfile.NAME_RE.match(f.name) \
                        and f.name.lower().startswith(prefix.lower()):
                    out.append(f.name)
                    if len(out) >= limit:
                        return out
        return out

    def exists(self, name: str) -> bool:
        return self.path_for(name).exists()

    def load(self, name: str):
        return pfile.parse(self._read(self.path_for(name)))

    def get(self, name: str) -> dict:
        rec, tail = self.load(name)
        return pfile.summary(rec, len(tail))

    def create(self, name: str, password: str, **kw) -> dict:
        p = self.path_for(name)
        rec = pfile.new_record(name, password, **kw)
        with self._lock():
            # Case-insensitive collision check (game capitalises the first letter only).
            if any(n.lower() == name.lower() for n in self.list_players(name, 1000)):
                raise StoreError(f"player already exists: {name}")
            self._atomic_write(p, pfile.serialize(rec), exclusive=True)
        return pfile.summary(rec)

    def set_password(self, name: str, password: str) -> dict:
        p = self.path_for(name)
        with self._lock():
            rec, tail = pfile.parse(self._read(p))
            rec.pwd = pfile.legacy_hash(password, pfile._s(rec.name) or name)
            self._atomic_write(p, pfile.serialize(rec, tail), stat.S_IMODE(os.lstat(p).st_mode))
        return pfile.summary(rec, len(tail))

    def verify_password(self, name: str, password: str) -> bool:
        rec, _ = self.load(name)
        return pfile.check_password(rec, password)

    # ---- backups -----------------------------------------------------
    def backup(self, label: str = "", *, _locked: bool = False) -> dict:
        label = "".join(c for c in label if c.isalnum() or c in "-_")[:32]
        self.backup_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        now = time.time_ns()
        name = time.strftime("save-%Y%m%dT%H%M%S", time.gmtime(now // 10**9)) + f".{now % 10**9:09d}Z-{secrets.token_hex(3)}" + (f"-{label}" if label else "") + ".tar.gz"
        dest = self.backup_dir / name
        count = 0
        with nullcontext() if _locked else self._lock():
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:gz") as tar:
                for root, dirs, files in os.walk(self.save_dir, followlinks=False):
                    dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(root, d)))
                    for f in sorted(files):
                        fp = Path(root) / f
                        if f.startswith(".") or fp.is_symlink() or not fp.is_file():
                            continue
                        tar.add(fp, arcname=str(fp.relative_to(self.save_dir)), recursive=False)
                        count += 1
            fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(buf.getvalue())
            pruned = self._prune(keep=name)
        return {"backup": name, "files": count, "bytes": dest.stat().st_size, "pruned": pruned}

    def list_backups(self) -> list[dict]:
        if not self.backup_dir.is_dir():
            return []
        return [{"backup": p.name, "bytes": p.stat().st_size, "mtime": int(p.stat().st_mtime)}
                for p in sorted(self.backup_dir.glob("save-*.tar.gz"))]

    def _prune(self, keep: str) -> list[str]:
        items = [p for p in sorted(self.backup_dir.glob("save-*.tar.gz")) if p.name != keep]
        items.append(self.backup_dir / keep)
        gone = []
        for p in items[: max(0, len(items) - self.max_backups)]:
            p.unlink()
            gone.append(p.name)
        return gone

    def restore_player(self, backup: str, name: str) -> dict:
        """Restore one player file from a backup, after snapshotting the current saves."""
        if "/" in backup or not backup.startswith("save-") or not backup.endswith(".tar.gz"):
            raise StoreError("invalid backup name")
        src = self.backup_dir / backup
        pfile.validate_name(name)
        member = f"{name[0].lower()}/{name}"
        with tarfile.open(src, "r:gz") as tar:
            try:
                info = tar.getmember(member)
            except KeyError:
                raise StoreError(f"{name} not in {backup}") from None
            if not info.isfile() or info.size > MAX_PFILE_BYTES:
                raise StoreError("unsafe backup member")
            data = tar.extractfile(info).read()
        pfile.parse(data)  # validate before touching live data
        with self._lock():
            pre = self.backup(f"pre-restore-{name}", _locked=True)
            self._atomic_write(self.path_for(name), data)
        return {"restored": name, "from": backup, "safety_backup": pre["backup"]}

    def status(self) -> dict:
        players = self.list_players(limit=1000)
        return {"save_dir": str(self.save_dir), "backup_dir": str(self.backup_dir),
                "player_files": len(players), "player_files_capped_at": 1000,
                "backups": len(self.list_backups()),
                "save_dir_writable": os.access(self.save_dir, os.W_OK)}
