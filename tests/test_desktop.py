"""Presentation-only regression tests using synthetic metadata and empty fields."""

import tkinter as tk
import unittest
from unittest.mock import patch

from ui_gui.gui_app import PassKeyApp
from ui_gui.styles import StyleManager
from ui_gui.widgets import AuthDialog


class DesktopTests(unittest.TestCase):
    """Exercise actual Tk controls without booting the app or opening a vault."""

    def setUp(self) -> None:
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk display unavailable: {exc}")
        self.addCleanup(self.root.destroy)
        self.root.attributes("-alpha", 0)
        self.root.geometry("800x540+18000+18000")
        self.styles = StyleManager(self.root)
        self.styles.apply_theme("dark")
        self.root.update()

    def workspace(self) -> PassKeyApp:
        """Construct only the widgets. No config, storage, session or timers."""
        app = PassKeyApp.__new__(PassKeyApp)
        app.root = self.root
        app.style_mgr = self.styles
        app.config = {}
        app.search_debounce_timer = None
        app.current_sort_column = None
        app.current_sort_reverse = False
        app._build_ui()
        self.root.update()
        return app

    def test_create_and_unlock_show_all_actions(self) -> None:
        for theme in ("dark", "light", "high-contrast"):
            self.styles.apply_theme(theme)
            for mode in ("init", "unlock"):
                with self.subTest(theme=theme, mode=mode):
                    dialog = AuthDialog(self.root, self.styles, mode=mode)
                    dialog.attributes("-alpha", 0)
                    self.root.update()
                    self.assertEqual(dialog.password_entry.cget("show"), "*")
                    self.assertFalse(dialog.show_password_var.get())
                    self.assertEqual(dialog.confirm_entry is not None, mode == "init")
                    controls = [dialog.submit_button, dialog.cancel_button]
                    if mode == "init":
                        controls.append(dialog.strength_meter)
                        self.assertEqual(dialog.confirm_entry.cget("show"), "*")
                    for widget in controls:
                        self.assertTrue(widget.winfo_ismapped())
                        self.assertLessEqual(
                            widget.winfo_rooty() + widget.winfo_reqheight(),
                            dialog.winfo_rooty() + dialog.winfo_height(),
                        )
                    dialog._on_cancel()
                    self.assertEqual(dialog.result, "cancel")

    def test_favorites_preserve_search_and_reset_clears_every_filter(self) -> None:
        app = self.workspace()
        with patch.object(app, "_refresh_table") as refresh:
            app.category_var.set("Studio")
            app.tag_var.set("demo")
            app.search_var.set("  sample  ")
            app.favorite_button.invoke()
            self.assertEqual(app._filter_options(), {
                "category": "Studio", "tag": "demo",
                "favorite_only": True, "search_query": "sample",
            })
            app._toggle_favorites()
            self.assertFalse(app._filter_options()["favorite_only"])
            app._show_favorites()
            self.assertTrue(app._filter_options()["favorite_only"])
            app._show_all()
            self.assertEqual(app._filter_options(), {
                "category": None, "tag": None,
                "favorite_only": False, "search_query": None,
            })
            self.assertIsNone(app.search_debounce_timer)
            self.assertEqual(refresh.call_count, 4)

    def test_selection_and_read_only_actions(self) -> None:
        app = self.workspace()
        app._render_rows([
            dict(id=i, service_name="Example", username="demo@example.test",
                 category="Studio", updated_at="2026-12-01", favorite=i == 1)
            for i in (1, 2)
        ])
        first, second = app.table.get_children()
        details, edit, delete = app.selection_buttons
        self.assertTrue(all(b.instate(["disabled"]) for b in app.selection_buttons))
        app.table.selection_set(first)
        self.root.update()
        self.assertEqual(app._get_selected_credential_ids(), [1])
        self.assertFalse(edit.instate(["disabled"]))
        app.table.selection_add(second)
        self.root.update()
        self.assertTrue(details.instate(["disabled"]))
        self.assertTrue(edit.instate(["disabled"]))
        self.assertFalse(delete.instate(["disabled"]))
        app.config["read_only_mode"] = True
        app._sync_actions()
        self.assertTrue(delete.instate(["disabled"]))
        self.assertTrue(app.add_button.instate(["disabled"]))

    def test_empty_filtered_and_sort_states(self) -> None:
        app = self.workspace()
        app._render_rows([])
        self.assertEqual(app.empty_title.cget("text"), "Your vault is empty")
        app.favorites_only = True
        app.current_sort_column = "service"
        app._render_rows([])
        self.assertIn("↑", app.table.heading("service", "text"))
        self.assertEqual(app.empty_title.cget("text"), "No matching items")
        self.assertEqual(app.view_title.cget("text"), "Favorites")
        app.current_sort_reverse = True
        app._render_rows([])
        self.assertIn("↓", app.table.heading("service", "text"))

    def test_delete_shortcut_stays_in_table(self) -> None:
        app = self.workspace()
        app._bind_events()
        self.assertTrue(app.table.bind("<Delete>"))
        self.assertFalse(self.root.bind("<Delete>"))
        self.assertTrue(app.search_entry.bind("<Escape>"))
