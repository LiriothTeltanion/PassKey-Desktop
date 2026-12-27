"""The vault file must not reveal its own key, and every rewrite must be all or nothing."""
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet, InvalidToken

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import backup, database, models, storage
from core.crypto import derive_key_from_password, encrypt_password
from core.security import SecuritySession

MASTER = "Amber-Lantern-47-River"
OTHER = "Copper-Harbor-83-Meadow"


class VaultCase(unittest.TestCase):
    """Open a throwaway vault and leave the global database and session as they were."""

    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        previous_db, previous_session = database._db_instance, storage._session
        self.addCleanup(self._restore, previous_db, previous_session)
        self.open("vault.db")

    def _restore(self, db: database.Database, session: SecuritySession) -> None:
        if database._db_instance is not None:
            database._db_instance.close()
        database._db_instance, storage._session = db, session

    def open(self, name: str) -> Path:
        """Close the current vault, if it belongs to this test, and open another one."""
        if getattr(self, "path", None):
            database._db_instance.close()
        self.path = self.folder / name
        database._db_instance = database.Database(self.path)
        database._db_instance.initialize()
        storage._session = SecuritySession()
        return self.path

    def create(self, master: str = MASTER) -> None:
        self.assertEqual(storage.initialize_vault(master)[0], True)
        self.assertEqual(storage.unlock_vault(master)[0], True)

    def add(self, service: str, password: str) -> int:
        success, message, cred_id = storage.add_credential(service, "mara@example.test", password)
        self.assertTrue(success, message)
        return cred_id

    def password(self, cred_id: int) -> str:
        success, message, credential = storage.get_credential(cred_id, decrypt=True)
        self.assertTrue(success, message)
        return credential["password"]

    def make_legacy(self) -> bytes:
        """Write the settings and rows exactly as version 1.1.0 stored them."""
        salt = b"\x07" * 32
        key = derive_key_from_password(MASTER, salt, 600_000)
        models.Settings.set("master_password_verifier", key)
        models.Settings.set("master_password_salt", salt)
        models.Settings.set("master_password_iterations", 600_000)
        models.Credentials.create("Harbor Mail", "mara@example.test",
                                  encrypt_password("old-secret-1", key), notes="kept")
        return key

    def raw_bytes(self) -> bytes:
        """Everything on disk, including the write-ahead log."""
        return b"".join(p.read_bytes() for p in self.folder.glob(self.path.name + "*"))


class KeyNeverStoredTests(VaultCase):
    def test_stored_settings_cannot_decrypt_a_credential(self) -> None:
        self.create()
        self.add("Harbor Mail", "s3cret-value")
        with sqlite3.connect(self.path) as conn:
            values = [row[0] for row in conn.execute("SELECT value FROM settings")]
            token = conn.execute("SELECT password_encrypted FROM credentials").fetchone()[0]
        conn.close()
        for value in values:
            raw = value.encode() if isinstance(value, str) else value
            with self.subTest(length=len(raw)), self.assertRaises((ValueError, InvalidToken)):
                Fernet(raw).decrypt(token)
        self.assertFalse(storage.get_session().get_encryption_key() in self.raw_bytes())

    def test_legacy_vault_opens_and_its_stored_key_is_replaced(self) -> None:
        old_key = self.make_legacy()
        self.assertTrue(old_key in self.raw_bytes())
        success, message = storage.unlock_vault(MASTER)
        self.assertTrue(success, message)
        self.assertEqual(message, storage.UPGRADED_MESSAGE)
        self.assertEqual(self.password(1), "old-secret-1")
        self.assertFalse(old_key in self.raw_bytes(), "the old key is still on disk")
        self.assertNotEqual(storage.get_session().get_encryption_key(), old_key)
        self.assertEqual(models.Credentials.get_by_id(1)["notes"], "kept")

        self.open(self.path.name)
        self.assertEqual(storage.unlock_vault(MASTER), (True, "Vault unlocked successfully."))
        self.assertEqual(self.password(1), "old-secret-1")

    def test_wrong_password_leaves_a_legacy_vault_untouched(self) -> None:
        old_key = self.make_legacy()
        self.assertFalse(storage.unlock_vault("Wrong-Password-12")[0])
        self.assertEqual(models.Settings.get("master_password_verifier"), old_key)

    def test_legacy_vault_still_opens_when_the_upgrade_cannot_be_written(self) -> None:
        old_key = self.make_legacy()
        with patch.object(storage, "_store_new_key", side_effect=sqlite3.OperationalError("read-only")):
            self.assertTrue(storage.unlock_vault(MASTER)[0])
        self.assertEqual(self.password(1), "old-secret-1")
        self.assertEqual(models.Settings.get("master_password_verifier"), old_key)


