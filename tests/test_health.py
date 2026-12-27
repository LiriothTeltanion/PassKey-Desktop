"""Vault health: scoring rules and the window that presents them."""

import unittest
from unittest.mock import patch

from core import audit
from tests.test_interface import SECRET, InterfaceCase
from ui_gui import gui_app as gui
from ui_gui.health import HealthDialog, ScoreRing, describe_issue, score_band

STRONG = "fixture-Only-{}-Quartz!Meadow#Lantern"


class HealthScoreTests(unittest.TestCase):
    """Score synthetic passwords without a database or an encryption key."""

    def review(self, passwords: list[str]) -> dict:
        rows = [{"id": i, "service_name": f"Service {i}"} for i in range(1, len(passwords) + 1)]

        def read(cred_id: int, decrypt: bool = False) -> tuple:
            return True, "", {**rows[cred_id - 1], "password": passwords[cred_id - 1]}

        with patch.object(audit, "is_vault_unlocked", return_value=True), \
                patch.object(audit.Credentials, "get_all", return_value=rows), \
                patch.object(audit, "get_credential", side_effect=read):
            return audit.calculate_security_health_score()

    def test_strong_unique_passwords_reach_the_full_score(self) -> None:
        result = self.review([STRONG.format(i) for i in range(3)])
        self.assertEqual(result["score"], 100)
        self.assertEqual(result["issues"], [])

    def test_vault_size_does_not_change_the_score(self) -> None:
        few = self.review([STRONG.format(i) for i in range(2)])
        many = self.review([STRONG.format(i) for i in range(25)])
        self.assertEqual(few["score"], many["score"])

    def test_weak_and_shared_items_come_first_without_exposing_the_password(self) -> None:
        shared_strong = STRONG.format("shared")
        result = self.review(["abc123", STRONG.format(1), shared_strong, shared_strong,
                              "kitten", "kitten"])
        self.assertEqual([item["id"] for item in result["issues"]], [5, 6, 3, 4, 1])
        self.assertEqual(result["issues"][0]["shared_with"], ["Service 6"])
        self.assertLess(result["score"], 60)
        for secret in ("abc123", "kitten", shared_strong):
            self.assertNotIn(secret, repr(result))

    def test_empty_and_locked_vaults_have_no_analysis(self) -> None:
        self.assertEqual(self.review([])["analyzed"], 0)
        with patch.object(audit, "is_vault_unlocked", return_value=False), \
                patch.object(audit, "get_credential") as read:
            self.assertEqual(audit.calculate_security_health_score()["score"], 0)
            read.assert_not_called()

    def test_labels_match_the_score(self) -> None:
        self.assertEqual([score_band(value)[0] for value in (100, 80, 79, 60, 40, 39, 0)],
                         ["Excellent", "Excellent", "Good", "Good", "Fair",
                          "Needs work", "Needs work"])
        self.assertEqual(score_band(92, pending=True)[0], "Good")


class HealthWindowTests(InterfaceCase):
    """Open the real dialog over a throwaway vault."""

    def show(self, **options: object) -> HealthDialog:
        dialog = HealthDialog(self.root, self.app.style_mgr, **options)
        self.root.update()
        return dialog

    def reuse(self) -> None:
        self.third = self.add("Quill Notes", SECRET)

    def test_reused_password_is_explained_without_showing_it(self) -> None:
        self.reuse()
        dialog = self.show()
        self.assertEqual(dialog.metrics, {"Checked": 3, "Weak": 0, "Reused": 2})
        rows = [dialog.table.item(row, "values") for row in dialog.table.get_children()]
        self.assertIn(("Harbor Mail", "Same password as Quill Notes"), rows)
        self.assertNotIn(SECRET, self.texts(dialog) + repr(rows) + repr(vars(dialog)))

    def test_choosing_an_item_opens_its_editor(self) -> None:
        self.reuse()
        self.root.after(50, lambda: next(child for child in self.root.winfo_children()
                                         if isinstance(child, HealthDialog)).edit_button.invoke())
        with patch.object(self.app, "_edit_credential_by_id") as edit:
            self.app._on_health()
        edit.assert_called_once()
        self.assertIn(edit.call_args.args[0], (self.first, self.third))

    def test_read_only_mode_offers_no_change(self) -> None:
        self.reuse()
        dialog = self.show(editable=False)
        self.assertFalse(dialog.edit_button.winfo_ismapped())
        dialog.choose()
        self.assertIsNone(dialog.result)

    def test_healthy_vault_has_a_clear_message(self) -> None:
        dialog = self.show()
        self.assertEqual(dialog.headline(), "Every password looks good")
        self.assertFalse(dialog.edit_button.winfo_ismapped())

    def test_full_score_draws_a_closed_ring(self) -> None:
        for score, shapes in ((100, ["oval", "oval"]), (99, ["oval", "arc"])):
            ring = ScoreRing(self.root, self.app.style_mgr, score)
            drawn = [ring.type(item) for item in ring.find_all() if ring.type(item) != "text"]
            self.assertEqual(drawn, shapes)

    def test_reason_names_two_services_and_counts_the_rest(self) -> None:
        item = {"weak": True, "shared_with": ["Atlas", "Moss", "Reed"]}
        self.assertEqual(describe_issue(item),
                         "Same password as Atlas, Moss and 1 more. Short or simple, so easier to guess")

    def test_locking_closes_the_window(self) -> None:
        dialog = self.show()
        self.app._clear_workspace()
        self.assertFalse(dialog.winfo_exists())

    def test_locked_vault_does_not_open_the_view(self) -> None:
        with patch.object(gui, "is_vault_unlocked", return_value=False), \
                patch.object(gui, "HealthDialog") as view:
            self.app._on_health()
        view.assert_not_called()

    def test_shortcut_does_not_erase_the_search(self) -> None:
        self.app.search_var.set("Harbor")
        with patch.object(gui, "HealthDialog") as view, patch.object(self.root, "wait_window"):
            view.return_value.result = None
            self.app.search_entry.focus_force()
            self.root.update()
            self.app.search_entry.event_generate("<Control-h>")
            self.root.update()
        view.assert_called_once()
        self.assertEqual(self.app.search_var.get(), "Harbor")


if __name__ == "__main__":
    unittest.main()
