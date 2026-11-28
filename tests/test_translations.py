"""Validation tests for integration metadata and translation files."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
INTEGRATION_DIR = ROOT / "custom_components" / "ring_doorbell_2way"


def _collect_key_paths(data: dict[str, Any], prefix: str = "") -> set[str]:
    """Return dotted key paths for every nested dictionary entry."""
    keys: set[str] = set()
    for key, value in data.items():
        path = f"{prefix}.{key}" if prefix else key
        keys.add(path)
        if isinstance(value, dict):
            keys.update(_collect_key_paths(value, path))
    return keys


class TestMetadataAndTranslations(unittest.TestCase):
    """Validate manifest.json, hacs.json, strings.json, and translations."""

    def test_manifest_and_hacs_json(self) -> None:
        """Manifest and HACS JSON contain required Home Assistant 2026.11 metadata."""
        manifest = json.loads((INTEGRATION_DIR / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["domain"], "ring_doorbell_2way")
        self.assertTrue(manifest["config_flow"])
        self.assertIn("ring", manifest["dependencies"])
        self.assertTrue(manifest["version"])
        self.assertIn("ring-doorbell>=0.9.14", manifest["requirements"])

        hacs = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
        self.assertEqual(hacs["homeassistant"], "2026.11.0")
        self.assertTrue(hacs["render_readme"])

    def test_translations_parity_and_no_core_placeholders(self) -> None:
        """strings.json, en.json, and de.json share identical keys without [%key:]."""
        strings_raw = (INTEGRATION_DIR / "strings.json").read_text(encoding="utf-8")
        en_raw = (INTEGRATION_DIR / "translations" / "en.json").read_text(encoding="utf-8")
        de_raw = (INTEGRATION_DIR / "translations" / "de.json").read_text(encoding="utf-8")

        for raw in (strings_raw, en_raw, de_raw):
            self.assertNotIn("[%key:", raw)

        strings = json.loads(strings_raw)
        en = json.loads(en_raw)
        de = json.loads(de_raw)

        self.assertEqual(_collect_key_paths(strings), _collect_key_paths(en))
        self.assertEqual(_collect_key_paths(strings), _collect_key_paths(de))


if __name__ == "__main__":
    unittest.main()
