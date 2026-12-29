#!/usr/bin/env python3
"""Read-only inventory and hash comparison for an A9 baseline and iOS 18 donor IPSW.

No firmware files are extracted to disk or modified. The tool reads selected
BuildIdentity metadata and streams hashes for boot/kernel/SEP components.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import plistlib
import sys
import zipfile
from pathlib import Path
from typing import Any

DEFAULT_COMPONENTS = (
    "KernelCache",
    "RestoreKernelCache",
    "DeviceTree",
    "RestoreDeviceTree",
    "SEP",
    "RestoreSEP",
    "LLB",
    "iBSS",
    "iBEC",
    "BasebandFirmware",
    "RestoreRamDisk",
)


def number(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, bytes):
        return int.from_bytes(value, "little", signed=False)
    if isinstance(value, str):
        raw = value.strip()
        try:
            return int(raw, 0)
        except ValueError:
            try:
                return int(raw, 10)
            except ValueError:
                return None
    return None


def identity_fields(identity: dict[str, Any]) -> dict[str, Any]:
    info = identity.get("Info") or {}
    return {
        "device_class": info.get("DeviceClass") or identity.get("DeviceClass"),
        "product_type": info.get("ProductType") or identity.get("ProductType"),
        "chip_id": number(identity.get("ApChipID")),
        "board_id": number(identity.get("ApBoardID")),
        "variant": info.get("BuildIdentityVariant"),
    }


def component_paths(identity: dict[str, Any]) -> dict[str, str | None]:
    manifest = identity.get("Manifest") or {}
    result: dict[str, str | None] = {}
    if isinstance(manifest, dict):
        for name, entry in manifest.items():
            if not isinstance(entry, dict):
                continue
            info = entry.get("Info") or {}
            path = info.get("Path") if isinstance(info, dict) else None
            result[str(name)] = str(path) if path else None
    return result


def choose_identity(
    identities: list[dict[str, Any]],
    board: str,
    chip_id: int,
    board_id: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    matches = []
    for identity in identities:
        fields = identity_fields(identity)
        if (
            str(fields["device_class"] or "").casefold() == board.casefold()
            and fields["chip_id"] == chip_id
            and fields["board_id"] == board_id
        ):
            matches.append(identity)
    if not matches:
        found = [identity_fields(x) for x in identities]
        raise ValueError(
            f"No BuildIdentity matches board={board}, CPID={chip_id:#x}, "
            f"BDID={board_id:#x}. Available identities: {found}"
        )
    # Some IPSWs contain multiple restore variants for one board. Prefer the
    # identity with the largest set of useful component paths.
    selected = max(
        matches,
        key=lambda item: sum(bool(component_paths(item).get(k)) for k in DEFAULT_COMPONENTS),
    )
    return selected, matches


def hash_member(archive: zipfile.ZipFile, member: str) -> dict[str, Any]:
    try:
        info = archive.getinfo(member)
    except KeyError:
        return {"path": member, "present_in_archive": False}
    digest = hashlib.sha256()
    with archive.open(info, "r") as stream:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return {
        "path": member,
        "present_in_archive": True,
        "size_bytes": info.file_size,
        "sha256": digest.hexdigest(),
    }


def inventory_ipsw(
    path: Path,
    *,
    board: str,
    chip_id: int,
    board_id: int,
    components: tuple[str, ...] = DEFAULT_COMPONENTS,
) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"IPSW not found: {path}")
    try:
        archive = zipfile.ZipFile(path, "r")
    except zipfile.BadZipFile as exc:
        raise ValueError(f"Not a valid IPSW/ZIP archive: {path}") from exc

    with archive:
        try:
            manifest_raw = archive.read("BuildManifest.plist")
        except KeyError as exc:
            raise ValueError(f"{path.name} is missing BuildManifest.plist") from exc
        manifest = plistlib.loads(manifest_raw)
        if not isinstance(manifest, dict):
            raise ValueError(f"{path.name}: BuildManifest root is not a dictionary")

        identities = manifest.get("BuildIdentities")
        if not isinstance(identities, list):
            raise ValueError(f"{path.name}: BuildIdentities is missing")

        usable = [x for x in identities if isinstance(x, dict)]
        selected, matches = choose_identity(usable, board, chip_id, board_id)
        fields = identity_fields(selected)
        paths = component_paths(selected)

        records: dict[str, Any] = {}
        hashed_by_path: dict[str, dict[str, Any]] = {}
        for component in components:
            member = paths.get(component)
            if not member:
                records[component] = {"present_in_manifest": False}
                continue
            if member not in hashed_by_path:
                hashed_by_path[member] = hash_member(archive, member)
            records[component] = {
                "present_in_manifest": True,
                **hashed_by_path[member],
            }

        return {
            "file": path.name,
            "file_size_bytes": path.stat().st_size,
            "product_version": manifest.get("ProductVersion"),
            "product_build": manifest.get("ProductBuildVersion"),
            "selected_identity": fields,
            "matching_identity_count": len(matches),
            "component_count": len(records),
            "components": records,
        }


def compare_ipsws(
    baseline: Path,
    donor: Path,
    *,
    baseline_board: str,
    baseline_chip_id: int,
    baseline_board_id: int,
    donor_board: str,
    donor_chip_id: int,
    donor_board_id: int,
    components: tuple[str, ...] = DEFAULT_COMPONENTS,
) -> dict[str, Any]:
    base = inventory_ipsw(
        baseline,
        board=baseline_board,
        chip_id=baseline_chip_id,
        board_id=baseline_board_id,
        components=components,
    )
    source = inventory_ipsw(
        donor,
        board=donor_board,
        chip_id=donor_chip_id,
        board_id=donor_board_id,
        components=components,
    )
    comparisons = {}
    for component in components:
        left = base["components"][component]
        right = source["components"][component]
        left_hash = left.get("sha256")
        right_hash = right.get("sha256")
        comparisons[component] = {
            "baseline_present": bool(left_hash),
            "donor_present": bool(right_hash),
            "same_sha256": (
                left_hash == right_hash if left_hash and right_hash else None
            ),
            "baseline_size_bytes": left.get("size_bytes"),
            "donor_size_bytes": right.get("size_bytes"),
        }
    return {
        "mode": "read-only component inventory; not a compatibility verdict",
        "baseline": base,
        "donor": source,
        "component_comparison": comparisons,
        "warning": (
            "Matching or differing hashes/sizes do not prove binary compatibility. "
            "Kernel, DeviceTree, SEP, boot-chain, baseband and drivers require "
            "independent reverse-engineering and validation on recoverable hardware."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, type=Path, help="A9 baseline IPSW")
    parser.add_argument("--donor", required=True, type=Path, help="iOS 18 donor IPSW")
    parser.add_argument("--baseline-board", default="n71ap")
    parser.add_argument("--baseline-chip-id", type=lambda x: int(x, 0), default=0x8000)
    parser.add_argument("--baseline-board-id", type=lambda x: int(x, 0), default=0x04)
    parser.add_argument("--donor-board", default="j171ap")
    parser.add_argument("--donor-chip-id", type=lambda x: int(x, 0), default=0x8010)
    parser.add_argument("--donor-board-id", type=lambda x: int(x, 0), default=0x1C)
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args()

    try:
        report = compare_ipsws(
            args.baseline,
            args.donor,
            baseline_board=args.baseline_board,
            baseline_chip_id=args.baseline_chip_id,
            baseline_board_id=args.baseline_board_id,
            donor_board=args.donor_board,
            donor_chip_id=args.donor_chip_id,
            donor_board_id=args.donor_board_id,
        )
    except (OSError, ValueError, zipfile.BadZipFile, plistlib.InvalidFileException) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    rendered = json.dumps(report, indent=2, sort_keys=True)
    print(rendered)
    if args.json_out:
        args.json_out.write_text(rendered + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
