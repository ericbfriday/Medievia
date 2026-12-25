import os
import tarfile

import pytest

from medievia_admin import pfile
from medievia_admin.store import SaveStore, StoreError


@pytest.fixture
def store(save_tree, tmp_path):
    return SaveStore(save_tree, tmp_path / "state" / "backups", max_backups=3)


def test_create_list_get(store, save_tree):
    store.create("Tester", "secret12", level=3)
    assert (save_tree / "t" / "Tester").stat().st_size == pfile.RECORD_SIZE
    assert store.list_players() == ["Tester", "Vryce"]
    assert store.list_players("vr") == ["Vryce"]
    assert store.get("Tester")["level"] == 3
    assert store.verify_password("Tester", "secret12")


def test_duplicate_refused_case_insensitive(store, save_tree):
    with pytest.raises(StoreError):
        store.create("Vryce", "secret12")
    (save_tree / "t").mkdir()
    (save_tree / "t" / "Tester").write_bytes(pfile.serialize(pfile.new_record("Tester", "secret12")))
    with pytest.raises(StoreError):
        store.create("Tester", "other123")


def test_set_password_changes_only_pwd_bytes(store, save_tree):
    path = save_tree / "v" / "Vryce"
    before = path.read_bytes()
    store.set_password("Vryce", "newpass1")
    after = path.read_bytes()
    assert len(before) == len(after)
    diff = [i for i in range(len(before)) if before[i] != after[i]]
    assert diff and all(1613 <= i < 1623 for i in diff)
    assert store.verify_password("Vryce", "newpass1") and not store.verify_password("Vryce", "wrongpw1")
    assert not list(path.parent.glob(".*.tmp"))


def test_symlink_player_refused(store, save_tree, tmp_path):
    outside = tmp_path / "outside"
    outside.write_bytes(b"\0" * 2048)
    (save_tree / "e").mkdir()
    os.symlink(outside, save_tree / "e" / "Evil")
    with pytest.raises(StoreError):
        store.get("Evil")
    with pytest.raises(StoreError):
        store.set_password("Evil", "secret12")
    assert outside.read_bytes() == b"\0" * 2048


def test_missing_player(store):
    with pytest.raises(StoreError):
        store.get("Nobody")


def test_backup_prune_and_restore(store, save_tree):
    b = store.backup("first label!")
    assert b["files"] == 1 and b["backup"].endswith("-firstlabel.tar.gz")
    with tarfile.open(store.backup_dir / b["backup"]) as t:
        assert t.getnames() == ["v/Vryce"]
    assert oct((store.backup_dir / b["backup"]).stat().st_mode & 0o777) == "0o600"
    original = (save_tree / "v" / "Vryce").read_bytes()
    store.set_password("Vryce", "changed1")
    r = store.restore_player(b["backup"], "Vryce")
    assert (save_tree / "v" / "Vryce").read_bytes() == original
    assert r["safety_backup"]
    for _ in range(4):
        store.backup()
    assert len(store.list_backups()) == 3
    with pytest.raises(StoreError):
        store.restore_player("../etc/passwd", "Vryce")


def test_backup_dir_inside_save_refused(save_tree):
    with pytest.raises(StoreError):
        SaveStore(save_tree, save_tree / "bk")


@pytest.mark.parametrize("retention", [0, -1, 1001])
def test_invalid_backup_retention(save_tree, tmp_path, retention):
    with pytest.raises(StoreError, match="max_backups"):
        SaveStore(save_tree, tmp_path / "backups", max_backups=retention)


def test_empty_restore_name(store):
    with pytest.raises(pfile.PlayerFileError):
        store.restore_player("save-example.tar.gz", "")


def test_create_never_replaces_symlink(store, save_tree, tmp_path):
    outside = tmp_path / "existing"
    outside.write_bytes(b"keep")
    (save_tree / "t").mkdir()
    target = save_tree / "t" / "Tester"
    target.symlink_to(outside)
    with pytest.raises(FileExistsError):
        store.create("Tester", "secret12")
    assert target.is_symlink()
    assert outside.read_bytes() == b"keep"
