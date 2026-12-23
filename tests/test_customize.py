from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ruamel.yaml import YAML

from scripts.customize import customize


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

    def test_obsidian_matches_upstream_pr(self):
        locale = self.path.with_name("Obsidian.Obsidian.locale.en-US.yaml")
        locale.write_text("PackageLocale: en-US\n")
        customize(self.output, OBSIDIAN)
        expected = self.yaml.load(FIXTURES / "514718.installer.yaml")
        self.assertEqual(self.yaml.load(self.path), expected)
        self.assertEqual(locale.read_text(), "PackageLocale: en-US\n")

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
