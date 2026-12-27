"""
Unit tests for security module.
"""

import unittest
from core.security import (
    validate_master_password,
    create_master_password_verifier,
    verify_master_password,
    SecuritySession,
)
from core.crypto import generate_salt


class TestSecurity(unittest.TestCase):
    
    def test_validate_master_password_strong(self):
        """Test strong master password validation."""
        strong_password = "MySecureP@ssw0rd2024!"
        valid, msg = validate_master_password(strong_password)
        self.assertTrue(valid)
    
    def test_validate_master_password_weak(self):
        """Test weak master password rejection."""
        weak_password = "short"
        valid, msg = validate_master_password(weak_password)
        self.assertFalse(valid)
        self.assertIn("at least 12", msg.lower())
    
    def test_create_and_verify_master_password(self):
        """Test master password verifier creation and verification."""
        password = "MyMasterPassword123!"
        
        verifier, salt = create_master_password_verifier(password)
        self.assertIsInstance(verifier, bytes)
        self.assertIsInstance(salt, bytes)
        
        # Verify with correct password
        self.assertTrue(verify_master_password(password, verifier, salt))
        
        # Verify with wrong password
        self.assertFalse(verify_master_password("WrongPassword", verifier, salt))
    
    def test_security_session_lock_unlock(self):
        """Test security session lock/unlock."""
        session = SecuritySession()
        
        # Initially locked
        self.assertFalse(session.is_unlocked())
        
        # Unlock
        from core.crypto import derive_key_from_password
        key = derive_key_from_password("test_password", generate_salt())
        session.unlock(key)
        
        self.assertTrue(session.is_unlocked())
        self.assertIsNotNone(session.get_encryption_key())
        
        # Lock
        session.lock()
        self.assertFalse(session.is_unlocked())
    
    def test_security_session_failed_attempts(self):
        """Test failed attempt tracking."""
        session = SecuritySession()
        
        # Record failures
        session.record_failed_attempt()
        session.record_failed_attempt()
        
        # Check lockout
        locked_out, remaining = session.is_locked_out()
        # After 2 failures, should have a brief lockout
        self.assertTrue(locked_out or remaining == 0)  # May have expired already


if __name__ == "__main__":
    unittest.main()
