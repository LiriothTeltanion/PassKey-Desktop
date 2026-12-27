"""The desktop interface against a real throwaway vault with made-up entries."""

import tkinter as tk
import unittest
from unittest.mock import Mock, patch

from core import storage
from core.generator import passphrase_strength
from core.utils import MIN_MASTER_PASSWORD_LENGTH
from tests.test_vault_safety import MASTER, VaultCase
from ui_gui import clipboard, gui_app as gui, messages
from ui_gui.details import MASK, NOTES_WARNING
from ui_gui.generator import GeneratorDialog, GeneratorPanel, StrengthMeter
from ui_gui.glass import backdrop_color, mix
from ui_gui.styles import THEMES, StyleManager
from ui_gui.widgets import AddEditDialog, AuthDialog, DetailDialog, SettingsDialog

SECRET = "Violet-Kettle-93-Bridge"


class InterfaceCase(VaultCase):
    """Run the app with its own Tk window, a temporary vault and no real clipboard."""

    settings = {"clipboard_auto_clear_seconds": 30}

    def setUp(self) -> None:
        super().setUp()
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        self.root.attributes("-alpha", 0)
        self.addCleanup(self.close)
        self.create()
        self.first = self.add("Harbor Mail", SECRET)
        self.second = self.add("Pixel Forge", "Another-Made-Up-71")
        storage.update_credential(self.first, notes="Second mailbox", tags="personal, daily")
        self.enterContext(patch.object(gui.tk, "Tk", return_value=self.root))
        self.enterContext(patch.object(gui, "get_config", return_value=dict(self.settings)))
        self.enterContext(patch.object(gui.PassKeyApp, "_start_idle_checker"))
        self.app = gui.PassKeyApp()
        self.app.clipboard._backend = self.backend = Mock(write=Mock(return_value=7))
        self.app._refresh_table()

    def close(self) -> None:
        for timer in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(timer)
        self.root.destroy()

    def select(self, cred_id: int) -> None:
        self.app._select(cred_id)
        self.root.update()

    def texts(self, widget: tk.Misc) -> str:
        """All label text below a widget, as a person would read it."""
        found = []
        for child in widget.winfo_children():
            if "text" in child.keys():
                found.append(str(child.cget("text")))
            found.append(self.texts(child))
        return "\n".join(filter(None, found))


class DetailPanelTests(InterfaceCase):
    def test_password_is_decrypted_only_on_request_and_hidden_again(self) -> None:
        with patch.object(gui, "get_credential", wraps=storage.get_credential) as read:
            self.select(self.first)
            read.assert_not_called()
            self.assertEqual(self.app.details.password_var.get(), MASK)
            self.app.details.reveal_button.invoke()
            read.assert_called_once_with(self.first, decrypt=True)
        self.assertEqual(self.app.details.password_var.get(), SECRET)
        self.select(self.second)
        self.assertEqual(self.app.details.password_var.get(), MASK)

    def test_lock_clears_the_panel_and_closes_every_dialog(self) -> None:
        self.select(self.first)
        self.app.details.reveal_button.invoke()
        dialog = GeneratorDialog(self.root, self.app.style_mgr, Mock())
        with patch.object(self.app, "_check_auth"):
            self.app._on_lock()
        details = self.app.details
        shown = [details.username_var.get(), details.password_var.get(),
                 details.notes_text.get("1.0", "end"), self.texts(details)]
        self.assertFalse(any(secret in "\n".join(shown)
                             for secret in (SECRET, "mara@", "Second mailbox", "Harbor")))
        self.assertFalse(dialog.winfo_exists())
        self.assertIsNone(self.app._shown_id)

    def test_plain_text_notes_are_labelled_where_they_are_read_and_written(self) -> None:
        self.select(self.first)
        self.assertIn("plain text, not encrypted", self.texts(self.app.details))
        dialog = AddEditDialog(self.root, self.app.style_mgr)
        self.assertEqual(dialog.notes_warning.cget("text"), NOTES_WARNING)
        self.assertIn("plain text", NOTES_WARNING)
        dialog.destroy()

    def test_narrow_window_hides_the_panel_and_wide_one_shows_it(self) -> None:
        for width, visible in ((800, False), (1200, True)):
            self.root.geometry(f"{self.app.style_mgr.px(width)}x{self.app.style_mgr.px(600)}")
            self.root.update()
            self.assertEqual(bool(self.app.details_card.winfo_manager()), visible)
            self.assertIn("service", self.app.table["displaycolumns"])

    def test_dialog_does_not_keep_the_password(self) -> None:
        dialog = DetailDialog(self.root, self.app.style_mgr, self.first, on_copy=Mock())
        self.assertFalse(any(value == SECRET for value in vars(dialog).values()))
        dialog._copy_password()
        dialog.on_copy.assert_called_once_with(SECRET, dialog)
        dialog.destroy()


