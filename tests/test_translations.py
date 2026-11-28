"""Validation tests for integration metadata, brand assets, and translations."""

from __future__ import annotations

import json
import struct
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
INTEGRATION_DIR = ROOT / "custom_components" / "ring_doorbell_2way"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
EXPECTED_BRAND_FILES: dict[str, tuple[int, int]] = {
    "icon.png": (256, 256),
    "icon@2x.png": (512, 512),
    "dark_icon.png": (256, 256),
    "dark_icon@2x.png": (512, 512),
    "logo.png": (760, 180),
    "logo@2x.png": (1520, 360),
    "dark_logo.png": (760, 180),
    "dark_logo@2x.png": (1520, 360),
}


def _read_png_header(data: bytes) -> tuple[int, int, int]:
    """Parse ``(width, height, color_type)`` from a PNG IHDR chunk without Pillow."""
    if not data.startswith(PNG_SIGNATURE) or len(data) < 26 or data[12:16] != b"IHDR":
        raise AssertionError("Invalid PNG header")
    width, height, _bit_depth, color_type = struct.unpack(">IIBB", data[16:26])
    return width, height, color_type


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
    """Validate manifest.json, hacs.json, brand assets, strings.json, and translations."""

    def test_manifest_and_hacs_json(self) -> None:
        """Manifest satisfies Hassfest ordering and HACS JSON contains required fields."""
        manifest = json.loads((INTEGRATION_DIR / "manifest.json").read_text(encoding="utf-8"))
        keys = list(manifest.keys())
        self.assertGreaterEqual(len(keys), 2)
        self.assertEqual(keys[:2], ["domain", "name"])
        self.assertEqual(keys[2:], sorted(keys[2:]))

        self.assertEqual(manifest["domain"], "ring_doorbell_2way")
        self.assertTrue(manifest["config_flow"])
        self.assertEqual(manifest["codeowners"], ["@vitals5"])
        self.assertEqual(manifest["documentation"], "https://github.com/vitals5/ring_doorbell_2way")
        self.assertEqual(
            manifest["issue_tracker"],
            "https://github.com/vitals5/ring_doorbell_2way/issues",
        )
        self.assertIn("ring", manifest["dependencies"])
        self.assertEqual(manifest["version"], "1.1.0")
        self.assertIn("ring-doorbell>=0.9.14", manifest["requirements"])

        hacs = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
        self.assertEqual(hacs["homeassistant"], "2026.11.0")
        self.assertTrue(hacs["render_readme"])

    def test_translations_parity_and_no_core_placeholders(self) -> None:
        """strings.json, en.json, and de.json share identical keys and localized entity names."""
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
        self.assertEqual(strings["entity"]["camera"]["live_2_way"]["name"], "Live 2-Way")
        self.assertEqual(en["entity"]["camera"]["live_2_way"]["name"], "Live 2-Way")
        self.assertEqual(de["entity"]["camera"]["live_2_way"]["name"], "Live 2-Wege")

    def test_brand_assets_complete_and_valid(self) -> None:
        """All 8 HA/HACS brand PNGs exist identically in root and integration brand dirs."""
        root_brand = ROOT / "brand"
        comp_brand = INTEGRATION_DIR / "brand"

        for filename, expected_size in EXPECTED_BRAND_FILES.items():
            root_path = root_brand / filename
            comp_path = comp_brand / filename
            self.assertTrue(root_path.is_file(), f"Missing {root_path}")
            self.assertTrue(comp_path.is_file(), f"Missing {comp_path}")
            raw_bytes = comp_path.read_bytes()
            self.assertEqual(root_path.read_bytes(), raw_bytes)

            width, height, color_type = _read_png_header(raw_bytes)
            self.assertEqual((width, height), expected_size)
            self.assertEqual(color_type, 6)  # RGBA


if __name__ == "__main__":
    unittest.main()
