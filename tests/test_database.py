"""
Unit tests for database operations.
"""

import unittest
from unittest.mock import patch
import tempfile
import os
from pathlib import Path

from core.database import Database
from core.models import Credentials


class TestDatabase(unittest.TestCase):
    
    def setUp(self):
        """Create a temporary database for testing."""
        self.temp_db = tempfile.NamedTemporaryFile(delete=False, suffix='.db')
        self.temp_db.close()
        self.db_path = Path(self.temp_db.name)
        self.db = Database(self.db_path)
        self.db.initialize()
    
    def tearDown(self):
        """Clean up temporary database."""
        self.db.close()
        if self.db_path.exists():
            os.unlink(self.db_path)
    
    def test_schema_initialization(self):
        """Test database schema is created."""
        # Check tables exist
        tables = self.db.fetchall("SELECT name FROM sqlite_master WHERE type='table'")
        table_names = {row['name'] for row in tables}
        
        self.assertIn('schema_meta', table_names)
        self.assertIn('settings', table_names)
        self.assertIn('credentials', table_names)
    
    def test_schema_version(self):
        """Test schema version is set."""
        version = self.db.get_schema_version()
        self.assertGreater(version, 0)
    
    def test_settings_insert_and_retrieve(self):
        """Test settings CRUD."""
        # Insert
        self.db.execute("INSERT INTO settings (key, value) VALUES (?, ?)", ('test_key', b'test_value'))
        
        # Retrieve
        row = self.db.fetchone("SELECT value FROM settings WHERE key = ?", ('test_key',))
        self.assertIsNotNone(row)
        self.assertEqual(row['value'], b'test_value')
    
    def test_credentials_insert(self):
        """Test credential insertion."""
        from core.utils import get_iso_timestamp
        
        now = get_iso_timestamp()
        
        self.db.execute("""
            INSERT INTO credentials (service_name, username, password_encrypted, category, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, ('TestService', 'testuser', b'encrypted_password', 'Email', now, now))
        
        # Retrieve
        row = self.db.fetchone("SELECT * FROM credentials WHERE service_name = ?", ('TestService',))
        self.assertIsNotNone(row)
        self.assertEqual(row['username'], 'testuser')
        self.assertEqual(row['category'], 'Email')


    def test_filter_matches_complete_literal_tags_in_legacy_rows(self) -> None:
        with patch("core.models.get_database", return_value=self.db):
            for name, tags in (("First", "  Team , work, 100%,a_b"),
                               ("Second", "teamwork, coworker, 1000, axb"),
                               ("Third", "remote,TEAM"), ("Empty", "")):
                self.db.execute(
                    "INSERT INTO credentials (service_name, username, password_encrypted, "
                    "category, tags, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (name, "test", b"fixture", "Work", tags, "2026-01-01", "2026-01-01"),
                )
            self.assertIn("Team", Credentials.get_all_tags())
            for tag, expected in (("Team", {"First", "Third"}), (" work ", {"First"}),
                                  ("100%", {"First"}), ("a_b", {"First"}), ("%", set())):
                with self.subTest(tag=tag):
                    found = Credentials.get_all(tag=tag)
                    self.assertEqual({row["service_name"] for row in found}, expected)


if __name__ == "__main__":
    unittest.main()
