"""Exercise clipboard ownership and expiry with no desktop or real clipboard."""

import ctypes
import unittest
from unittest.mock import Mock, patch

from ui_gui.clipboard import PasswordClipboard, WindowsClipboard


class ClipboardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.window = Mock()
        self.window.winfo_id.return_value = 71
        self.window.after.return_value = "timer"
        # Never construct a real native driver, including during negative tests.
        self.native = WindowsClipboard.__new__(WindowsClipboard)
        self.native.window = self.window
        self.native.user = Mock()
        self.native.user.GetClipboardOwner.return_value = 71
        self.native.user.GetClipboardSequenceNumber.return_value = 13
        with patch("ui_gui.clipboard.WindowsClipboard"):
            self.clipboard = PasswordClipboard(self.window)
        self.backend = self.clipboard._backend = Mock()
        self.backend.write.return_value = 13

    def test_windows_write_transfers_only_a_successful_allocation(self) -> None:
        # All Win32 calls are fakes. Only a local ctypes buffer is exercised.
        api = self.native.user
        kernel = self.native.kernel = Mock()
        buffer = ctypes.create_unicode_buffer(80)
        kernel.GlobalAlloc.return_value = 1234
        kernel.GlobalLock.return_value = ctypes.addressof(buffer)
        self.assertEqual(self.native.write("synthetic-שלום"), 13)
        self.assertEqual(buffer.value, "synthetic-שלום")
        kernel.GlobalUnlock.assert_called_once_with(1234)
        api.SetClipboardData.assert_called_once_with(13, 1234)
        kernel.GlobalFree.assert_not_called()
        api.SetClipboardData.return_value = None
        with self.assertRaises(OSError):
            self.native.write("synthetic-failure")
        kernel.GlobalFree.assert_called_once_with(1234)
        self.assertEqual(api.CloseClipboard.call_count, 2)

    def test_changed_revision_or_owner_preserves_foreign_copy(self) -> None:
        api = self.native.user
        for owner, revision in ((71, 14), (75, 13), (75, 14)):
            api.GetClipboardOwner.return_value = owner
            api.GetClipboardSequenceNumber.return_value = revision
            self.native.clear_if_current(13)
        api.EmptyClipboard.assert_not_called()
        self.assertEqual(api.CloseClipboard.call_count, 3)

    def test_original_revision_clears_inside_exclusive_open(self) -> None:
        api = self.native.user
        self.native.clear_if_current(13)
        self.assertEqual([action[0] for action in api.mock_calls], [
            "OpenClipboard", "GetClipboardOwner", "GetClipboardSequenceNumber",
            "EmptyClipboard", "CloseClipboard",
        ])

    def test_expiry_holds_only_a_revision_and_retries_busy_clipboard(self) -> None:
        self.clipboard.copy("synthetic-test-only", 3)
        self.window.after.assert_called_once_with(3000, self.clipboard.clear)
        self.assertNotIn("synthetic-test-only", vars(self.clipboard).values())
        self.backend.clear_if_current.side_effect = [OSError("busy"), None]
        self.clipboard.clear()
        self.window.after.assert_called_with(100, self.clipboard.clear, 3)
        self.clipboard.clear(3)
        self.assertIsNone(self.clipboard._revision)
        self.assertIsNone(self.clipboard._timer)

    def test_disabled_timeout_still_clears_at_session_end(self) -> None:
        self.clipboard.copy("synthetic-test-only", 0)
        self.window.after.assert_not_called()
        self.clipboard.clear(retries=0)
        self.backend.clear_if_current.assert_called_once_with(13)

    def test_failed_second_copy_keeps_first_timer(self) -> None:
        self.clipboard.copy("synthetic-test-only", 10)
        self.backend.write.side_effect = OSError("busy")
        with self.assertRaises(OSError):
            self.clipboard.copy("another-fake", 10)
        self.window.after_cancel.assert_not_called()
        self.clipboard.clear()
        self.backend.clear_if_current.assert_called_once_with(13)