class FeedbackTests(InterfaceCase):
    def test_batch_favorites_and_read_only_feedback(self) -> None:
        app = self.app
        app.table.selection_set(app.table.get_children())
        self.root.update()
        with patch.object(gui, "toggle_favorite", return_value=(True, "")) as action:
            app.favorite_action.invoke()
            self.assertCountEqual([call.args[0] for call in action.call_args_list],
                                  [self.first, self.second])
            action.reset_mock()
            app.config["read_only_mode"] = True
            app._refresh_table()
            self.root.update()
            self.assertIn("Read-only", app.status_label.cget("text"))
            self.assertTrue(app.favorite_action.instate(["disabled"]))
            app.favorite_action.invoke()
            action.assert_not_called()
        with patch.object(gui, "DiagnosticsDialog") as dialog, \
                patch.object(self.root, "wait_window") as wait:
            app.diagnostics_action.invoke()
            dialog.assert_called_once_with(self.root, app.style_mgr)
            wait.assert_called_once_with(dialog.return_value)

    def test_action_row_still_fits_next_to_the_detail_panel(self) -> None:
        self.select(self.first)
        scale = self.app.style_mgr.px
        for width in (780, 1000, 1180):
            self.root.geometry(f"{scale(width)}x{scale(610)}")
            self.root.update()
            button = self.app.diagnostics_action
            self.assertTrue(button.winfo_ismapped())
            self.assertEqual(button.winfo_reqwidth(), button.winfo_width())
            self.assertEqual(self.app.favorite_action.winfo_reqwidth(),
                             self.app.favorite_action.winfo_width())

    def test_copy_shows_a_countdown_that_ends_with_the_copy(self) -> None:
        self.select(self.first)
        with patch.object(clipboard.time, "monotonic", return_value=100.0) as now:
            self.app._on_copy_password()
            self.backend.write.assert_called_once_with(SECRET)
            self.assertIn("clears in 30 s", self.app.notice_label.cget("text"))
            now.return_value = 112.0
            self.assertEqual(self.app.clipboard.remaining(), 18)
            self.app._count_down("Password")
            self.assertIn("clears in 18 s", self.app.notice_label.cget("text"))
        self.app.clipboard.clear()
        self.assertEqual(self.app.clipboard.remaining(), 0)
        self.app._count_down("Password")
        self.assertEqual(self.app.notice_label.cget("text"), "Clipboard cleared.")

    def test_username_copy_expires_too(self) -> None:
        self.select(self.first)
        self.app.details.username_copy.invoke()
        self.backend.write.assert_called_once_with("mara@example.test")
        self.assertGreater(self.app.clipboard.remaining(), 0)

    def test_auto_lock_is_visible_and_turns_to_a_warning(self) -> None:
        self.app.config["idle_timeout_minutes"] = 10
        warning = self.app.style_mgr.get_colors()["warning"]
        with patch.object(gui, "check_idle_timeout", return_value=False):
            for idle, text in ((0, "Auto-lock in 10:00"), (560, "Auto-lock in 00:40")):
                with patch.object(gui, "get_session",
                                  return_value=Mock(get_idle_seconds=Mock(return_value=idle))):
                    self.app._check_idle()
                self.assertEqual(self.app.lock_timer_label.cget("text"), text)
        self.assertEqual(str(self.app.lock_timer_label.cget("foreground")), warning)

    def test_question_defaults_to_the_safe_answer(self) -> None:
        def answer(action: str) -> bool:
            def act() -> None:
                dialog = next(child for child in self.root.winfo_children()
                              if isinstance(child, messages.MessageDialog))
                getattr(dialog, action)()
            self.root.after(50, act)
            return messages.askyesno("Delete for good?", "Made-up entry", accept="Delete")
        self.assertFalse(answer("close"))
        self.assertTrue(answer("_accept"))

    def test_refresh_keeps_the_selection(self) -> None:
        self.select(self.second)
        self.app._refresh_table()
        self.assertEqual(self.app._get_selected_credential_ids(), [self.second])


