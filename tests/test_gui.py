"""Regression coverage for the native vault UI using synthetic metadata only."""

import tkinter as tk
import unittest
from unittest.mock import Mock, patch

from ui_gui import gui_app as gui, widgets
from ui_gui.styles import THEMES
from ui_gui.widgets import AuthDialog


class WorkspaceTests(unittest.TestCase):
    """Exercise Tk controls without a vault, user settings, clipboard or network."""

    def setUp(self) -> None:
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        self.root.withdraw()
        self.root.attributes("-alpha", 0)
        self.addCleanup(self.root.destroy)
        self.enterContext(patch.object(gui.tk, "Tk", return_value=self.root))
        self.enterContext(patch.object(gui, "get_config", return_value={}))
        self.enterContext(patch.object(gui, "is_vault_initialized", return_value=True))
        self.unlocked = self.enterContext(patch.object(gui, "is_vault_unlocked", return_value=True))
        self.enterContext(patch.object(gui.PassKeyApp, "_start_idle_checker"))
        self.enterContext(patch.object(gui.Credentials, "get_all_categories", return_value=["Work"]))
        self.enterContext(patch.object(gui.Credentials, "get_all_tags", return_value=["team"]))
        self.rows = [
            dict(id=1, service_name="Fern", username="test@example.com",
                 category="Work", tags="team", favorite=1, updated_at="2026-01-01"),
            dict(id=2, service_name="Atlas", username="fake@example.com",
                 category="Work", tags=None, favorite=0, updated_at="2026-01-02"),
        ]
        self.query = self.enterContext(patch.object(gui, "list_credentials",
                                                   return_value=self.rows.copy()))
        self.app = gui.PassKeyApp()
        self.addCleanup(self.app._cancel_search)

    def test_favorites_intersect_filters_and_reset_cancels_pending_search(self) -> None:
        app = self.app
        app.search_var.set("  Fern  ")
        app.category_var.set("Work")
        app.tag_var.set("team")
        self.query.return_value = self.rows[:1]
        app.favorite_button.invoke()
        self.query.assert_called_with(category="Work", tag="team", favorite_only=True,
                                      search_query="Fern")
        self.assertEqual(len(app.table.get_children()), 1)
        self.assertTrue(app.favorites_only)
        self.assertIsNone(app.search_debounce_timer)
        app.search_var.set("another query")
        app.reset_button.invoke()
        self.query.assert_called_with(category=None, tag=None, favorite_only=False,
                                      search_query=None)
        self.assertEqual(app.search_var.get(), "")
        self.assertFalse(app.favorites_only)
        self.assertIsNone(app.search_debounce_timer)

    def test_lock_forgets_rows_query_dropdowns_and_pending_callback(self) -> None:
        app = self.app
        app._show_favorites()
        app.search_var.set("Fern")
        app.category_var.set("Work")
        app.tag_var.set("team")
        self.unlocked.return_value = False
        self.query.reset_mock()
        app._refresh_table()
        self.query.assert_not_called()
        self.assertFalse(app.table.get_children())
        self.assertFalse(app.credentials_cache)
        self.assertFalse(app.category_combo["values"])
        self.assertFalse(app.tag_combo["values"])
        self.assertFalse(app.favorites_only)
        self.assertIsNone(app.search_debounce_timer)
        self.assertEqual(app.search_var.get(), "")
        self.assertEqual(app.lock_timer_label["text"], "")
        self.assertTrue(app.add_button.instate(["disabled"]))

    def test_manual_and_idle_lock_clear_before_the_prompt(self) -> None:
        app = self.app

        def check_cleared() -> None:
            self.assertFalse(app.credentials_cache)
            self.assertFalse(app.table.get_children())
            self.assertEqual(app.search_var.get(), "")

        def lock(timeout: int = 0) -> bool:
            self.unlocked.return_value = False
            return True

        with patch.object(app, "_check_auth", side_effect=check_cleared) as prompt, \
                patch.object(gui, "lock_vault", side_effect=lock), \
                patch.object(gui, "check_idle_timeout", side_effect=lock), \
                patch.object(gui.messagebox, "showinfo"), \
                patch.object(gui.messagebox, "showwarning"):
            app._on_lock()
            self.unlocked.return_value = True
            self.query.return_value = self.rows.copy()
            app._refresh_table()
            app.search_var.set("Fern")
            app._check_idle()
            self.assertEqual(prompt.call_count, 2)

    def test_sort_and_keyboard_access_preserve_read_only_mode(self) -> None:
        app = self.app
        app._sort_column("tags")
        app._focus_results()
        self.assertEqual(app._get_selected_credential_ids(), [2])
        app._sort_column("tags")
        app._focus_results()
        self.assertEqual(app._get_selected_credential_ids(), [1])
        app.config["read_only_mode"] = True
        app._sync_actions()
        self.assertTrue(app.selection_buttons[0].instate(["!disabled"]))
        self.assertTrue(all(btn.instate(["disabled"]) for btn in app.selection_buttons[1:]))
        self.assertTrue(app.add_button.instate(["disabled"]))
        self.assertTrue(app.table.bind("<Delete>"))
        self.assertFalse(app.root.bind("<Delete>"))
        with patch.object(gui, "DetailDialog") as details, patch.object(self.root, "wait_window"):
            app._on_view_details()
            for callback in ("on_edit", "on_delete", "on_favorite_toggle"):
                self.assertIsNone(details.call_args.kwargs[callback])

    def test_detail_actions_recheck_permissions_after_settings_change(self) -> None:
        app = self.app
        app._focus_results()
        with patch.object(gui, "DetailDialog") as details, patch.object(self.root, "wait_window"):
            app._on_view_details()
        callbacks = details.call_args.kwargs
        app.config["read_only_mode"] = True
        with patch.object(gui.messagebox, "showwarning"), \
                patch.object(gui.messagebox, "askyesno") as confirm, \
                patch.object(gui, "get_credential") as edit, \
                patch.object(gui, "delete_credential") as delete, \
                patch.object(gui, "toggle_favorite") as favorite:
            for key in ("on_edit", "on_delete", "on_favorite_toggle"):
                callbacks[key]()
            for action in (confirm, edit, delete, favorite):
                action.assert_not_called()

    def test_locked_session_refuses_editor_and_restore(self) -> None:
        with patch.object(widgets, "is_vault_unlocked", return_value=False), \
                patch.object(widgets.messagebox, "showerror") as warning, \
                patch.object(widgets, "update_credential") as update, \
                patch.object(widgets, "add_credential") as add, \
                patch.object(widgets, "import_vault") as restore:
            widgets.AddEditDialog._on_save(Mock())
            widgets.BackupRestoreDialog._on_import(Mock())
            self.assertEqual(warning.call_count, 2)
            for mutation in (update, add, restore):
                mutation.assert_not_called()

    def test_lock_closes_detail_and_edit_dialogs_before_reauthentication(self) -> None:
        class SyntheticDetail(tk.Toplevel):
            pass

        class SyntheticEditor(tk.Toplevel):
            pass

        with patch.object(gui, "DetailDialog", SyntheticDetail), \
                patch.object(gui, "AddEditDialog", SyntheticEditor):
            windows = [SyntheticDetail(self.root), SyntheticEditor(self.root)]
            for window in windows:
                window.withdraw()
            self.unlocked.return_value = False
            self.app._refresh_table()
            self.assertTrue(all(not w.winfo_exists() for w in windows))
            self.assertEqual(self.app.view_title.cget("text"), "My vault")
            self.assertTrue(self.app.add_button.instate(["disabled"]))

    def test_read_only_blocks_open_editor_and_restore(self) -> None:
        with patch.object(widgets, "is_vault_unlocked", return_value=True), \
                patch.object(widgets, "get_config", return_value={"read_only_mode": True}), \
                patch.object(widgets.messagebox, "showwarning") as warning, \
                patch.object(widgets, "update_credential") as update, \
                patch.object(widgets, "add_credential") as add, \
                patch.object(widgets, "import_vault") as restore:
            widgets.AddEditDialog._on_save(Mock())
            widgets.BackupRestoreDialog._on_import(Mock())
            self.assertEqual(warning.call_count, 2)
            for mutation in (update, add, restore):
                mutation.assert_not_called()

    def test_child_input_restarts_timer_only_when_unlocked(self) -> None:
        # A child window has its own top-level bind tag. The all tag is the
        # app-wide fallback for typing and clicking in any dialog.
        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        field = tk.Entry(dialog)
        self.assertNotIn(str(self.root), field.bindtags())
        self.assertIn("all", field.bindtags())
        self.assertTrue(field.bind_all("<KeyRelease>"))
        with patch.object(gui, "reset_idle_timer") as reset:
            self.app._record_activity(Mock(widget=field))
            reset.assert_called_once()
            self.unlocked.return_value = False
            self.app._record_activity(Mock(widget=field))
            reset.assert_called_once()

    def test_copy_routes_arm_the_same_root_timer_before_notification(self) -> None:
        app = self.app
        app._focus_results()
        app.clipboard._backend = Mock()
        app.clipboard._backend.write.side_effect = [123, 124]
        app.config["clipboard_auto_clear_seconds"] = 17
        timers = []

        def notification(*args, **kwargs) -> None:
            timers.append(app.clipboard._timer)
            self.assertIsNotNone(timers[-1])

        with patch.object(gui, "get_credential", return_value=(True, "", {"password": "fake"})), \
                patch.object(gui.messagebox, "showinfo", side_effect=notification):
            app._on_copy_password()
            detail = Mock(on_copy=app._copy_password, actual_password="fake-2")
            widgets.DetailDialog._copy_password(detail)
            detail.destroy()
        self.assertEqual(len(timers), 2)
        self.assertNotEqual(*timers)
        self.assertNotIn(timers[0], self.root.tk.call("after", "info"))
        self.assertIn(timers[1], self.root.tk.call("after", "info"))
        self.unlocked.return_value = False
        app._clear_workspace()
        app.clipboard._backend.clear_if_current.assert_called_once_with(124)
        self.assertIsNone(app.clipboard._timer)

    def test_confirmed_exit_cancels_timer_before_destroy(self) -> None:
        app = self.app
        app.clipboard._backend = Mock()
        app.clipboard._backend.write.return_value = 400
        app.clipboard.copy("test_fixture_only", 25)
        with patch.object(gui.messagebox, "askyesno", side_effect=[False, True]), \
                patch.object(self.root, "geometry", return_value="1x1"), \
                patch.object(self.root, "destroy") as destroy, patch.object(gui, "lock_vault"):
            app._on_exit()
            self.assertIsNotNone(app.clipboard._timer)
            destroy.assert_not_called()
            app._on_exit()
            app.clipboard._backend.clear_if_current.assert_called_once_with(400)
            self.assertIsNone(app.clipboard._timer)
            destroy.assert_called_once()

    def test_no_matches_and_live_theme_change(self) -> None:
        app = self.app
        self.query.return_value = []
        app.search_var.set("missing")
        app._refresh_table()
        self.assertEqual(app.empty_title["text"], "No matching items")
        app._show_all()
        self.assertEqual(app.empty_title["text"], "Your vault is empty")
        app._show_favorites()
        self.assertIn("No favorites yet", app.empty_hint["text"])
        for theme in THEMES:
            app.style_mgr.apply_theme(theme, "compact")
            app._refresh_table()
            self.assertEqual(str(app.table.tag_configure("even", "background")),
                             THEMES[theme]["treeview_even"])

    def test_authentication_fields_are_masked_and_cleared_on_cancel(self) -> None:
        # A withdrawn test root cannot own a modal grab on every Tk platform.
        with patch.object(AuthDialog, "grab_set"), patch.object(AuthDialog, "deiconify"):
            for mode in ("init", "unlock"):
                dialog = AuthDialog(self.root, self.app.style_mgr, mode)
                self.assertEqual(dialog.password_entry["show"], "*")
                dialog.password_var.set("test_fixture_only")
                if mode == "init":
                    self.assertEqual(dialog.confirm_entry["show"], "*")
                    dialog.confirm_var.set("test_fixture_only")
                    self.assertGreater(dialog.winfo_reqheight(), 300)
                dialog._on_cancel()
                self.assertEqual(dialog.result, "cancel")
                self.assertEqual(dialog.password_var.get(), "")
                if mode == "init":
                    self.assertEqual(dialog.confirm_var.get(), "")


