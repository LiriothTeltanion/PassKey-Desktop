"""Check the local icon vocabulary without creating a window or using a vault."""
import unittest

from ui_gui.icons import _ARCHETYPE_TONES, _service_sdf, classify_service


class ServiceIconTests(unittest.TestCase):
    def test_recognizes_words_without_partial_matches(self):
        for label, kind in (
            ("Taxi", "travel"), ("PostgreSQL", "work"), ("TeamMail", "email"),
            ("Figma", "creative"), ("Spotify", "music"), ("GitHub", "repository"),
            ("Telegram", "messages"), ("תמונות", "photos"), ("Agenda", "calendar"),
            ("correo", "email"), ("בנק", "banking"), ("unlisted", "vault"),
        ):
            with self.subTest(label=label):
                self.assertEqual(classify_service(label), kind)
        self.assertEqual(classify_service("GitHub", "Education"), "education")

    def test_every_glyph_has_a_distinct_silhouette(self):
        silhouettes = set()
        for name in _ARCHETYPE_TONES:
            glyph = _service_sdf(name)
            pixels = bytes(glyph(x / 32, y / 32) <= 0 for x in range(33) for y in range(33))
            with self.subTest(name=name):
                self.assertIn(1, pixels)
                self.assertNotIn(pixels, silhouettes)
                silhouettes.add(pixels)
