import pytest

from medievia_admin import pfile
from conftest import REAL_SAVE


def test_layout_matches_legacy_offsets():
    assert pfile.RECORD_SIZE == 2048
    assert pfile.CharFileU.title.offset == 18
    assert pfile.CharFileU.description.offset == 100
    assert pfile.CharFileU.name.offset == 1593
    assert pfile.CharFileU.pwd.offset == 1613


def test_parse_real_save_and_roundtrip_bytes():
    data = REAL_SAVE.read_bytes()
    rec, tail = pfile.parse(data)
    s = pfile.summary(rec, len(tail))
    assert s["name"] == "Vryce" and s["level"] == 35 and s["class"] == "thief"
    assert s["title"] == "is the Big Bird of Medievia" and s["password_set"]
    assert "pwd" not in s and "VrpBAlneKB" not in repr(s)
    assert pfile.serialize(rec, tail) == data


def test_legacy_hash_is_10_char_des_crypt_salted_with_name():
    h = pfile.legacy_hash("secret12", "Tester")
    assert len(h) == 10 and h[:2] == b"Te"
    assert h == pfile._crypt("secret12", "Te")[:10].encode()


def test_new_record_password_and_fields():
    r = pfile.new_record("Tester", "hunter22", level=5, klass=2, sex=2, now=1000)
    assert pfile.check_password(r, "hunter22")
    assert not pfile.check_password(r, "hunter23")
    s = pfile.summary(r)
    assert (s["name"], s["level"], s["class"], s["sex"], s["birth"]) == ("Tester", 5, "cleric", "female", 1000)
    rec2, tail = pfile.parse(pfile.serialize(r))
    assert tail == b"" and pfile.check_password(rec2, "hunter22")


@pytest.mark.parametrize("bad", ["", "a", "tester", "TEster", "Te5ter", "Abcdefghijklmn", "All", "../x", "Te ster"])
def test_bad_names(bad):
    with pytest.raises(pfile.PlayerFileError):
        pfile.validate_name(bad)


@pytest.mark.parametrize("bad", ["short", "x" * 11, "has space", "tab\there1", "ünicode1"])
def test_bad_passwords(bad):
    with pytest.raises(pfile.PlayerFileError):
        pfile.validate_password(bad)


def test_refuses_immortal_levels_and_bad_class():
    with pytest.raises(pfile.PlayerFileError):
        pfile.new_record("Tester", "secret12", level=31)
    with pytest.raises(pfile.PlayerFileError):
        pfile.new_record("Tester", "secret12", klass=9)


def test_short_file_rejected():
    with pytest.raises(pfile.PlayerFileError):
        pfile.parse(b"\0" * 100)
