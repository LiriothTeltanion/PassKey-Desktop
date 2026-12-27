"""
PassKey GUI Package

Tkinter-based graphical user interface for the password manager.

Modules:
- gui_app: Main application window and event loop
- widgets: Dialog widgets and UI components
- styles: Theme management and visual styling
- generator: Password/passphrase generator UI components

Architecture:
- ui_gui only calls into core layer (no direct crypto/DB)
- All state management through core.storage
- Event-driven UI updates
- Responsive layout using ttk and grid/pack
"""

__all__ = ['gui_app', 'widgets', 'styles', 'generator']
