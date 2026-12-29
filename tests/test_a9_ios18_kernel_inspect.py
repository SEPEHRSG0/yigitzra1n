import importlib.util
import struct
import unittest
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "a9_ios18_kernel_inspect.py"
SPEC = importlib.util.spec_from_file_location("kernel_inspect", MODULE)
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


def make_macho(commands: bytes, count: int) -> bytes:
    header = struct.pack(
        "<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 2, count, len(commands), 0, 0
    )
    return header + commands


class MachOTests(unittest.TestCase):
    def test_arm64_uuid_and_prelink_segment(self):
        uuid_cmd = struct.pack("<II", 0x1B, 24) + bytes(range(16))
        name = b"__PRELINK_INFO".ljust(16, b"\0")
        segment_cmd = struct.pack(
            "<II16sQQQQiiII", 0x19, 72, name, 0x1000, 0x2000, 0x100,
            0x300, 7, 5, 0, 0
        )
        result = MOD.parse_macho64(make_macho(uuid_cmd + segment_cmd, 2))
        self.assertTrue(result["is_arm64"])
        self.assertEqual(result["prelink_info_segment"]["filesize"], 0x300)
        self.assertEqual(
            result["uuid"], "00010203-0405-0607-0809-0a0b0c0d0e0f"
        )

    def test_build_version(self):
        command = struct.pack("<IIIIII", 0x32, 24, 2, 0x000F0201, 0x00110200, 0)
        result = MOD.parse_macho64(make_macho(command, 1))
        self.assertEqual(result["build_version"]["platform_id"], 2)
        self.assertEqual(result["build_version"]["minos"], "15.2.1")
        self.assertEqual(result["build_version"]["sdk"], "17.2.0")

    def test_wrong_magic_rejected(self):
        with self.assertRaises(ValueError):
            MOD.parse_macho64(b"NOPE" + bytes(64))

    def test_truncated_load_command_rejected(self):
        command = struct.pack("<II", 0x1B, 100)
        with self.assertRaises(ValueError):
            MOD.parse_macho64(make_macho(command, 1))


if __name__ == "__main__":
    unittest.main()
