"""Binary player-file (struct char_file_u) codec and legacy credential helper.

Layout mirrors src/mob.h ``struct char_file_u`` as compiled for the original
32-bit little-endian (i386) target: natural alignment, 4-byte int/long/time_t
and pointers. sizeof == 2048. Object records written after the header by
save_char_obj() are preserved verbatim and never interpreted here.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import re
import time

MAX_TONGUE, MAX_SKILLS, MAX_AFFECT = 3, 400, 25
CHARVERSIONNUMBER = 2
PWD_LEN = 10  # the game compares/stores only 10 crypt() characters
NAME_RE = re.compile(r"^[A-Z][a-z]{1,12}$")  # _parse_name + first-letter-only-uppercase rule
RESERVED = {"all", "local", "someone"}
CLASSES = {1: "magic_user", 2: "cleric", 3: "thief", 4: "warrior"}
SEXES = {0: "neutral", 1: "male", 2: "female"}

i8, u8, i16, i32 = ctypes.c_int8, ctypes.c_uint8, ctypes.c_int16, ctypes.c_int32


class Abilities(ctypes.LittleEndianStructure):
    _fields_ = [(n, i8) for n in ("str", "sta", "intel", "wis", "dex", "con")]


class Points(ctypes.LittleEndianStructure):
    _fields_ = [(n, i16) for n in ("mana", "max_mana", "hit", "max_hit", "move", "max_move", "armor")] + [
        ("gold", i32), ("exp", i32), ("hitroll", i8), ("damroll", i8)]


class Skill(ctypes.LittleEndianStructure):
    _fields_ = [("learned", i8), ("recognise", i8)]


class Affect(ctypes.LittleEndianStructure):
    _fields_ = [("type", i8), ("duration", i16), ("modifier", i8), ("location", u8),
                ("bitvector", i32), ("next", ctypes.c_uint32)]  # 32-bit pointer slot


_INT_FIELDS = ("new_comm_flags home_number wimpy autoexit clan_leader clan ansi_color eggs editzone "
               "numkills numpkills death_timer death_counter death_corpsehits multi_class iLastTown "
               "iLastInBeforeSocial iLastSocialX iLastSocialY god_display iFlags iHoloX iHoloY "
               "iNewsVersion iMount").split()


class CharFileU(ctypes.LittleEndianStructure):
    _fields_ = [
        ("version", i32), ("sex", i8), ("klass", i8), ("level", i8), ("birth", i32), ("played", i32),
        ("weight", u8), ("height", u8), ("title", ctypes.c_char * 80), ("siMoreFlags", i16),
        ("description", ctypes.c_char * 240), ("talks", i8 * MAX_TONGUE), ("load_room", i16),
        ("abilities", Abilities), ("points", Points), ("skills", Skill * MAX_SKILLS),
        ("affected", Affect * MAX_AFFECT), ("practices", u8), ("alignment", i32), ("last_logon", i32),
        ("act", u8), ("name", ctypes.c_char * 20), ("pwd", ctypes.c_char * 11),
        ("apply_saving_throw", i16 * 5), ("conditions", i32 * 3),
    ] + [(n, i32) for n in _INT_FIELDS] + [("unused", i32 * 75)]


RECORD_SIZE = ctypes.sizeof(CharFileU)
assert RECORD_SIZE == 2048, RECORD_SIZE
assert CharFileU.name.offset == 1593 and CharFileU.pwd.offset == 1613


class PlayerFileError(ValueError):
    pass


def validate_name(name: str) -> str:
    if not isinstance(name, str) or not NAME_RE.match(name) or name.lower() in RESERVED:
        raise PlayerFileError("invalid name: 2-13 ASCII letters, only the first uppercase (e.g. 'Tester')")
    return name


def validate_password(pw: str) -> str:
    if not isinstance(pw, str) or not (6 <= len(pw) <= 10) or not pw.isascii() or not pw.isprintable() or " " in pw:
        raise PlayerFileError("password must be 6-10 printable ASCII characters without spaces")
    return pw


_crypt_fn = None


def _crypt(pw: str, salt: str) -> str:
    """Call the system crypt(3) -- the same routine the game links against."""
    global _crypt_fn
    if _crypt_fn is None:
        path = ctypes.util.find_library("crypt") or "libcrypt.so.1"
        lib = ctypes.CDLL(path)
        lib.crypt.restype = ctypes.c_char_p
        lib.crypt.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
        _crypt_fn = lib.crypt
    out = _crypt_fn(pw.encode("ascii"), salt.encode("ascii"))
    if not out or out.startswith(b"*"):
        raise PlayerFileError("system crypt() rejected the input")
    return out.decode("ascii")


def legacy_hash(password: str, name: str) -> bytes:
    """Stored form used by nanny.c: strncpy(pwd, crypt(pw, name), 10)."""
    return _crypt(validate_password(password), name)[:PWD_LEN].encode("ascii")


def check_password(rec: CharFileU, password: str) -> bool:
    stored = bytes(rec.pwd)[:PWD_LEN]
    if len(stored.rstrip(b"\0")) < 2:
        return False
    return _crypt(password, stored.decode("ascii", "replace"))[:PWD_LEN].encode("ascii") == stored


def parse(data: bytes) -> tuple[CharFileU, bytes]:
    if len(data) < RECORD_SIZE:
        raise PlayerFileError(f"file too short ({len(data)} < {RECORD_SIZE} bytes)")
    return CharFileU.from_buffer_copy(data[:RECORD_SIZE]), data[RECORD_SIZE:]


def serialize(rec: CharFileU, tail: bytes = b"") -> bytes:
    return bytes(rec) + tail


def _s(b: bytes) -> str:
    return bytes(b).split(b"\0", 1)[0].decode("latin-1")


def summary(rec: CharFileU, tail_len: int = 0) -> dict:
    """Redacted view: never includes the password hash."""
    return {
        "name": _s(rec.name), "level": rec.level, "class": CLASSES.get(rec.klass, rec.klass),
        "sex": SEXES.get(rec.sex, rec.sex), "title": _s(rec.title), "version": rec.version,
        "gold": rec.points.gold, "exp": rec.points.exp, "hit": rec.points.hit, "max_hit": rec.points.max_hit,
        "played_seconds": rec.played, "birth": rec.birth, "last_logon": rec.last_logon,
        "load_room": rec.load_room, "clan": rec.clan, "multi_class": rec.multi_class,
        "password_set": len(bytes(rec.pwd).rstrip(b"\0")) >= 2, "object_bytes": tail_len,
    }


def new_record(name: str, password: str, *, level: int = 2, klass: int = 4, sex: int = 1,
               load_room: int = 0, title: str = "the Tester", now: int | None = None) -> CharFileU:
    """Fresh, conservative player record. Defaults are test-friendly, not balance-accurate."""
    validate_name(name)
    if klass not in CLASSES or sex not in SEXES or not 1 <= level <= 30:
        raise PlayerFileError("class must be 1-4, sex 0-2, level 1-30 (immortal levels are refused)")
    now = int(time.time()) if now is None else now
    r = CharFileU()
    r.version, r.sex, r.klass, r.level = CHARVERSIONNUMBER, sex, klass, level
    r.birth = r.last_logon = now
    r.weight, r.height = 150, 170
    r.title = title.encode("latin-1")[:79]
    r.load_room = load_room
    for k in ("str", "sta", "intel", "wis", "dex", "con"):
        setattr(r.abilities, k, 13)
    p = r.points
    p.hit = p.max_hit = 20 * level
    p.mana = p.max_mana = p.move = p.max_move = 100
    p.armor = 100
    r.practices = 0
    r.name = name.encode("ascii")
    r.pwd = legacy_hash(password, name)
    r.conditions[0], r.conditions[1], r.conditions[2] = 0, 24, 24  # DRUNK, FULL, THIRST
    r.wimpy = 0
    return r
