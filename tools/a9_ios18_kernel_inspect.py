#!/usr/bin/env python3
"""Read-only KernelCache IM4P/Mach-O inspector for the A9 iOS 18 study.

Reads selected KernelCache members from IPSW ZIP files, decompresses IM4P in
memory with pyimg4, and reports Mach-O header/load-command metadata. It never
patches, re-signs, extracts to disk, flashes, or boots firmware.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import plistlib
import struct
import sys
import zipfile
from pathlib import Path
from typing import Any

MH_MAGIC_64 = 0xFEEDFACF
LC_SEGMENT_64 = 0x19
LC_UUID = 0x1B
LC_VERSION_MIN_IPHONEOS = 0x25
LC_BUILD_VERSION = 0x32
CPU_TYPE_ARM64 = 0x0100000C


def as_int(value: Any) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, bytes):
        return int.from_bytes(value, "little", signed=False)
    if isinstance(value, str):
        try:
            return int(value, 0)
        except ValueError:
            return None
    return None


def identity_fields(identity: dict[str, Any]) -> dict[str, Any]:
    info = identity.get("Info") or {}
    return {
        "device_class": info.get("DeviceClass") or identity.get("DeviceClass"),
        "chip_id": as_int(identity.get("ApChipID")),
        "board_id": as_int(identity.get("ApBoardID")),
    }


def select_identity(
    identities: list[dict[str, Any]], board: str, chip_id: int, board_id: int
) -> dict[str, Any]:
    matches = [
        item for item in identities
        if str(identity_fields(item)["device_class"] or "").casefold() == board.casefold()
        and identity_fields(item)["chip_id"] == chip_id
        and identity_fields(item)["board_id"] == board_id
    ]
    if not matches:
        available = [identity_fields(item) for item in identities]
        raise ValueError(
            f"No identity for {board} CPID={chip_id:#x} BDID={board_id:#x}; "
            f"available={available}"
        )
    return max(
        matches,
        key=lambda item: bool(
            (((item.get("Manifest") or {}).get("KernelCache") or {}).get("Info") or {}).get("Path")
        ),
    )


def version_string(value: int) -> str:
    return f"{value >> 16}.{(value >> 8) & 0xff}.{value & 0xff}"


def parse_macho64(data: bytes) -> dict[str, Any]:
    """Parse a thin Mach-O or select the ARM64 slice from a FAT container."""
    fat_architectures: list[dict[str, Any]] = []
    selected_slice: dict[str, Any] | None = None
    container_format = "thin_macho64"
    fat_magic = data[:4] if len(data) >= 4 else b""
    fat_formats = {
        bytes.fromhex("cafebabe"): (">", False, "fat_macho"),
        bytes.fromhex("bebafeca"): ("<", False, "fat_macho"),
        bytes.fromhex("cafebabf"): (">", True, "fat_macho64"),
        bytes.fromhex("bfbafeca"): ("<", True, "fat_macho64"),
    }
    if fat_magic in fat_formats:
        endian, is_64, container_format = fat_formats[fat_magic]
        if len(data) < 8:
            raise ValueError("Fat Mach-O payload is shorter than its header")
        count = struct.unpack_from(endian + "I", data, 4)[0]
        entry_size = 32 if is_64 else 20
        table_end = 8 + count * entry_size
        if count == 0 or table_end > len(data):
            raise ValueError(f"Invalid Fat Mach-O architecture table: count={count}")
        for index in range(count):
            entry = 8 + index * entry_size
            if is_64:
                cpu, subtype, slice_offset, slice_size, align, reserved_arch = struct.unpack_from(endian + "iiQQII", data, entry)
            else:
                cpu, subtype, slice_offset, slice_size, align = struct.unpack_from(endian + "iiIII", data, entry)
                reserved_arch = None
            if slice_offset < table_end or slice_size < 32 or slice_offset + slice_size > len(data):
                raise ValueError(f"Invalid Fat Mach-O slice #{index}")
            fat_architectures.append({
                "index": index, "cputype": cpu,
                "cputype_hex": f"0x{cpu & 0xffffffff:08x}",
                "cpusubtype": subtype, "offset": slice_offset,
                "size": slice_size, "align": align, "reserved": reserved_arch,
                "is_arm64": cpu == CPU_TYPE_ARM64,
            })
        arm64_slices = [item for item in fat_architectures if item["is_arm64"]]
        if not arm64_slices:
            raise ValueError("Fat Mach-O contains no ARM64 slice")
        selected = arm64_slices[0]
        selected_slice = {
            "index": selected["index"], "offset": selected["offset"],
            "size": selected["size"], "cputype_hex": selected["cputype_hex"],
            "cpusubtype": selected["cpusubtype"],
        }
        data = data[selected["offset"]:selected["offset"] + selected["size"]]
    if len(data) < 32:
        raise ValueError(f"Kernel payload too short for Mach-O 64 header: {len(data)} bytes")
    magic = struct.unpack_from("<I", data, 0)[0]
    if magic != MH_MAGIC_64:
        raise ValueError(f"Expected Mach-O 64 magic 0xfeedfacf in ARM64 slice, got 0x{magic:08x}")

    magic, cputype, cpusubtype, filetype, ncmds, sizeofcmds, flags, reserved = (
        struct.unpack_from("<IiiIIIII", data, 0)
    )
    command_end = 32 + sizeofcmds
    if command_end > len(data):
        raise ValueError("Mach-O load-command region exceeds payload")

    uuid = None
    build_version = None
    legacy_version = None
    segments: list[dict[str, Any]] = []
    counts: dict[str, int] = {}
    offset = 32

    for index in range(ncmds):
        if offset + 8 > command_end:
            raise ValueError(f"Truncated load command #{index}")
        cmd, cmdsize = struct.unpack_from("<II", data, offset)
        if cmdsize < 8 or offset + cmdsize > command_end:
            raise ValueError(f"Invalid load command #{index}: cmdsize={cmdsize}")
        key = f"0x{cmd:08x}"
        counts[key] = counts.get(key, 0) + 1

        if cmd == LC_UUID:
            if cmdsize < 24:
                raise ValueError("LC_UUID is shorter than 24 bytes")
            raw_uuid = data[offset + 8:offset + 24].hex()
            uuid = "-".join((
                raw_uuid[:8], raw_uuid[8:12], raw_uuid[12:16],
                raw_uuid[16:20], raw_uuid[20:32],
            ))
        elif cmd == LC_BUILD_VERSION:
            if cmdsize < 24:
                raise ValueError("LC_BUILD_VERSION is shorter than 24 bytes")
            _, _, platform, minos, sdk, ntools = struct.unpack_from("<IIIIII", data, offset)
            build_version = {
                "platform_id": platform,
                "minos": version_string(minos),
                "sdk": version_string(sdk),
                "tool_count": ntools,
            }
        elif cmd == LC_VERSION_MIN_IPHONEOS:
            if cmdsize < 16:
                raise ValueError("LC_VERSION_MIN_IPHONEOS is shorter than 16 bytes")
            _, _, minos, sdk = struct.unpack_from("<IIII", data, offset)
            legacy_version = {"minos": version_string(minos), "sdk": version_string(sdk)}
        elif cmd == LC_SEGMENT_64:
            if cmdsize < 72:
                raise ValueError("LC_SEGMENT_64 is shorter than 72 bytes")
            (_, _, raw_name, vmaddr, vmsize, fileoff, filesize,
             maxprot, initprot, nsects, seg_flags) = struct.unpack_from(
                "<II16sQQQQiiII", data, offset
            )
            segments.append({
                "name": raw_name.split(b"\0", 1)[0].decode("ascii", errors="replace"),
                "vmaddr": vmaddr,
                "vmsize": vmsize,
                "fileoff": fileoff,
                "filesize": filesize,
                "nsects": nsects,
                "maxprot": maxprot,
                "initprot": initprot,
                "flags": seg_flags,
            })
        offset += cmdsize

    if offset != command_end:
        raise ValueError("Load commands did not consume the declared sizeofcmds")

    prelink = next((segment for segment in segments if segment["name"] == "__PRELINK_INFO"), None)
    return {
        "magic": f"0x{magic:08x}",
        "cputype": cputype,
        "cputype_hex": f"0x{cputype & 0xffffffff:08x}",
        "is_arm64": cputype == CPU_TYPE_ARM64,
        "cpusubtype": cpusubtype,
        "filetype": filetype,
        "ncmds": ncmds,
        "sizeofcmds": sizeofcmds,
        "flags": f"0x{flags:08x}",
        "reserved": reserved,
        "uuid": uuid,
        "build_version": build_version,
        "legacy_min_iphoneos": legacy_version,
        "load_command_counts": counts,
        "segments": segments,
        "prelink_info_segment": prelink,
        "payload_size_bytes": len(data),
        "fat_architectures": fat_architectures,
        "container_format": container_format,
        "selected_slice": selected_slice,
    }



def _load_prelink_plist(blob: bytes) -> tuple[Any | None, str | None]:
    """Decode standard and Apple's extended XML/binary plist data.

    Apple may emit XML plist nodes with ID/IDREF attributes and hexadecimal
    integers in __PRELINK_INFO. Resolve references before handing the document
    to plistlib, which only understands the standard plist XML vocabulary.
    """
    import re
    import xml.etree.ElementTree as ET

    candidates: list[tuple[bytes, str]] = []
    stripped = blob.lstrip(b"\\0 \\t\\r\\n")

    # Apple's prelink section is commonly a bare <dict>, not a <plist>.
    dict_start = stripped.find(b"<dict>")
    if dict_start >= 0:
        dict_end = stripped.rfind(b"</dict>")
        if dict_end >= dict_start:
            bare_dict = stripped[dict_start:dict_end + len(b"</dict>")]
            candidates.append((
                b"<plist version='1.0'>" + bare_dict + b"</plist>",
                "apple-xml-idref",
            ))

    xml_start = stripped.find(b"<?xml")
    plist_start = stripped.find(b"<plist")
    if xml_start >= 0:
        xml_end = stripped.rfind(b"</plist>")
        if xml_end >= xml_start:
            candidates.append((
                stripped[xml_start:xml_end + len(b"</plist>")], "xml"
            ))
    elif plist_start >= 0:
        xml_end = stripped.rfind(b"</plist>")
        if xml_end >= plist_start:
            candidates.append((
                stripped[plist_start:xml_end + len(b"</plist>")], "xml"
            ))

    binary_start = blob.find(b"bplist00")
    if binary_start >= 0:
        candidates.append((blob[binary_start:].rstrip(b"\\0"), "binary"))

    for candidate, kind in candidates:
        if kind != "apple-xml-idref":
            try:
                return plistlib.loads(candidate), kind
            except Exception:
                continue

        try:
            root = ET.fromstring(candidate)
            id_map: dict[str, ET.Element] = {}
            for element in root.iter():
                element_id = element.attrib.get("ID")
                if element_id is not None:
                    if element_id in id_map:
                        raise ValueError(f"duplicate Apple plist ID {element_id!r}")
                    id_map[element_id] = element

            # Resolve references recursively, including forward and chained
            # references. Keep the source tree immutable and reject cycles.
            def clone_resolved(
                element: ET.Element, resolving: frozenset[str] = frozenset()
            ) -> ET.Element:
                ref = element.attrib.get("IDREF")
                if ref is not None:
                    if ref in resolving:
                        raise ValueError(f"cyclic Apple plist IDREF {ref!r}")
                    target = id_map.get(ref)
                    if target is None:
                        raise ValueError(f"unresolved Apple plist IDREF {ref!r}")
                    return clone_resolved(target, resolving | {ref})

                clone = ET.Element(element.tag)
                clone.text = element.text
                clone.tail = element.tail
                for child in list(element):
                    clone.append(clone_resolved(child, resolving))
                return clone

            normalized_root = clone_resolved(root)

            # plistlib requires decimal integer text, not Apple's 0x... form.
            for element in normalized_root.iter("integer"):
                if element.text:
                    value = element.text.strip()
                    if re.fullmatch(r"0[xX][0-9a-fA-F]+", value):
                        element.text = str(int(value, 16))

            normalized = ET.tostring(normalized_root, encoding="utf-8")
            return plistlib.loads(normalized), "apple-xml-idref"
        except Exception:
            continue

    return None, None

def _walk_dicts(value: Any):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_dicts(child)


def summarize_prelink(payload: bytes, macho: dict[str, Any]) -> dict[str, Any]:
    """Extract and summarize the prelinked-kext plist without writing files."""
    segment = macho.get("prelink_info_segment")
    if not segment:
        return {"present": False, "reason": "__PRELINK_INFO segment not found"}
    slice_offset = (macho.get("selected_slice") or {}).get("offset", 0)
    fileoff = int(segment.get("fileoff", 0))
    filesize = int(segment.get("filesize", 0))
    start = slice_offset + fileoff
    end = start + filesize
    if filesize <= 0 or start < 0 or end > len(payload):
        return {
            "present": True, "parsed": False,
            "reason": "segment range is empty or outside decompressed payload",
            "slice_offset": slice_offset, "fileoff": fileoff,
            "filesize": filesize, "payload_size": len(payload),
        }
    raw = payload[start:end]
    parsed, plist_format = _load_prelink_plist(raw)
    if parsed is None:
        return {
            "present": True, "parsed": False,
            "reason": "could not decode plist from __PRELINK_INFO",
            "segment_sha256": hashlib.sha256(raw).hexdigest(),
            "segment_size_bytes": len(raw),
            "first_32_bytes_hex": raw[:32].hex(),
        }
    kexts: dict[str, dict[str, Any]] = {}
    for item in _walk_dicts(parsed):
        bundle_id = item.get("CFBundleIdentifier")
        if not isinstance(bundle_id, str) or not bundle_id:
            continue
        entry = {
            "bundle_id": bundle_id,
            "name": item.get("CFBundleName") or item.get("CFBundleDisplayName"),
            "version": item.get("CFBundleVersion"),
            "short_version": item.get("CFBundleShortVersionString"),
            "prelink_bundle_path": item.get("_PrelinkBundlePath"),
            "executable_path": item.get("CFBundleExecutable"),
            "libraries": item.get("OSBundleLibraries") if isinstance(item.get("OSBundleLibraries"), dict) else {},
        }
        old = kexts.get(bundle_id)
        if old is None or sum(v is not None for v in entry.values()) > sum(v is not None for v in old.values()):
            kexts[bundle_id] = entry
    ordered = [kexts[key] for key in sorted(kexts)]
    return {
        "present": True, "parsed": True, "plist_format": plist_format,
        "top_level_type": type(parsed).__name__,
        "top_level_keys": sorted(parsed.keys()) if isinstance(parsed, dict) else [],
        "segment_size_bytes": len(raw),
        "segment_sha256": hashlib.sha256(raw).hexdigest(),
        "kext_count": len(ordered), "kexts": ordered,
    }


def inspect_ipsw(path: Path, board: str, chip_id: int, board_id: int) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(path)
    try:
        archive = zipfile.ZipFile(path, "r")
    except zipfile.BadZipFile as exc:
        raise ValueError(f"Invalid IPSW archive: {path}") from exc

    with archive:
        manifest = plistlib.loads(archive.read("BuildManifest.plist"))
        identities = manifest.get("BuildIdentities")
        if not isinstance(identities, list):
            raise ValueError(f"{path.name}: BuildIdentities missing")
        identity = select_identity(
            [item for item in identities if isinstance(item, dict)],
            board, chip_id, board_id,
        )
        fields = identity_fields(identity)
        entry = (identity.get("Manifest") or {}).get("KernelCache") or {}
        member = ((entry.get("Info") or {}).get("Path"))
        if not member:
            raise ValueError(f"{path.name}: selected identity has no KernelCache path")
        try:
            packed = archive.read(member)
        except KeyError as exc:
            raise ValueError(f"{path.name}: KernelCache member not found: {member}") from exc

    try:
        import pyimg4
    except ImportError as exc:
        raise RuntimeError("pyimg4 is required; install the project's Python requirements") from exc

    im4p = pyimg4.IM4P(packed)
    fourcc = im4p.fourcc
    description = im4p.description
    extra = im4p.payload.extra
    im4p.payload.decompress()
    payload = bytes(im4p.payload.data)

    macho = parse_macho64(payload)
    prelink = summarize_prelink(payload, macho)

    return {
        "file": path.name,
        "product_version": manifest.get("ProductVersion"),
        "product_build": manifest.get("ProductBuildVersion"),
        "selected_identity": fields,
        "kernelcache_member": member,
        "im4p_fourcc": fourcc,
        "im4p_description": description,
        "im4p_container_size_bytes": len(packed),
        "im4p_container_sha256": hashlib.sha256(packed).hexdigest(),
        "kpp_extra_size_bytes": len(extra) if extra else 0,
        "kpp_extra_sha256": hashlib.sha256(extra).hexdigest() if extra else None,
        "decompressed_kernel_sha256": hashlib.sha256(payload).hexdigest(),
        "macho": macho,
        "prelink_info": prelink,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n71-15", required=True, type=Path, help="iPhone 6s 15.8.8 IPSW")
    parser.add_argument("--j71-16", required=True, type=Path, help="iPad 5 16.7.16 IPSW")
    parser.add_argument("--j171-18", required=True, type=Path, help="iPad 7 18.7.12 IPSW")
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args()

    cases = (
        ("n71_ios15", args.n71_15, "n71ap", 0x8000, 0x04),
        ("j71_a9_ios16", args.j71_16, "j71sap", 0x8000, 0x10),
        ("j171_a10_ios18", args.j171_18, "j171ap", 0x8010, 0x1C),
    )
    try:
        report = {
            name: inspect_ipsw(path, board, chip, bdid)
            for name, path, board, chip, bdid in cases
        }
    except Exception as exc:
        print(f"[ERROR] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    rendered = json.dumps(report, indent=2, sort_keys=True)
    print(rendered)
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(rendered + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
