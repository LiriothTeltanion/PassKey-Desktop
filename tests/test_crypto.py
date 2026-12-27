"""
Unit tests for cryptographic functions.
"""

import unittest
from core.crypto import (
    generate_salt,
    derive_key_from_password,
    encrypt_password,
    decrypt_password,
    constant_time_compare,
    verify_key,
)
from core.utils import SALT_LENGTH


class TestCrypto(unittest.TestCase):
    
    def test_generate_salt(self):
        """Test salt generation."""
        salt = generate_salt()
        self.assertEqual(len(salt), SALT_LENGTH)
        
        # Two salts should be different
        salt2 = generate_salt()
        self.assertNotEqual(salt, salt2)
    
    def test_derive_key(self):
        """Test key derivation from password."""
        password = "test_password_123"
        salt = generate_salt()
        
        key = derive_key_from_password(password, salt)
        self.assertIsInstance(key, bytes)
        self.assertTrue(verify_key(key))
        
        # Same password + salt → same key
        key2 = derive_key_from_password(password, salt)
        self.assertEqual(key, key2)
        
        # Different password → different key
        key3 = derive_key_from_password("different_password", salt)
        self.assertNotEqual(key, key3)
    
    def test_encrypt_decrypt_roundtrip(self):
        """Test encryption and decryption round-trip."""
        password = "master_password"
        salt = generate_salt()
        key = derive_key_from_password(password, salt)
        
        plaintext = "my_secret_password_123"
        
        ciphertext = encrypt_password(plaintext, key)
        self.assertIsInstance(ciphertext, bytes)
        self.assertNotIn(plaintext.encode(), ciphertext)  # Not plaintext
        
        decrypted = decrypt_password(ciphertext, key)
        self.assertEqual(decrypted, plaintext)
    
    def test_decrypt_with_wrong_key_fails(self):
        """Test decryption fails with wrong key."""
        password1 = "password1"
        password2 = "password2"
        salt = generate_salt()
        
        key1 = derive_key_from_password(password1, salt)
        key2 = derive_key_from_password(password2, salt)
        
        plaintext = "secret"
        ciphertext = encrypt_password(plaintext, key1)
        
        from cryptography.fernet import InvalidToken
        with self.assertRaises(InvalidToken):
            decrypt_password(ciphertext, key2)
    
    def test_constant_time_compare(self):
        """Test constant-time comparison."""
        a = b"test_string"
        b = b"test_string"
        c = b"different"
        
        self.assertTrue(constant_time_compare(a, b))
        self.assertFalse(constant_time_compare(a, c))
        self.assertFalse(constant_time_compare(a, b"test"))  # Different length


if __name__ == "__main__":
    unittest.main()
