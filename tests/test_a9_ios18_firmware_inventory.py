import hashlib
import plistlib
import tempfile
import unittest
import zipfile
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from a9_ios18_firmware_inventory import compare_ipsws, inventory_ipsw


def build_identity(board, chip, bdid, components):
    return {
        "Info": {"DeviceClass": board},
        "ApChipID": chip,
        "ApBoardID": bdid,
        "Manifest": {
            name: {"Info": {"Path": path}}
            for name, path in components.items()
        },
    }


class FirmwareInventoryTests(unittest.TestCase):
    def make_ipsw(self, path, version, build, identity, payloads):
        manifest = {
            "ProductVersion": version,
            "ProductBuildVersion": build,
            "BuildIdentities": [identity],
        }
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("BuildManifest.plist", plistlib.dumps(manifest))
            for member, data in payloads.items():
                archive.writestr(member, data)

    def test_inventory_hashes_selected_components(self):
        with tempfile.TemporaryDirectory() as td:
            ipsw = Path(td) / "base.ipsw"
            payload = b"kernel-test-payload"
            identity = build_identity(
                "n71ap", 0x8000, 0x04, {"KernelCache": "kernelcache.release.n71"}
            )
            self.make_ipsw(
                ipsw, "15.8.8", "19H422", identity,
                {"kernelcache.release.n71": payload},
            )
            result = inventory_ipsw(
                ipsw, board="N71AP", chip_id=0x8000, board_id=0x04,
                components=("KernelCache",),
            )
        component = result["components"]["KernelCache"]
        self.assertTrue(component["present_in_archive"])
        self.assertEqual(component["sha256"], hashlib.sha256(payload).hexdigest())
        self.assertEqual(result["product_build"], "19H422")

    def test_rejects_wrong_board_identity(self):
        with tempfile.TemporaryDirectory() as td:
            ipsw = Path(td) / "donor.ipsw"
            identity = build_identity(
                "j171ap", 0x8010, 0x1C, {"KernelCache": "kernelcache.release.ipad7c"}
            )
            self.make_ipsw(ipsw, "18.7.12", "22H390", identity, {})
            with self.assertRaisesRegex(ValueError, "No BuildIdentity matches"):
                inventory_ipsw(
                    ipsw, board="n71ap", chip_id=0x8000, board_id=0x04,
                    components=("KernelCache",),
                )

    def test_compare_baseline_and_donor(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "base.ipsw"
            donor = Path(td) / "donor.ipsw"
            self.make_ipsw(
                base, "15.8.8", "19H422",
                build_identity("n71ap", 0x8000, 0x04, {"KernelCache": "kc"}),
                {"kc": b"base-kernel"},
            )
            self.make_ipsw(
                donor, "18.7.12", "22H390",
                build_identity("j171ap", 0x8010, 0x1C, {"KernelCache": "kc"}),
                {"kc": b"donor-kernel"},
            )
            result = compare_ipsws(
                base, donor,
                baseline_board="n71ap", baseline_chip_id=0x8000, baseline_board_id=0x04,
                donor_board="j171ap", donor_chip_id=0x8010, donor_board_id=0x1C,
                components=("KernelCache",),
            )
        self.assertFalse(result["component_comparison"]["KernelCache"]["same_sha256"])
        self.assertEqual(result["baseline"]["product_build"], "19H422")
        self.assertEqual(result["donor"]["product_build"], "22H390")


if __name__ == "__main__":
    unittest.main()
