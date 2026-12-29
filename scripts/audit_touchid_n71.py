#!/usr/bin/env python3
"""Read-only static audit of N71 kernelcache and DeviceTree Touch ID indicators.

This tool does not patch, sign, flash, or modify firmware. String presence is
only an inventory signal; it cannot establish functional Touch ID support.
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path

try:
    import pyimg4
except ImportError as exc:  # pragma: no cover - environment-specific
    raise SystemExit("pyimg4 is required (install the project's pinned dependencies)") from exc


INTERESTING_STRINGS = (
    b"AppleMesa",
    b"Mesa",
    b"AppleBiometric",
    b"Biometric",
    b"AppleSEPManager",
    b"AppleSEPKeyStore",
    b"AppleCredentialManager",
    b"sepfw",
    b"function-mesa_pwr",
    b"function-mesa_pwr1v8",
)


def unpack_im4p(path: Path, expected_fourcc: str) -> bytes:
    try:
        im = pyimg4.IM4P(path.read_bytes())
        if im.fourcc != expected_fourcc:
            raise ValueError(f"{path}: expected {expected_fourcc!r}, got {im.fourcc!r}")
        im.payload.decompress()
        return bytes(im.payload.data)
    except Exception as exc:
        raise RuntimeError(f"Could not decode {path}: {exc}") from exc


def parse_dt_node(data: bytes, offset: int = 0, prefix: str = ""):
    if offset + 8 > len(data):
        raise ValueError(f"truncated DeviceTree node header at 0x{offset:x}")
    n_props, n_children = struct.unpack_from("<II", data, offset)
    offset += 8
    props: dict[str, bytes] = {}
    for _ in range(n_props):
        if offset + 36 > len(data):
            raise ValueError(f"truncated DeviceTree property header at 0x{offset:x}")
        name = data[offset : offset + 32].split(b"\x00", 1)[0].decode("latin1")
        length_flags = struct.unpack_from("<I", data, offset + 32)[0]
        length = length_flags & 0x7FFFFFFF
        offset += 36
        if offset + length > len(data):
            raise ValueError(f"truncated DeviceTree property {name!r}")
        props[name] = data[offset : offset + length]
        offset = (offset + length + 3) & ~3
    name = props.get("name", b"").split(b"\x00", 1)[0].decode("latin1", errors="replace")
    path = f"{prefix}/{name}" if prefix else f"/{name}"
    nodes = {path: props}
    for _ in range(n_children):
        child_nodes, offset = parse_dt_node(data, offset, path)
        nodes.update(child_nodes)
    return nodes, offset


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kernelcache", required=True, type=Path, help="N71 kernelcache IM4P")
    ap.add_argument("--devicetree", required=True, type=Path, help="N71 DeviceTree IM4P")
    args = ap.parse_args()

    try:
        kernel = unpack_im4p(args.kernelcache, "krnl")
        dt_raw = unpack_im4p(args.devicetree, "dtre")
        nodes, end = parse_dt_node(dt_raw)
        if end != len(dt_raw):
            raise ValueError(f"DeviceTree has {len(dt_raw) - end} trailing bytes")

        mesa_path = "/device-tree/arm-io/spi3/mesa"
        mesa_props = nodes.get(mesa_path)
        kernel_hits = [s.decode("ascii") for s in INTERESTING_STRINGS if s in kernel]
        report = {
            "kernelcache": str(args.kernelcache),
            "devicetree": str(args.devicetree),
            "kernelcache_bytes": len(kernel),
            "devicetree_bytes": len(dt_raw),
            "kernel_string_indicators": kernel_hits,
            "mesa_node_present": mesa_props is not None,
            "mesa_power_properties": {
                key: (key in mesa_props) if mesa_props is not None else False
                for key in ("function-mesa_pwr", "function-mesa_pwr1v8")
            },
            "sep_node_present": "/device-tree/arm-io/sep" in nodes,
            "warning": (
                "Static indicators only. This report does not prove that the Mesa sensor, "
                "Apple biometric services, SEP protocol, enrollment, or authentication work."
            ),
        }
        print(json.dumps(report, indent=2))
        return 0
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
