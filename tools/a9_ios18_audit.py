#!/usr/bin/env python3
"""Read-only IPSW compatibility audit for the experimental N71 / iOS 18 port.

This tool does not modify firmware, build a restore image, communicate with a
phone, enter DFU, or install anything. It checks whether an IPSW contains a
native restore identity for the requested board and whether that identity has
basic firmware components required by the porting investigation.
"""
from __future__ import annotations

import argparse
import json
import plistlib
import sys
import zipfile
from pathlib import Path
from typing import Any, Iterable

DEFAULT_REQUIRED = ("KernelCache", "DeviceTree", "SEP")


def _number(value: Any) -> int | None:
    """Normalize plist integer/string/byte encodings used for chip and board IDs."""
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


def _identity_summary(identity: dict[str, Any]) -> dict[str, Any]:
    info = identity.get("Info") or {}
    manifest = identity.get("Manifest") or {}
    components: dict[str, str | None] = {}
    if isinstance(manifest, dict):
        for name, component in manifest.items():
            if isinstance(component, dict):
                component_info = component.get("Info") or {}
                path = component_info.get("Path") if isinstance(component_info, dict) else None
                components[str(name)] = str(path) if path else None
    return {
        "device_class": info.get("DeviceClass") or identity.get("DeviceClass"),
        "product_type": info.get("ProductType") or identity.get("ProductType"),
        "build_identity_variant": info.get("BuildIdentityVariant"),
        "chip_id": _number(identity.get("ApChipID")),
        "board_id": _number(identity.get("ApBoardID")),
        "components": components,
    }


def audit_manifest(
    manifest: dict[str, Any],
    *,
    target_board: str = "N71AP",
    target_product: str = "iPhone8,1",
    chip_id: int = 0x8000,
    board_id: int = 0x04,
    required_components: Iterable[str] = DEFAULT_REQUIRED,
) -> dict[str, Any]:
    identities = manifest.get("BuildIdentities")
    if not isinstance(identities, list):
        raise ValueError("BuildManifest.plist has no BuildIdentities array")

    summaries = [
        _identity_summary(item)
        for item in identities
        if isinstance(item, dict)
    ]
    board_candidates = [
        x for x in summaries
        if str(x["device_class"] or "").casefold() == target_board.casefold()
    ]
    exact_candidates = [
        x for x in board_candidates
        if x["chip_id"] == chip_id and x["board_id"] == board_id
        and (x["product_type"] in (None, target_product))
    ]
    required = tuple(required_components)
    component_candidates = [
        x for x in exact_candidates
        if all(x["components"].get(name) for name in required)
    ]

    return {
        "ipsw_product_version": manifest.get("ProductVersion"),
        "ipsw_build": manifest.get("ProductBuildVersion"),
        "target": {
            "device_class": target_board,
            "product_type": target_product,
            "chip_id": chip_id,
            "board_id": board_id,
        },
        "identity_count": len(summaries),
        "board_identity_count": len(board_candidates),
        "exact_hardware_identity_count": len(exact_candidates),
        "identity_with_required_components_count": len(component_candidates),
        "required_components": list(required),
        "native_identity_found": bool(exact_candidates),
        "required_components_found": bool(component_candidates),
        "native_restore_identity_ready": bool(component_candidates),
        "identities": summaries,
        "interpretation": (
            "A native N71 restore identity with the requested components exists. "
            "This is only a firmware-manifest preflight; it does not prove that a "
            "custom iOS 18 kernel, SEP, baseband, drivers, or boot chain works."
            if component_candidates else
            "No complete native N71 restore identity was found. This IPSW must not "
            "be treated as directly restorable on N71. A donor-based port would "
            "need separately implemented and validated A9-specific kernel, "
            "DeviceTree, boot-chain, SEP/baseband, and driver work."
        ),
    }


def audit_ipsw(path: Path, **kwargs: Any) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"IPSW not found: {path}")
    try:
        with zipfile.ZipFile(path) as archive:
            try:
                raw = archive.read("BuildManifest.plist")
            except KeyError as exc:
                raise ValueError("IPSW is missing BuildManifest.plist") from exc
    except zipfile.BadZipFile as exc:
        raise ValueError(f"Not a valid IPSW/ZIP archive: {path}") from exc

    try:
        manifest = plistlib.loads(raw)
    except Exception as exc:
        raise ValueError(f"Could not parse BuildManifest.plist: {exc}") from exc
    if not isinstance(manifest, dict):
        raise ValueError("BuildManifest.plist root is not a dictionary")
    return audit_manifest(manifest, **kwargs)


def _cli() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipsw", type=Path, help="Local IPSW file to inspect (read-only)")
    parser.add_argument("--board", default="N71AP", help="Target board (default: N71AP)")
    parser.add_argument("--product", default="iPhone8,1", help="Target product type")
    parser.add_argument("--chip-id", type=lambda x: int(x, 0), default=0x8000)
    parser.add_argument("--board-id", type=lambda x: int(x, 0), default=0x04)
    parser.add_argument("--json-out", type=Path, help="Optional path for a JSON report")
    args = parser.parse_args()

    try:
        report = audit_ipsw(
            args.ipsw,
            target_board=args.board,
            target_product=args.product,
            chip_id=args.chip_id,
            board_id=args.board_id,
        )
    except (OSError, ValueError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    rendered = json.dumps(report, indent=2, sort_keys=True)
    print(rendered)
    if args.json_out:
        args.json_out.write_text(rendered + "\n", encoding="utf-8")
    return 0 if report["native_restore_identity_ready"] else 3


if __name__ == "__main__":
    raise SystemExit(_cli())
