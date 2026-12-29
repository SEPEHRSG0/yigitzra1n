from __future__ import annotations

import importlib.util
import struct
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "audit_biometric_kexts.py"
SPEC = importlib.util.spec_from_file_location("audit_biometric_kexts", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class AuditBiometricKextsTests(unittest.TestCase):
    def test_iocf_metadata_and_idref(self):
        raw = (
            b'<dict ID="root"><key>_PrelinkInfoDictionary</key><array>'
            b'<dict ID="drv"><key>CFBundleIdentifier</key><string>com.apple.driver.AppleMesaSEPDriver</string>'
            b'<key>CFBundleVersion</key><string>1.2</string></dict>'
            b'<dict><key>copy</key><dict IDREF="drv"/></dict>'
            b'</array></dict>'
        )
        parsed = MODULE.parse_prelink_xml(raw)
        self.assertEqual(parsed["_PrelinkInfoDictionary"][0]["CFBundleVersion"], "1.2")
        self.assertEqual(
            parsed["_PrelinkInfoDictionary"][1]["copy"]["CFBundleIdentifier"],
            "com.apple.driver.AppleMesaSEPDriver",
        )

    def test_macho_segment_section_file_offset(self):
        segment_size = 72 + 80
        header = struct.pack(
            "<8I", 0xFEEDFACF, 0x0100000C, 0, 2, 1, segment_size, 0, 0
        )
        segment = (
            struct.pack("<2I", 0x19, segment_size)
            + b"__PRELINK_INFO".ljust(16, b"\0")
            + struct.pack("<4Q4I", 0x100000, 0x1000, 0x100, 0x100, 7, 3, 1, 0)
        )
        section = (
            b"__info".ljust(16, b"\0")
            + b"__PRELINK_INFO".ljust(16, b"\0")
            + struct.pack("<2Q8I", 0x100000, 0x80, 0x200, 0, 0, 0, 0, 0, 0, 0)
        )
        parsed = MODULE.parse_segments(header + segment + section)
        self.assertEqual(parsed[0]["name"], "__PRELINK_INFO")
        self.assertEqual(parsed[0]["sections"][0]["offset"], 0x200)
        self.assertEqual(parsed[0]["sections"][0]["size"], 0x80)

    def test_driver_filter_terms_are_bounded(self):
        self.assertIn("AppleMesa", MODULE.DRIVER_TERMS)
        self.assertIn(b"AppleBiometricSensor", MODULE.KERNEL_TERMS)


if __name__ == "__main__":
    unittest.main()
