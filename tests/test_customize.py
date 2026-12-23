from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ruamel.yaml import YAML

from scripts.customize import customize, truncate_notes


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
OBSIDIAN = ROOT / "packages" / "Obsidian.Obsidian.yaml"


class OverrideTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.output = Path(temp.name)
        self.path = self.output / "manifests/o/Obsidian/Obsidian/1.16.2/Obsidian.Obsidian.installer.yaml"
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes((FIXTURES / "514707.installer.yaml").read_bytes())
        self.yaml = YAML(typ="safe")

        self.locale = self.path.with_name("Obsidian.Obsidian.locale.en-US.yaml")
        self.locale.write_bytes((FIXTURES / "514707.locale.en-US.yaml").read_bytes())

    def apply_feed(self, entries):
        feed = f'<feed xmlns="http://www.w3.org/2005/Atom">{entries}</feed>'
        with patch("scripts.customize.urlopen", return_value=BytesIO(feed.encode())):
            customize(self.output, OBSIDIAN)
        return self.yaml.load(self.locale)

    def test_obsidian_matches_upstream_pr(self):
        entries = """
          <entry><link href="https://obsidian.md/changelog/2026-12-22-mobile-v1.16.2/"/>
            <content>Mobile</content></entry>
          <entry><link href="https://obsidian.md/changelog/2026-12-22-desktop-v1.16.20/"/>
            <content>Other version</content></entry>
          <entry><link href="https://obsidian.md/changelog/2026-12-21-desktop-v1.16.2/"/>
            <content type="html"><![CDATA[<p>Summary</p><h2>New</h2>
            <ul><li>Added <strong>bold</strong> &amp; <code>code</code>.</li></ul>]]></content>
          </entry>"""
        expected_locale = self.yaml.load(self.locale)
        expected_locale["ReleaseNotes"] = "Summary\nNew\n- Added bold & code."
        expected_locale["ReleaseNotesUrl"] = "https://obsidian.md/changelog/2026-12-21-desktop-v1.16.2/"
        self.assertEqual(self.apply_feed(entries), expected_locale)
        expected = self.yaml.load(FIXTURES / "514718.installer.yaml")
        self.assertEqual(self.yaml.load(self.path), expected)

    def test_prefer_public_desktop_notes_that_fit(self):
        result = self.apply_feed("""
          <entry><link href="https://obsidian.md/changelog/2026-12-21-desktop-v1.16.2/"/>
            <content>Preview</content></entry>
          <entry><title>Obsidian 1.16 Desktop (Public)</title>
            <link href="https://obsidian.md/changelog/2026-12-22-desktop-v1.16.2/"/>
            <content>Public</content></entry>""")
        self.assertEqual(result["ReleaseNotes"], "Public")

    def test_long_public_notes_end_at_last_complete_bullet(self):
        result = self.apply_feed(f"""
          <entry><link href="https://obsidian.md/changelog/2026-12-21-desktop-v1.16.2/"/>
            <content>Preview</content></entry>
          <entry><title>Obsidian 1.16 Desktop (Public)</title>
            <link href="https://obsidian.md/changelog/2026-12-22-desktop-v1.16.2/"/>
            <content type="html"><![CDATA[<p>Summary</p><li>Complete</li>
              <h2>Next section</h2><li>{'x' * 10000}</li>]]></content></entry>""")
        self.assertEqual(result["ReleaseNotes"], "Summary\n- Complete")
        self.assertEqual(result["ReleaseNotesUrl"], "https://obsidian.md/changelog/2026-12-22-desktop-v1.16.2/")

    def test_notes_at_character_limit(self):
        exact = "- " + "x" * 9998
        self.assertEqual(truncate_notes(exact), exact)
        self.assertEqual(truncate_notes(exact + "\n- Next"), exact)
        self.assertEqual(truncate_notes("x" * 10001), "x" * 10000)

    def test_keep_komac_notes_when_feed_has_no_match(self):
        original = self.locale.read_bytes()
        self.apply_feed("")
        self.assertEqual(self.locale.read_bytes(), original)

    def test_keep_komac_notes_on_timeout(self):
        original = self.locale.read_bytes()
        with patch("scripts.customize.urlopen", side_effect=TimeoutError("timed out")):
            customize(self.output, OBSIDIAN)
        self.assertEqual(self.locale.read_bytes(), original)

    def test_multiple_sources_stop_release(self):
        manifest = self.yaml.load(self.path)
        manifest["Installers"].append({"Architecture": "arm64", "InstallerUrl": "other.exe"})
        self.yaml.dump(manifest, self.path)
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "exactly one source"):
            customize(self.output, OBSIDIAN)
        self.assertEqual(self.path.read_bytes(), before)

    def test_set_and_remove_without_matrix(self):
        config = self.output / OBSIDIAN.name
        config.write_text("installer:\n  remove: [InstallerLocale, Missing]\n  set:\n    UpgradeBehavior: uninstallPrevious\n")
        before = self.yaml.load(self.path)
        customize(self.output, config)
        result = self.yaml.load(self.path)
        self.assertEqual(result["UpgradeBehavior"], "uninstallPrevious")
        self.assertNotIn("InstallerLocale", result)
        self.assertEqual(result["Installers"], before["Installers"])

    def test_missing_manifest_stops_release(self):
        with self.assertRaisesRegex(ValueError, "found 0"):
            customize(self.output / "empty", OBSIDIAN)
