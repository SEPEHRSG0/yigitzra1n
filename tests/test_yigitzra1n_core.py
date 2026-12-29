import importlib.util
import plistlib
import py_compile
import re
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_module(name: str, rel_path: str):
    path = ROOT / rel_path
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def make_minimal_macho64(sec_offset: int = 4096) -> bytes:
    # 32-byte mach_header_64 + 152-byte LC_SEGMENT_64 (72-byte seg + 80-byte section_64)
    seg_cmdsize = 72 + 80
    hdr = struct.pack(
        "<IIIIIIII",
        0xFEEDFACF,  # MH_MAGIC_64
        0x0100000C,  # CPU_TYPE_ARM64
        0,           # cpusubtype
        2,           # MH_EXECUTE
        1,           # ncmds
        seg_cmdsize, # sizeofcmds
        0,           # flags
        0,           # reserved
    )
    seg = struct.pack(
        "<II16sQQQQIIII",
        0x19,        # LC_SEGMENT_64
        seg_cmdsize,
        b"__TEXT\x00" + b"\x00" * 9,
        0x100000000, # vmaddr
        0x4000,      # vmsize
        0,           # fileoff
        0x4000,      # filesize
        5,           # maxprot
        5,           # initprot
        1,           # nsects
        0,           # flags
    )
    sect = struct.pack(
        "<16s16sQQIIIIIIII",
        b"__text\x00" + b"\x00" * 9,
        b"__TEXT\x00" + b"\x00" * 9,
        0x100000000 + sec_offset, # addr
        16,                       # size
        sec_offset,               # offset
        2,                        # align
        0, 0, 0x80000400, 0, 0, 0
    )
    blob = bytearray(max(sec_offset + 64, 512))
    blob[0:32] = hdr
    blob[32 : 32 + 72] = seg
    blob[32 + 72 : 32 + 72 + 80] = sect
    return bytes(blob)


class TestVersionAndParity(unittest.TestCase):
    def test_version_file_format(self):
        ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertRegex(ver, r"^\d+\.\d+\.\d+$")

    def test_readme_matches_version(self):
        import os
        ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertRegex(readme, r"# yigitzra1n v\d+\.\d+\.\d+")
        if os.environ.get("YIGITZRA1N_RELEASE_CHECK") == "1":
            self.assertIn(f"# yigitzra1n v{ver}", readme)
            self.assertTrue(
                f"## What's new in v{ver}" in readme or f"### v{ver}" in readme,
                f"Missing English release notes heading for v{ver}",
            )
            self.assertTrue(
                f"## v{ver} ile neler yeni?" in readme or readme.count(f"### v{ver}") >= 2,
                f"Missing Turkish release notes heading for v{ver}",
            )

    def test_macos_app_plist_matches_version(self):
        ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        plist_path = ROOT / "yigitzra1n.app/Contents/Info.plist"
        if not plist_path.is_file():
            self.skipTest("macOS app bundle not present")
        with plist_path.open("rb") as f:
            pl = plistlib.load(f)
        self.assertEqual(pl.get("CFBundleShortVersionString"), ver)

    def test_ios_app_zip_parity_and_archive_safety(self):
        ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        zpath = ROOT / "targets/d111_ios18/assets/yigitzra1n-app.zip"
        self.assertTrue(zpath.is_file(), "Missing d111 yigitzra1n-app.zip asset")
        with zipfile.ZipFile(zpath) as zf:
            names = zf.namelist()
            for name in names:
                self.assertFalse(name.startswith("/"), f"Absolute path in zip: {name}")
                parts = Path(name).parts
                self.assertNotIn("..", parts, f"Path traversal in zip: {name}")
            self.assertIn("yigitzra1n.app/libyigitzra1n_sb.dylib", names)
            pl = plistlib.loads(zf.read("yigitzra1n.app/Info.plist"))
            self.assertEqual(pl.get("CFBundleShortVersionString"), ver)