class RotationTests(VaultCase):
    def test_rotation_changes_the_password_and_keeps_the_entries(self) -> None:
        self.create()
        first, second = self.add("Harbor Mail", "one-1"), self.add("Pixel Forge", "two-2")
        self.assertTrue(storage.rotate_master_password_flow(MASTER, OTHER)[0])
        self.assertEqual((self.password(first), self.password(second)), ("one-1", "two-2"))
        storage.lock_vault()
        self.assertFalse(storage.unlock_vault(MASTER)[0])
        self.assertTrue(storage.unlock_vault(OTHER)[0])

    def test_failed_rotation_rolls_every_row_back(self) -> None:
        for failing in (1, 2):
            with self.subTest(failing_row=failing):
                self.open(f"rotation-{failing}.db")
                self.create()
                self.add("Harbor Mail", "one-1")
                self.add("Pixel Forge", "two-2")
                database.get_database().execute(
                    f"CREATE TRIGGER stop BEFORE UPDATE ON credentials WHEN NEW.id = {failing} "
                    "BEGIN SELECT RAISE(ABORT, 'disk error'); END")
                self.assertFalse(storage.rotate_master_password_flow(MASTER, OTHER)[0])
                storage.lock_vault()
                self.assertTrue(storage.unlock_vault(MASTER)[0])
                self.assertEqual((self.password(1), self.password(2)), ("one-1", "two-2"))


class BackupTests(VaultCase):
    def export(self, password: str = MASTER) -> Path:
        path = self.folder / "copy.pkbak"
        success, message = backup.export_vault(path, password)
        self.assertTrue(success, message)
        return path

    def test_backup_restores_into_another_vault(self) -> None:
        self.create()
        self.add("Harbor Mail", "one-1")
        path = self.export()
        self.assertFalse(b"Harbor Mail" in path.read_bytes())
        self.open("second.db")
        self.create()
        success, message, summary = backup.import_vault(path, MASTER, "merge")
        self.assertTrue(success, message)
        self.assertEqual(summary["credentials_added"], 1)
        self.assertEqual(self.password(1), "one-1")

    def test_merge_skips_existing_entries_and_overwrite_replaces_them(self) -> None:
        self.create()
        self.add("Harbor Mail", "one-1")
        path = self.export()
        self.add("Pixel Forge", "two-2")
        summary = backup.import_vault(path, MASTER, "merge")[2]
        self.assertEqual((summary["credentials_added"], summary["credentials_skipped"]), (0, 1))
        self.assertEqual(backup.import_vault(path, MASTER, "overwrite")[2]["credentials_after"], 1)
        rows = storage.list_credentials()
        self.assertEqual([row["service_name"] for row in rows], ["Harbor Mail"])
        self.assertEqual(self.password(rows[0]["id"]), "one-1")

    def test_failed_overwrite_keeps_the_current_vault(self) -> None:
        self.create()
        self.add("Harbor Mail", "one-1")
        path = self.export()
        self.add("Pixel Forge", "two-2")
        with patch.object(backup.Credentials, "create", side_effect=sqlite3.OperationalError("full")):
            self.assertFalse(backup.import_vault(path, MASTER, "overwrite")[0])
        self.assertEqual(len(storage.list_credentials()), 2)

    def test_export_rejects_a_mistyped_master_password(self) -> None:
        self.create()
        self.add("Harbor Mail", "one-1")
        path = self.folder / "copy.pkbak"
        self.assertFalse(backup.export_vault(path, "Mistyped-Password-1")[0])
        self.assertFalse(path.exists())

    def test_restore_needs_an_unlocked_vault(self) -> None:
        self.create()
        self.add("Harbor Mail", "one-1")
        path = self.export()
        storage.lock_vault()
        self.assertFalse(backup.import_vault(path, MASTER, "merge")[0])


if __name__ == "__main__":
    unittest.main()