class ThemeTests(unittest.TestCase):
    """Check the actual foreground/background tokens for every theme."""

    @staticmethod
    def luminance(color: str) -> float:
        """Return the WCAG relative luminance of an sRGB color."""
        rgb = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [x / 12.92 if x <= 0.04045 else ((x + .055) / 1.055) ** 2.4 for x in rgb]
        return sum(x * weight for x, weight in zip(linear, (.2126, .7152, .0722)))

    def test_vault_text_and_focus_contrast(self) -> None:
        for theme, colors in THEMES.items():
            for foreground, background, minimum in (
                ("fg", "bg", 4.5), ("fg", "bg_input", 4.5),
                ("fg", "treeview_even", 4.5), ("fg", "treeview_odd", 4.5),
                ("fg_secondary", "bg_secondary", 4.5), ("fg_secondary", "bg", 4.5),
                ("button_fg", "button_bg", 4.5), ("button_fg", "button_hover", 4.5),
                ("selection_fg", "treeview_selected", 4.5), ("fg", "accent_hover", 4.5),
                ("accent", "bg_input", 3), ("border", "bg", 3),
            ):
                with self.subTest(theme=theme, fg=foreground, bg=background):
                    a, b = sorted(self.luminance(colors[k]) for k in (foreground, background))
                    self.assertGreaterEqual((b + .05) / (a + .05), minimum)
