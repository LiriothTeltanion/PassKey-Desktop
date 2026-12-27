"""Short-lived clipboard ownership for the Windows vault.

No clipboard content is read. On Windows the sequence number and owner are
checked while the clipboard is exclusively open, so a later copy wins even
when it contains the same text. Only those identifiers survive the write.
"""

import ctypes
from ctypes import wintypes
from contextlib import contextmanager
import sys
import time
import tkinter as tk
from typing import Iterator


class WindowsClipboard:
    """Write Unicode text and remove it only while this exact copy is current."""

    def __init__(self, window: tk.Tk) -> None:
        self.window = window
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.GlobalAlloc.argtypes = (wintypes.UINT, ctypes.c_size_t)
        self.kernel.GlobalAlloc.restype = wintypes.HGLOBAL
        self.kernel.GlobalLock.argtypes = (wintypes.HGLOBAL,)
        self.kernel.GlobalLock.restype = wintypes.LPVOID
        self.kernel.GlobalUnlock.argtypes = (wintypes.HGLOBAL,)
        self.kernel.GlobalFree.argtypes = (wintypes.HGLOBAL,)
        self.kernel.GlobalFree.restype = wintypes.HGLOBAL
        self.user.OpenClipboard.argtypes = (wintypes.HWND,)
        self.user.SetClipboardData.argtypes = (wintypes.UINT, wintypes.HANDLE)
        self.user.SetClipboardData.restype = wintypes.HANDLE
        self.user.GetClipboardOwner.restype = wintypes.HWND
        self.user.GetClipboardSequenceNumber.restype = wintypes.DWORD

    @contextmanager
    def _open(self) -> Iterator[None]:
        if not self.user.OpenClipboard(self.window.winfo_id()):
            raise OSError("Clipboard busy")
        try:
            yield
        finally:
            self.user.CloseClipboard()

    def write(self, text: str) -> int:
        """Transfer a movable UTF-16 buffer to Windows and return its revision."""
        if not text or "\0" in text:
            raise ValueError("Invalid clipboard text")
        data = ctypes.create_unicode_buffer(text)
        size = ctypes.sizeof(data)
        handle = self.kernel.GlobalAlloc(0x0002, size)  # GMEM_MOVEABLE
        if not handle:
            raise OSError("Clipboard allocation failed")
        try:
            destination = self.kernel.GlobalLock(handle)
            if not destination:
                raise OSError("Clipboard buffer unavailable")
            try:
                ctypes.memmove(destination, data, size)
            finally:
                self.kernel.GlobalUnlock(handle)
            with self._open():
                if not self.user.EmptyClipboard():
                    raise OSError("Cannot replace clipboard")
                if not self.user.SetClipboardData(13, handle):  # CF_UNICODETEXT
                    raise OSError("Cannot publish clipboard text")
                handle = None  # Windows owns the allocation after SetClipboardData.
                return self.user.GetClipboardSequenceNumber()
        finally:
            if handle:
                self.kernel.GlobalFree(handle)

    def clear_if_current(self, revision: int) -> None:
        """Perform the check and clear under one exclusive clipboard lock."""
        with self._open():
            if (self.user.GetClipboardOwner() == self.window.winfo_id()
                    and self.user.GetClipboardSequenceNumber() == revision):
                if not self.user.EmptyClipboard():
                    raise OSError("Cannot clear clipboard")


class PasswordClipboard:
    """Keep the expiry timer on the root, independent of any detail window."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self._timer: str | None = None
        self._revision: int | None = None
        self.seconds = 0
        self._expires = 0.0
        self._backend = WindowsClipboard(root) if sys.platform == "win32" else None

    def copy(self, password: str, seconds: int) -> None:
        """Replace the previous timer only once the next copy succeeds."""
        if self._backend is None:
            # Outside Windows, Tk can relinquish its own CLIPBOARD selection
            # without inspecting the contents of another application's copy.
            self.root.clipboard_clear()
            self.root.clipboard_append(password)
            revision = 0
        else:
            revision = self._backend.write(password)
        self._cancel_timer()
        self._revision = revision
        self.seconds, self._expires = seconds, time.monotonic() + seconds
        if seconds > 0:
            self._timer = self.root.after(seconds * 1000, self.clear)

    def remaining(self) -> float:
        """Seconds until the current copy expires, or 0 if there is none."""
        if self._revision is None or self.seconds <= 0:
            return 0.0
        return max(0.0, self._expires - time.monotonic())

    def _cancel_timer(self) -> None:
        if self._timer is not None:
            self.root.after_cancel(self._timer)
            self._timer = None

    def clear(self, retries: int = 4) -> None:
        """Expire a copy on timeout, lock or exit. Retry transient contention."""
        self._cancel_timer()
        if self._revision is None:
            return
        try:
            if self._backend is None:
                if self.root.selection_own_get(selection="CLIPBOARD") is self.root:
                    self.root.clipboard_clear()
            else:
                self._backend.clear_if_current(self._revision)
        except (OSError, tk.TclError):
            if retries:
                self._timer = self.root.after(100, self.clear, retries - 1)
            return
        self._revision = None
