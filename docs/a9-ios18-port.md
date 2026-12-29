# A9 / N71 iOS 18 Port

Status: research scaffold only. This branch does **not** claim that iOS 18 boots on A9.

## Target under investigation

- Device: iPhone 6s, N71AP (Samsung A9)
- SoC family: A9 / S8000 or S8003
- Board ID: 0x04
- Product: iPhone8,1
- Existing supported target: `n71_ios16`, iOS 16.7.16 (20H392)
- Existing iOS 18 implementation: A10 targets (for example `d111_ios18`), iOS 18.7.12 (22H390)

## Important distinction

The current A10 iOS 18 pipeline is not an A9 implementation. Its kernel, DeviceTree, SEP, LLB, installer, boot handoff, and hardware overlays are built around A10/T8010 assumptions. Renaming a target or changing CPID/BDID values would produce a misleading and unsafe target definition.

No `n71_ios18` entry is added to `config/targets.json` until the A9-specific build and boot path exists and has passed validation.

## Porting work required

| Area | Existing A9 / iOS 16 path | iOS 18 / A10 reference | N71 / iOS 18 status |
|---|---|---|---|
| Firmware selection and manifests | A9 target metadata and fetch path | A10 22H390 assets | Not ported |
| Kernelcache and kernel patches | A9 patch/build scripts | `build_kernel_a10.py`, A10 patchfinder/bindings | Not ported |
| DeviceTree | A9 DeviceTree builder | `build_dt_a10.py` | Not ported |
| SEP and security firmware | A9 iOS 16 path | `build_sep_a10.py` | Not ported; compatibility unproven |
| LLB / boot chain | A9 boot-block and PongoOS path | `build_llb_a10.py`, `a10_boot.py` | Not ported |
| Installer and APFS layout | A9 installer flow | A10 installer daemon and APFS split | Not ported |
| Baseband and radio | A9/N71 modem patches | A10 Intel/Qualcomm relink paths | Not ported |
| Hardware support | N71-specific drivers and patches | A10 overlay and dylibs | Not ported |
| Linux host integration | Existing Linux host support | A10 Linux host helpers | Reuse only after dependency audit |
| GUI / CLI target routing | Existing target selection | A10 target routing | Not ported |

## Required validation gates

1. Confirm that the exact iOS 18 build contains usable firmware components for the N71 hardware; do not assume an A10 IPSW is interchangeable.
2. Establish A9-compatible kernel, DeviceTree, boot-chain, SEP, and baseband paths independently.
3. Add static format, architecture, board-ID, and firmware-manifest checks before any install action.
4. Build all artifacts reproducibly on Linux and verify signatures/manifests and image integrity.
5. Validate each stage on a recoverable test device before enabling the target in the GUI or CLI.
6. Verify cellular, Wi-Fi, Bluetooth, audio, cameras, sensors, power management, activation, and Touch ID separately. Existing README explicitly lists Touch ID as unsupported on the A9 iOS 16 target; do not imply that an iOS 18 port fixes it automatically.

## Current outcome

This commit records the port boundary and prevents an A10-only pipeline from being exposed as an A9 feature. It is not a working iOS 18 installer, and no physical-device boot test has been performed.


## Read-only A9 / iOS 18 firmware preflight

The experimental branch includes `tools/a9_ios18_audit.py`. It reads a local IPSW's
`BuildManifest.plist` and checks for an exact N71AP / iPhone8,1 identity, CPID
`0x8000`, BDID `0x04`, and the presence of KernelCache, DeviceTree, and SEP
component entries.

Run it on Linux:

```bash
python3 tools/a9_ios18_audit.py /path/to/firmware.ipsw
python3 -m unittest discover -s tests -v
```

Exit codes: `0` means the manifest gate passed; `3` means there is no complete
native N71 identity; `2` means the IPSW or manifest could not be read.

This is deliberately read-only and is not an installer. The iPhone 6s iOS 15.8.8
baseline manifest should contain N71AP (CPID 0x8000 / BDID 0x04) and N71mAP
(CPID 0x8003 / BDID 0x04) identities. Those entries establish the stock A9
firmware baseline only; they do not establish that iOS 18 donor kernel/SEP/baseband
components can be ported to A9. Do not expose an
N71 iOS 18 install target until the A9-specific components and a real-device
boot test have been completed.


## Verification performed in the development workspace

- `python3 -m py_compile tools/a9_ios18_audit.py tests/test_a9_ios18_audit.py` — passed.
- `python3 -m unittest discover -s tests -v` — 5 tests passed.
- The tests use synthetic BuildManifest fixtures. No production iOS 18 IPSW was available for a real firmware-manifest audit.
- No kernel, SEP, baseband, DeviceTree, installer image, or boot bundle was built for N71. No phone was flashed or boot-tested.


## Read-only A9 baseline / iOS 18 donor component inventory

To inventory selected boot and firmware components from the stock iPhone 6s
baseline and iPad 7th-generation iOS 18 donor IPSW without extracting or
modifying them:

\`\`\`bash
python3 tools/a9_ios18_firmware_inventory.py \\
  --baseline /path/to/iPhone_4.7_15.8.8_19H422_Restore.ipsw \\
  --donor /path/to/iPad_10.2_18.7.12_22H390_Restore.ipsw \\
  --json-out a9-ios18-component-inventory.json
\`\`\`

Defaults select N71AP (CPID 0x8000 / BDID 0x04) from the baseline and J171AP
(CPID 0x8010 / BDID 0x1c) from the donor. The report records component paths,
sizes, and SHA-256 digests for KernelCache, DeviceTree, SEP, LLB, iBSS, iBEC,
BasebandFirmware, and RestoreRamDisk where present. It is an inventory only:
matching hashes or the presence of files does not establish cross-device
compatibility or bootability. No files are extracted to disk and no device
commands are issued.