class FormTests(InterfaceCase):
    def test_creation_counts_before_rating_and_forgets_the_previous_score(self) -> None:
        dialog = AuthDialog(self.root, self.app.style_mgr, "init")
        meter = dialog.strength_meter
        self.assertTrue(dialog.submit_button.instate(["disabled"]))
        for field in (dialog.password_entry, dialog.confirm_entry):
            self.assertFalse(field.tk.getboolean(field.cget("exportselection")))
        dialog.password_var.set(SECRET)
        self.assertIn("bits", meter.entropy_label.cget("text"))
        self.assertFalse(dialog.submit_button.instate(["disabled"]))
        short = "x" * (MIN_MASTER_PASSWORD_LENGTH - 1)
        dialog.password_var.set(short)
        dialog.confirm_var.set(short)
        self.assertEqual(meter.strength_label.cget("text"), "Add 1 more character")
        self.assertNotIn("bits", meter.entropy_label.cget("text"))
        self.assertFalse(meter.feedback_label.winfo_manager())
        with patch("ui_gui.widgets.initialize_vault") as initialize:
            dialog.submit_button.invoke()
            dialog._on_ok()
            initialize.assert_not_called()
        dialog.destroy()

    def test_short_unlock_attempt_still_reaches_the_existing_validator(self) -> None:
        dialog = AuthDialog(self.root, self.app.style_mgr, "unlock")
        dialog.password_var.set("short")
        self.assertIsNone(dialog.strength_meter)
        with patch("ui_gui.widgets.unlock_vault", return_value=(False, "Try again")) as unlock:
            dialog.submit_button.invoke()
            unlock.assert_called_once_with("short")
        self.assertEqual(dialog.password_var.get(), "")
        dialog.destroy()

    def test_missing_fields_are_explained_inside_the_form(self) -> None:
        dialog = AddEditDialog(self.root, self.app.style_mgr)
        dialog._on_save()
        self.assertIn("service name", dialog.error_label.cget("text"))
        dialog.service_var.set("Quill Learning")
        dialog._on_save()
        self.assertIn("password", dialog.error_label.cget("text"))
        dialog.generator.generate()
        made = dialog.generator.result_var.get()
        self.assertEqual(dialog.password_var.get(), made)
        dialog._on_save()
        self.assertEqual(dialog.result, "saved")
        self.assertEqual(self.password(dialog.saved_id), made)

    def test_wrong_master_password_is_explained_and_cleared(self) -> None:
        storage.lock_vault()
        dialog = AuthDialog(self.root, self.app.style_mgr, "unlock", reason="Locked after 10 min")
        self.assertIn("Locked after 10 min", self.texts(dialog))
        dialog.password_var.set("not the password")
        dialog._on_ok()
        self.assertEqual(dialog.status_label.cget("text"), "Incorrect master password.")
        self.assertEqual(dialog.password_var.get(), "")
        dialog.password_var.set(MASTER)
        dialog._on_ok()
        self.assertEqual(dialog.result, "success")

    def test_settings_reject_values_out_of_range(self) -> None:
        store = Mock(get=lambda key, default=None: default)
        with patch("ui_gui.widgets.get_config", return_value=store):
            dialog = SettingsDialog(self.root, self.app.style_mgr)
            for bad in ("0", "61", "ten", "-5", ""):
                dialog.idle_var.set(bad)
                dialog._on_apply_click()
                store.save.assert_not_called()
                self.assertIn("1 to 60", dialog._notice.cget("text"))
            dialog.idle_var.set("5")
            dialog._on_apply_click()
        store.set.assert_any_call("idle_timeout_minutes", 5)
        store.save.assert_called_once_with()