class TestVersionComparison(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if str(ROOT / "scripts") not in sys.path:
            sys.path.insert(0, str(ROOT / "scripts"))
        cls.patch_pmu = load_module("test_patch_pmu", "scripts/patch_pmu.py")

    def test_parse_ver_ordering(self):
        pv = self.patch_pmu.parse_ver
        self.assertEqual(pv("5.4.14"), (5, 4, 14))
        self.assertEqual(pv("v2.6.0"), (2, 6))
        self.assertEqual(pv("2.6.0"), pv("2.6"))
        self.assertGreater(pv("5.4.14"), pv("5.4.9"))
        self.assertGreater(pv("12.0"), pv("7.5"))
        self.assertEqual(pv(""), (0,))
        self.assertEqual(pv("non-numeric"), (0,))

    def test_needs_patch_logic(self):
        np = self.patch_pmu.needs_patch
        empty = {"patches": {}}
        need, cur, target = np(empty, "posterboard_alpha_fix")
        self.assertTrue(need)
        self.assertEqual(cur, "")
        self.assertTrue(target)

        up_to_date = {"patches": {"posterboard_alpha_fix": {"version": target}}}
        need2, cur2, _ = np(up_to_date, "posterboard_alpha_fix")
        self.assertFalse(need2)
        self.assertEqual(cur2, target)

        need3, _, _ = np(up_to_date, "posterboard_alpha_fix", force=True)
        self.assertTrue(need3)


class TestMachOInjectDylib(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inj = load_module("test_inject_dylib", "scripts/inject_dylib.py")

    def test_inject_weak_and_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            in_p = Path(td) / "bin.in"
            out1 = Path(td) / "bin.out1"
            out2 = Path(td) / "bin.out2"
            in_p.write_bytes(make_minimal_macho64(4096))

            self.inj.inject_dylib(str(in_p), "/usr/lib/libtest_weak.dylib", str(out1), weak=True)
            b1 = out1.read_bytes()
            _, _, _, _, ncmds1, sizeofcmds1, _, _ = struct.unpack_from("<IIIIIIII", b1, 0)
            self.assertEqual(ncmds1, 2)
            self.assertEqual(sizeofcmds1 % 8, 0)
            lc_cmd, lc_size = struct.unpack_from("<II", b1, 32 + 152)
            self.assertEqual(lc_cmd, self.inj.LC_LOAD_WEAK_DYLIB)
            self.assertIn(b"/usr/lib/libtest_weak.dylib\x00", b1[32 : 32 + sizeofcmds1])

            # Second injection of the same dylib must be a no-op
            self.inj.inject_dylib(str(out1), "/usr/lib/libtest_weak.dylib", str(out2), weak=True)
            self.assertEqual(out2.read_bytes(), b1)

    def test_reject_non_macho_and_tight_padding(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "not_macho"
            out = Path(td) / "out"
            bad.write_bytes(b"NOT_A_MACHO" * 16)
            with self.assertRaises(SystemExit):
                self.inj.inject_dylib(str(bad), "/usr/lib/libx.dylib", str(out), weak=True)

            tight = Path(td) / "tight_macho"
            tight.write_bytes(make_minimal_macho64(sec_offset=32 + 152 + 8))
            with self.assertRaises(SystemExit):
                self.inj.inject_dylib(str(tight), "/usr/lib/libx_too_long_name.dylib", str(out), weak=True)


class TestSecurityDefaults(unittest.TestCase):
    def test_sshd_default_listen_is_localhost(self):
        src = (ROOT / "src/ios16_sshd_launcher.c").read_text(encoding="utf-8")
        self.assertIn('"ListenAddress 127.0.0.1\\n"', src)
        self.assertNotIn('"ListenAddress 0.0.0.0\\n"', src)

    def test_external_url_scheme_validation(self):
        if str(ROOT / "scripts") not in sys.path:
            sys.path.insert(0, str(ROOT / "scripts"))
        gb = load_module("test_gui_bridge", "scripts/gui_bridge.py")
        for bad in ("", "file:///etc/passwd", "javascript:alert(1)", "ftp://example.com", "ssh://127.0.0.1"):
            self.assertFalse(gb._open_external_url(bad), f"Should reject URL: {bad}")

    def test_html_helpers(self):
        if str(ROOT / "scripts") not in sys.path:
            sys.path.insert(0, str(ROOT / "scripts"))
        gb = load_module("test_gui_bridge_html", "scripts/gui_bridge.py")
        html = '<input type="hidden" name="csrf" value="abc123">'
        self.assertEqual(gb._extract_input_value(html, "csrf"), "abc123")
        self.assertEqual(gb._extract_input_value(html, "missing"), "")

    def test_passive_usb_classifier_and_v6_targets(self):
        import json
        if str(ROOT / "scripts") not in sys.path:
            sys.path.insert(0, str(ROOT / "scripts"))
        gb = load_module("test_gui_bridge_usb", "scripts/gui_bridge.py")
        self.assertEqual(gb._classify_passive_mode({0x4141}), "PongoOS")
        self.assertEqual(gb._classify_passive_mode({0x1227}), "DFU")
        self.assertEqual(gb._classify_passive_mode({0x1281}), "Recovery")
        self.assertEqual(gb._classify_passive_mode({0x12A8}), "Normal")
        self.assertIsNone(gb._classify_passive_mode(set()))

        cfg = json.loads((ROOT / "config/targets.json").read_text(encoding="utf-8"))
        tgts = cfg["targets"]
        for tid in ("n71_ios16", "n66_ios16", "d111_ios18", "d101_ios18", "d11_ios18", "d10_ios18"):
            self.assertIn(tid, tgts)
        self.assertFalse(tgts["n66_ios16"].get("experimental", False))
        self.assertEqual(tgts["n66_ios16"]["boards"], ["N66AP", "N66mAP"])
        self.assertTrue(tgts["d11_ios18"].get("experimental", False))
        self.assertTrue(tgts["d10_ios18"].get("experimental", False))

    def test_a10_board_meta_and_qc_relinker_no_json(self):
        a10_tools = str(ROOT / "targets/d111_ios18/tools")
        if a10_tools not in sys.path:
            sys.path.insert(0, a10_tools)
        ap = load_module("test_a10_pipeline", "targets/d111_ios18/tools/a10_pipeline.py")
        rqc = load_module("test_relink_qc", "targets/d111_ios18/tools/relink_qc_baseband_a10.py")
        for b, want_kc, want_qc in [
            ("d111ap", "kernelcache_d111_18.7.12.im4p", False),
            ("d101ap", "kernelcache_d111_18.7.12.im4p", False),
            ("d11ap", "kernelcache_d11_qc_18.7.12.im4p", True),
            ("d10ap", "kernelcache_d11_qc_18.7.12.im4p", True),
        ]:
            m = ap.board_meta(b)
            self.assertEqual(m["kc_im4p"], want_kc)
            self.assertEqual(bool(m["is_qc"]), want_qc)
        self.assertEqual(len(rqc.QCOM_DONOR_KEXTS), 4)
        src = (ROOT / "targets/d111_ios18/tools/relink_qc_baseband_a10.py").read_text(encoding="utf-8")
        self.assertNotIn(".json", src)

    def test_auto_update_enabled_and_no_downgrade(self):
        su = load_module("test_self_update", "scripts/self_update.py")
        self.assertGreater(su._parse_semver_tuple("6.0.3"), su._parse_semver_tuple("6.0.2"))
        self.assertTrue(callable(getattr(su, "get_remote_version", None)))
        su_src = (ROOT / "scripts/self_update.py").read_text(encoding="utf-8")
        self.assertNotIn("fetch_remote_version", su_src)
        sh = (ROOT / "yigitzra1n.sh").read_text(encoding="utf-8")
        self.assertIn("NO_UPDATE=0", sh)
        self.assertIn("YIGITZRA1N_NO_UPDATE", sh)

    def test_v603_guards_and_bundle_grouping(self):
        sp = load_module("test_stage_procursus", "scripts/stage_procursus_debs.py")
        jb = Path("/tmp/jb_test")
        self.assertEqual(
            sp._bundle_root_for_path(jb / "Applications/Sileo.app/Sileo", jb),
            jb / "Applications/Sileo.app",
        )
        self.assertEqual(
            sp._bundle_root_for_path(jb / "Applications/Sileo.app/Frameworks/Foo.framework/Foo", jb),
            jb / "Applications/Sileo.app",
        )
        self.assertIsNone(sp._bundle_root_for_path(jb / "usr/bin/ssh", jb))
        sh = (ROOT / "yigitzra1n.sh").read_text(encoding="utf-8")
        self.assertIn("uses the A9 SSH RamDisk flow", sh)
        self.assertIn("WARNING: restoring stock iOS erases all data", sh)
        pb = (ROOT / "scripts/pongo_boot.py").read_text(encoding="utf-8")
        self.assertIn("iboot-2696", pb)
        env_sh = (ROOT / "scripts/00_check_env.sh").read_text(encoding="utf-8")
        self.assertIn("install-app", env_sh)

    def test_a9_ipsw_globs_exclude_iphone7_p3(self):
        import fnmatch
        env_txt = (ROOT / "config/firmware_urls.env").read_text(encoding="utf-8")
        globs = {}
        for line in env_txt.splitlines():
            if line.startswith(("IPSW_6S_1588_GLOB=", "IPSW_6SP_1588_GLOB=")):
                k, v = line.split("=", 1)
                globs[k] = v.strip().strip('"')
        self.assertTrue(fnmatch.fnmatch("iPhone_4.7_15.8.8_19H422_Restore.ipsw", globs["IPSW_6S_1588_GLOB"]))
        self.assertFalse(fnmatch.fnmatch("iPhone_4.7_P3_15.8.8_19H422_Restore.ipsw", globs["IPSW_6S_1588_GLOB"]))
        self.assertTrue(fnmatch.fnmatch("iPhone_5.5_15.8.8_19H422_Restore.ipsw", globs["IPSW_6SP_1588_GLOB"]))
        self.assertFalse(fnmatch.fnmatch("iPhone_5.5_P3_15.8.8_19H422_Restore.ipsw", globs["IPSW_6SP_1588_GLOB"]))
        ap_src = (ROOT / "targets/d111_ios18/tools/a10_pipeline.py").read_text(encoding="utf-8")
        self.assertGreaterEqual(ap_src.count("_run_a10_boot_with_stale_recovery("), 4)


class TestSyntaxChecks(unittest.TestCase):
    def test_all_python_scripts_compile(self):
        py_files = sorted(
            list((ROOT / "scripts").glob("*.py"))
            + list((ROOT / "targets/d111_ios18/tools").glob("*.py"))
        )
        self.assertGreater(len(py_files), 5)
        for p in py_files:
            py_compile.compile(str(p), doraise=True)

    def test_all_shell_scripts_parse(self):
        sh_files = sorted(
            [ROOT / "yigitzra1n.sh"]
            + list((ROOT / "scripts").glob("*.sh"))
            + list((ROOT / "gui/macos").glob("*.sh"))
            + list((ROOT / "gui/linux").glob("*.sh"))
        )
        for p in sh_files:
            if not p.is_file():
                continue
            r = subprocess.run(["bash", "-n", str(p)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"bash -n failed on {p}: {r.stderr}")


if __name__ == "__main__":
    unittest.main()
