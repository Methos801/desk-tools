"""The marketplace file is what lets an installed copy of the plugin find new versions.

Run from the repository root:

    python -m unittest discover -s tests -v

Standard library only; Python 3.8+.
"""
import json
import os
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARKETPLACE = os.path.join(REPO, ".github", "plugin", "marketplace.json")


def load(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


class MarketplaceTests(unittest.TestCase):
    def entry(self):
        catalog = load(MARKETPLACE)
        self.assertEqual(catalog["name"], "desk-tools")
        self.assertTrue(catalog["owner"]["name"])
        self.assertEqual([p["name"] for p in catalog["plugins"]], ["desk-tools"])
        return catalog["plugins"][0]

    def test_the_listed_plugin_is_the_one_in_this_repository(self):
        entry = self.entry()
        self.assertEqual(entry["source"], "./plugins/desk-tools")
        plugin = load(os.path.join(REPO, "plugins", "desk-tools", "plugin.json"))
        for key in ("name", "version", "description"):
            with self.subTest(key=key):
                self.assertEqual(entry[key], plugin[key])

    def test_the_readme_gives_the_install_and_update_commands(self):
        with open(os.path.join(REPO, "README.md"), encoding="utf-8") as handle:
            readme = handle.read()
        for command in ("copilot plugin uninstall desk-tools",
                        "copilot plugin marketplace add Methos801/desk-tools",
                        "copilot plugin install desk-tools@desk-tools",
                        "copilot plugin update desk-tools@desk-tools"):
            with self.subTest(command=command):
                self.assertIn(command, readme)


if __name__ == "__main__":
    unittest.main()