class GeneratorTests(InterfaceCase):
    def test_passphrase_is_rated_by_its_choices_not_its_length(self) -> None:
        panel = GeneratorPanel(self.root, self.app.style_mgr)
        panel.mode_var.set("passphrase")
        panel._switch()
        label, bits, _ = passphrase_strength(8)
        self.assertEqual(len(panel.result_var.get().split("-")), 8)
        self.assertIn(f"{bits} bits", panel.strength_meter.entropy_label.cget("text"))
        self.assertLess(passphrase_strength(4)[1], 36)
        self.assertEqual(panel.strength_meter.strength_label.cget("text"), label)

    def test_no_character_set_gives_advice_instead_of_a_password(self) -> None:
        panel = GeneratorPanel(self.root, self.app.style_mgr)
        for option in (panel.uppercase_var, panel.lowercase_var, panel.digits_var, panel.symbols_var):
            option.set(False)
        panel.generate()
        self.assertEqual(panel.result_var.get(), "")
        self.assertIn("at least one", panel.strength_meter.feedback_label.cget("text"))

    def test_strength_is_written_out_and_not_only_colored(self) -> None:
        meter = StrengthMeter(self.root, self.app.style_mgr)
        meter.update_strength("abc")
        self.assertEqual(meter.strength_label.cget("text"), "Very Weak")
        self.assertIn("bits", meter.entropy_label.cget("text"))


class DisplayTests(unittest.TestCase):
    def test_every_control_fits_at_150_percent(self) -> None:
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        self.addCleanup(root.destroy)
        root.withdraw()
        root.attributes("-alpha", 0)
        root.tk.call("tk", "scaling", 2.0)
        with patch.object(root, "winfo_fpixels", return_value=144.0):
            styles = StyleManager(root)
        self.assertEqual(styles.px(100), 150)
        styles.apply_theme("dark")
        dialog = AuthDialog(root, styles, "init")
        dialog.update()
        for control in (dialog.password_entry, dialog.confirm_entry, dialog.submit_button,
                        dialog.cancel_button):
            right = control.winfo_rootx() - dialog.winfo_rootx() + control.winfo_width()
            bottom = control.winfo_rooty() - dialog.winfo_rooty() + control.winfo_height()
            self.assertLessEqual(right, dialog.winfo_width())
            self.assertLessEqual(bottom, dialog.winfo_height())
        dialog.destroy()

    def test_text_contrast_on_every_glass_layer(self) -> None:
        def luminance(color: str) -> float:
            channels = [value / 255 for value in bytes.fromhex(color[1:])]
            linear = [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in channels]
            return .2126 * linear[0] + .7152 * linear[1] + .0722 * linear[2]

        def contrast(first: str, second: str) -> float:
            high, low = sorted((luminance(first), luminance(second)), reverse=True)
            return (high + .05) / (low + .05)

        for name, theme in THEMES.items():
            for ink, layers in (
                ("fg", ("surface", "bg_input", "quiet", "quiet_hover")),
                ("fg_secondary", ("surface",)), ("accent", ("surface", "quiet")),
                ("error", ("surface", "quiet")), ("warning", ("surface",)), ("success", ("surface",)),
                ("button_fg", ("button_bg", "button_hover")),
            ):
                for layer in layers:
                    with self.subTest(theme=name, ink=ink, layer=layer):
                        self.assertGreaterEqual(contrast(theme[ink], theme[layer]), 4.5)
            with self.subTest(theme=name, ink="field border and focus ring"):
                self.assertGreaterEqual(contrast(theme["border"], theme["surface"]), 3)
                self.assertGreaterEqual(contrast(theme["accent"], theme["surface"]), 3)

    def test_backdrop_colors_blend_between_the_theme_layers(self) -> None:
        self.assertEqual(mix("#000000", "#ffffff", 0), "#000000")
        self.assertEqual(mix("#000000", "#ffffff", 2), "#ffffff")
        flat = THEMES["high-contrast"]
        self.assertEqual(backdrop_color(flat, 10, 10, 800, 600), flat["bg"])


if __name__ == "__main__":
    unittest.main()
