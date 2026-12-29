import plistlib
import tempfile
import unittest
import zipfile
from pathlib import Path
import sys

# Make the repository's tools/ directory importable during unittest discovery.
ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = ROOT / "tools"
sys.path.insert(0, str(TOOLS_DIR))

from a9_ios18_audit import audit_ipsw, audit_manifest


def identity(board, product, chip, bdid, components=None):
    components = components or ["KernelCache", "DeviceTree", "SEP"]
    return {
        "Info": {"DeviceClass": board, "ProductType": product},
        "ApChipID": chip,
        "ApBoardID": bdid,
        "Manifest": {
            name: {"Info": {"Path": f"Firmware/{name}.im4p"}}
            for name in components
        },
    }


class AuditTests(unittest.TestCase):
    def test_exact_n71_identity_passes_manifest_gate(self):
        manifest = {
            "ProductVersion": "18.7.12",
            "ProductBuildVersion": "22H390",
            "BuildIdentities": [identity("N71AP", "iPhone8,1", 0x8000, 0x04)],
        }
        result = audit_manifest(manifest)
        self.assertTrue(result["native_restore_identity_ready"])
        self.assertEqual(result["identity_with_required_components_count"], 1)

    def test_lowercase_device_class_matches_n71_board(self):
        manifest = {
            "ProductVersion": "15.8.8",
            "ProductBuildVersion": "19H422",
            "BuildIdentities": [identity("n71ap", None, 0x8000, 0x04)],
        }
        result = audit_manifest(manifest)
        self.assertEqual(result["board_identity_count"], 1)
        self.assertEqual(result["exact_hardware_identity_count"], 1)
        self.assertTrue(result["native_restore_identity_ready"])

    def test_a10_donor_is_not_mistaken_for_n71(self):
        manifest = {
            "ProductVersion": "18.7.12",
            "ProductBuildVersion": "22H390",
            "BuildIdentities": [identity("D111AP", "iPhone9,4", 0x8010, 0x0E)],
        }
        result = audit_manifest(manifest)
        self.assertFalse(result["native_identity_found"])
        self.assertFalse(result["native_restore_identity_ready"])

    def test_n71_identity_missing_sep_is_incomplete(self):
        manifest = {
            "BuildIdentities": [
                identity("N71AP", "iPhone8,1", 0x8000, 0x04, ["KernelCache", "DeviceTree"])
            ],
        }
        result = audit_manifest(manifest)
        self.assertTrue(result["native_identity_found"])
        self.assertFalse(result["required_components_found"])

    def test_wrong_chip_id_does_not_match(self):
        manifest = {
            "BuildIdentities": [identity("N71AP", "iPhone8,1", 0x8010, 0x04)],
        }
        result = audit_manifest(manifest)
        self.assertFalse(result["native_identity_found"])

    def test_reads_build_manifest_from_ipsw(self):
        manifest = {
            "ProductVersion": "18.7.12",
            "ProductBuildVersion": "22H390",
            "BuildIdentities": [identity("D111AP", "iPhone9,4", 0x8010, 0x0E)],
        }
        with tempfile.TemporaryDirectory() as td:
            ipsw = Path(td) / "donor.ipsw"
            with zipfile.ZipFile(ipsw, "w") as archive:
                archive.writestr("BuildManifest.plist", plistlib.dumps(manifest))
            result = audit_ipsw(ipsw)
        self.assertEqual(result["ipsw_build"], "22H390")
        self.assertFalse(result["native_restore_identity_ready"])


if __name__ == "__main__":
    unittest.main()
