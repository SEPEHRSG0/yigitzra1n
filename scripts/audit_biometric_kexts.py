#!/usr/bin/env python3
"""Read-only comparison of native iPhone 6s iOS 15.8.8 and iPad 5 iOS 16.7.16 biometric/SEP components.

This inventories prelinked kext metadata, kernel string indicators, and opaque SEP
container hashes. It never decrypts, patches, signs, restores, or flashes firmware.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

DRIVER_TERMS = (
    "AppleMesa", "AppleBiometric", "BiometricSensor",
    "AppleSEPGenericTransfer", "AppleCredentialManager",
)
KERNEL_TERMS = (
    b"AppleMesaSEPDriver", b"AppleBiometricSensor",
    b"AppleSEPGenericTransfer", b"AppleCredentialManager",
    b"MesaSEPDriver", b"BiometricSensor",
)

def read_member(ipsw: Path, member: str) -> bytes:
    try:
        with zipfile.ZipFile(ipsw) as zf:
            return zf.read(member)
    except (OSError, KeyError, zipfile.BadZipFile) as exc:
        raise RuntimeError(f"{ipsw.name}: cannot read {member}: {exc}") from exc

def decode_im4p(raw: bytes, fourcc: str, label: str) -> bytes:
    try:
        import pyimg4
    except ImportError as exc:
        raise RuntimeError("pyimg4 missing; use the project's pinned Python environment") from exc
    image = pyimg4.IM4P(raw)
    if image.fourcc != fourcc:
        raise RuntimeError(f"{label}: expected {fourcc}, got {image.fourcc}")
    image.payload.decompress()
    return bytes(image.payload.data)

def parse_prelink_xml(raw: bytes):
    root = ET.fromstring(raw.decode("utf-8"))
    ids = {}
    def decode(node):
        ref = node.attrib.get("IDREF")
        if ref is not None:
            if ref not in ids:
                raise ValueError(f"unresolved IOCF IDREF {ref}")
            return ids[ref]
        children = list(node)
        tag = node.tag
        if tag == "dict":
            if len(children) % 2:
                raise ValueError("odd IOCF dictionary child count")
            value = {children[i].text or "": decode(children[i + 1])
                     for i in range(0, len(children), 2)}
        elif tag == "array":
            value = [decode(child) for child in children]
        elif tag == "string":
            value = node.text or ""
        elif tag == "integer":
            value = int((node.text or "0").strip(), 0)
        elif tag == "true":
            value = True
        elif tag == "false":
            value = False
        elif tag == "data":
            value = (node.text or "").strip()
        elif tag == "real":
            value = float(node.text or "0")
        else:
            raise ValueError(f"unsupported IOCF element {tag}")
        if "ID" in node.attrib:
            ids[node.attrib["ID"]] = value
        return value
    value = decode(root)
    if not isinstance(value, dict):
        raise ValueError("IOCF prelink root is not a dictionary")
    return value

def parse_segments(data: bytes):
    if len(data) < 32:
        raise ValueError("truncated Mach-O header")
    magic, _cpu, _sub, _ft, ncmds, sizeofcmds, _flags, _reserved = \
        __import__("struct").unpack_from("<8I", data, 0)
    if magic != 0xFEEDFACF or ncmds > 4096 or 32 + sizeofcmds > len(data):
        raise ValueError("invalid arm64 Mach-O or load-command bounds")
    import struct
    segments = []
    off = 32
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<2I", data, off)
        if cmdsize < 8 or off + cmdsize > 32 + sizeofcmds:
            raise ValueError("invalid Mach-O load command size")
        if cmd == 0x19:
            if cmdsize < 72:
                raise ValueError("truncated LC_SEGMENT_64")
            name = data[off + 8:off + 24].split(b"\0", 1)[0].decode("latin1")
            vmaddr, vmsize, fileoff, filesize, _mp, _ip, nsects, _sf = \
                struct.unpack_from("<4Q4I", data, off + 24)
            if nsects > (cmdsize - 72) // 80:
                raise ValueError("invalid section count")
            sections = []
            so = off + 72
            for _s in range(nsects):
                sectname = data[so:so+16].split(b"\0", 1)[0].decode("latin1")
                secseg = data[so+16:so+32].split(b"\0", 1)[0].decode("latin1")
                addr, size = struct.unpack_from("<2Q", data, so + 32)
                sec_off = struct.unpack_from("<I", data, so + 48)[0]
                sections.append({"name": sectname, "segment": secseg,
                                 "addr": addr, "size": size, "offset": sec_off})
                so += 80
            segments.append({"name": name, "vmaddr": vmaddr, "vmsize": vmsize,
                             "fileoff": fileoff, "filesize": filesize,
                             "sections": sections})
        off += cmdsize
    if off != 32 + sizeofcmds:
        raise ValueError("Mach-O load-command size mismatch")
    return segments

def prelink_info(kernel: bytes):
    for seg in parse_segments(kernel):
        if seg["name"] != "__PRELINK_INFO":
            continue
        if not seg["sections"]:
            raise ValueError("__PRELINK_INFO has no section")
        sec = seg["sections"][0]
        start, size = sec["offset"], sec["size"]
        if start > len(kernel) or size > len(kernel) - start:
            raise ValueError("__PRELINK_INFO section outside kernelcache")
        raw = kernel[start:start+size]
        nul = raw.find(b"\0")
        if nul >= 0:
            raw = raw[:nul]
        return parse_prelink_xml(raw)
    raise ValueError("__PRELINK_INFO segment not found")

def inventory(ipsw: Path, kernel_member: str, sep_members: dict[str, tuple[str, str]], role: str):
    kernel_raw = read_member(ipsw, kernel_member)
    kernel = decode_im4p(kernel_raw, "krnl", f"{role} kernel")
    pl = prelink_info(kernel)
    records = {}
    for item in pl.get("_PrelinkInfoDictionary", []):
        bid = str(item.get("CFBundleIdentifier", ""))
        name = str(item.get("CFBundleName", ""))
        if not any(term.lower() in (bid + " " + name).lower() for term in DRIVER_TERMS):
            continue
        records[bid or name or f"unnamed-{len(records)}"] = {
            "bundle_id": bid,
            "bundle_name": name,
            "version": item.get("CFBundleVersion"),
            "short_version": item.get("CFBundleShortVersionString"),
            "path": item.get("_PrelinkBundlePath"),
            "load_address": item.get("_PrelinkExecutableLoadAddr"),
            "executable_size": item.get("_PrelinkExecutableSize"),
            "dependencies": item.get("OSBundleLibraries", {}),
        }
    sep = {}
    for board, (member, label) in sep_members.items():
        raw = read_member(ipsw, member)
        sep[board] = {"member": member, "label": label,
                      "container_bytes": len(raw),
                      "sha256": hashlib.sha256(raw).hexdigest(),
                      "note": "opaque signed container; hash only, not decrypted"}
    return {
        "role": role, "ipsw": ipsw.name, "kernel_member": kernel_member,
        "kernel_bytes": len(kernel),
        "kernel_sha256": hashlib.sha256(kernel).hexdigest(),
        "kernel_string_hits": [s.decode("ascii") for s in KERNEL_TERMS if s in kernel],
        "biometric_kexts": records, "sep_firmware": sep,
    }

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ipsw-1588", required=True, type=Path,
                    help="stock 4.7-inch iPhone 6s iOS 15.8.8 IPSW")
    ap.add_argument("--ipsw-ipad5", required=True, type=Path,
                    help="iPad 5 iOS 16.7.16 donor IPSW")
    ap.add_argument("--out", type=Path, default=Path("build/touchid-biometric-audit.json"))
    args = ap.parse_args()
    try:
        native = inventory(args.ipsw_1588, "kernelcache.release.n71", {
            "N71AP_Samsung_A9": ("Firmware/all_flash/sep-firmware.n71.RELEASE.im4p",
                                  "device-matched iPhone 6s Samsung A9 SEP 15.8.8"),
            "N71mAP_TSMC_A9": ("Firmware/all_flash/sep-firmware.n71m.RELEASE.im4p",
                                "device-matched iPhone 6s TSMC A9 SEP 15.8.8"),
        }, "native iPhone 6s iOS 15.8.8")
        donor = inventory(args.ipsw_ipad5, "kernelcache.release.ipad6f", {
            "N71AP_Samsung_A9": ("Firmware/all_flash/sep-firmware.j72s.RELEASE.im4p",
                                  "current iPad 5 J72S SEP donor staged for N71AP"),
            "N71mAP_TSMC_A9": ("Firmware/all_flash/sep-firmware.j72t.RELEASE.im4p",
                                "current iPad 5 J72T SEP donor staged for N71mAP"),
        }, "current iPad 5 iOS 16.7.16 kernel/SEP donor")
        ids = sorted(set(native["biometric_kexts"]) | set(donor["biometric_kexts"]))
        compare = {}
        for bid in ids:
            n, d = native["biometric_kexts"].get(bid), donor["biometric_kexts"].get(bid)
            compare[bid] = {
                "present_native_6s_15_8_8": n is not None,
                "present_ipad5_donor_16_7_16": d is not None,
                "native_version": n.get("version") if n else None,
                "donor_version": d.get("version") if d else None,
                "native_dependencies": n.get("dependencies", {}) if n else {},
                "donor_dependencies": d.get("dependencies", {}) if d else {},
            }
        report = {
            "target": {"product_type": "iPhone8,1", "regulatory_model": "A1633",
                       "board": "not inferred from A1633; both N71 variants included"},
            "native_iphone6s": native, "current_ipad5_donor": donor,
            "biometric_kext_comparison": compare,
            "interpretation": [
                "This is read-only provenance and prelink metadata inventory.",
                "Presence/version/dependency differences are leads, not proof of ABI compatibility.",
                "SEP hashes identify the opaque containers; they do not prove SEP protocol compatibility.",
                "Do not replace kernel or SEP components based on this report alone.",
            ],
        }
        rendered = json.dumps(report, indent=2, sort_keys=True)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered + "\n", encoding="utf-8")
        print(rendered)
        print(f"\n[+] Saved report: {args.out}")
        return 0
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
