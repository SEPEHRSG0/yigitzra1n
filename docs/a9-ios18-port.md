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

## Verified A9 baseline and A10 donor inventory (2026-12-30)

The supplied read-only inventory reports the following:

- A9 baseline: iPhone 6s N71AP, iOS 15.8.8 build 19H422, CPID 0x8000, BDID 0x04. The selected identity contains KernelCache, DeviceTree, SEP, LLB, iBSS, iBEC, RestoreRamDisk, and BasebandFirmware.
- iOS 18 donor: iPad 7th-generation Wi-Fi J171AP, iPadOS 18.7.12 build 22H390, CPID 0x8010, BDID 0x1c. KernelCache, DeviceTree, SEP, LLB, iBSS, iBEC, and RestoreRamDisk exist in the archive. BasebandFirmware is absent from this Wi-Fi identity; this is expected and is not an IPSW error.
- The compared KernelCache, DeviceTree, LLB, SEP, and RestoreRamDisk files have different SHA-256 values and sizes. These differences are expected for different SoC generations and device families; they are not evidence of compatibility or incompatibility by themselves.

The original A10 fetch_deps.py source confirms the 18.7.12 J171AP IPSW is used for the A10 pipeline's iOS 18 KernelCache, DeviceTree, AVE, and Cryptex assets. It also fetches separate older donor IPSWs for other inputs, including iPad 7 17.7, iPad Pro 2 17.7, and iPhone 7 / 7 Plus 15.8.8. In particular, the A10 SEP builder uses a separate iPad Pro 2 SEP source and an iPad 7 template; the resulting SEP patch is explicitly T8011-to-T8010. That A10 SEP code and its keys are not an A9 SEP implementation.

Consequently:
- Keep the downloaded iPad 7 18.7.12 IPSW; it is a valid iOS 18 donor input for analysis and is the same J171AP source used by the existing A10 pipeline.
- Do not expect this Wi-Fi donor identity to contain modem firmware.
- Do not use the J171 SEP, A10 SEP builder, A10 LLB patch table, or A10 boot bundle on N71.
- The iPhone 6s 15.8.8 inventory is only a hardware/boot baseline. The existing custom A9 iOS 16 pipeline additionally uses iPad 5 16.7.16 assets; neither that pipeline nor the A10 iOS 18 pipeline is an A9 iOS 18 port.

No A9 iOS 18 kernel, SEP, DeviceTree, baseband integration, installer, or boot bundle has been built or validated as a result of this inventory.


## Verified A9 iOS 16 source relationship and cross-board inventories (2026-12-30)

The additional supplied read-only reports establish two comparisons:

1. Native iPhone 6s N71AP (15.8.8 / 19H422 / CPID 0x8000 / BDID 0x04) versus iPad 5 J71SAP (16.7.16 / 20H392 / CPID 0x8000 / BDID 0x10). Both are A9-family identities, but they are different boards and different device classes. The selected components differ in SHA-256 and size: KernelCache 20,844,035 vs 21,839,256 bytes; DeviceTree 25,946 vs 23,664 bytes; SEP 3,215,614 vs 3,408,126 bytes; LLB 255,679 vs 255,556 bytes; iBEC 451,695 vs 467,668 bytes; iBSS 255,679 vs 255,556 bytes. The N71 identity contains BasebandFirmware; the selected J71SAP identity does not. A shared CPID alone does not make the firmware components interchangeable.

2. iPad 5 J71SAP (16.7.16 / 20H392 / CPID 0x8000 / BDID 0x10) versus iPad 7 J171AP (18.7.12 / 22H390 / CPID 0x8010 / BDID 0x1c). This is an A9-to-A10 comparison. KernelCache is 21,839,256 vs 17,218,386 bytes; DeviceTree 23,664 vs 33,890 bytes; SEP 3,408,126 vs 1,432,670 bytes; LLB 255,556 vs 580,320 bytes; iBEC 467,668 vs 580,320 bytes; iBSS 255,556 vs 580,320 bytes. All compared hashes differ. Neither selected Wi-Fi iPad identity contains BasebandFirmware.

These comparisons are inventories, not compatibility verdicts. In particular, different hashes do not themselves prove that a port is impossible, and matching CPIDs do not prove that firmware is interchangeable.

### What the existing A9 iOS 16 pipeline actually does

Source review of the current branch's `scripts/03_build_kernel.py` and `scripts/04_build_dtree.py` shows why the iPad 5 IPSW is a donor input rather than a drop-in replacement:

- The kernel builder reads the N71/N66 15.8.8 kernelcache and the iPad 5 `kernelcache.release.ipad6f` (20H392). It applies a long list of build-specific byte-offset patches to the 20H392 kernel, then performs several in-place kext relinks using the 15.8.8 kernel as the reference, followed by additional A9 patches and repacking.
- The DeviceTree builder starts from the native iPhone 6s 15.8.8 DeviceTree (N71/N66 board), merges selected properties from the iPad 5 J71S/J71T DeviceTree, and applies explicit N71/N66 board, display, PMU, multitouch, baseband, and NVRAM adjustments. It does not simply flash the J71 DeviceTree onto N71.
- Both flows are specifically written for the 15.8.8-to-20H392 transition. Their offsets, symbol maps, kext relinks, device-tree paths, and assumptions are not validated for iOS 18 / 22H390.

Therefore the iOS 16 A9 process is useful as a methodological reference (native iPhone hardware baseline plus a same-generation donor and explicit patches), but its existing patch offsets and relink maps must not be reused on the A10 iOS 18 kernel. A separate N71/22H390 kernel analysis and new symbol/offset bindings are required; the J171 A10 kernel and SEP are not A9-ready inputs.

### Current safe next step

Continue with static source and binary-format analysis only: enumerate the exact iOS 18 kernel/DeviceTree/SEP inputs, compare architecture and load metadata, and identify whether there is an A9-compatible iOS 18 kernel base. Do not run the existing `03_build_kernel.py` or `04_build_dtree.py` with the iPad 7 IPSW substituted for their iPad 5 arguments, and do not run restore/DFU/flash commands. No N71 iOS 18 kernel, SEP, baseband integration, installer, or boot bundle has been built or boot-tested.


## Read-only KernelCache Mach-O inspection

The branch also includes `tools/a9_ios18_kernel_inspect.py`. It reads the
selected KernelCache IM4P from the three local IPSWs, decompresses the payload
in memory with the same `pyimg4` package used by the existing build scripts,
and reports the Mach-O CPU type/subtype, UUID, build-version command (when
present), load-command counts, segment layout, IM4P FourCC, KPP-extra
length/hash, and compressed/decompressed SHA-256 values. It also reads the
`__PRELINK_INFO` segment in memory and attempts to decode its plist, reporting
prelinked Kext bundle identifiers, versions, executable paths, and declared
`OSBundleLibraries` dependencies. For FAT Mach-O payloads, segment offsets are
adjusted by the selected architecture-slice offset. This remains a static
inventory; it does not prove that any Kext can run on N71.

Run it on Linux:

```bash
PYTHON=python3
[ -x .venv/bin/python3 ] && PYTHON=.venv/bin/python3

"$PYTHON" tools/a9_ios18_kernel_inspect.py \
  --n71-15 "$HOME/Downloads/iPhone_4.7_15.8.8_19H422_Restore.ipsw" \
  --j71-16 "$HOME/Downloads/iPad_64bit_TouchID_ASTC_16.7.16_20H392_Restore.ipsw" \
  --j171-18 "$HOME/Downloads/iPad_10.2_18.7.12_22H390_Restore.ipsw" \
  --json-out "$HOME/a9-ios18-kernel-macho.json"
```

The Python environment must have `pyimg4` installed. This tool is read-only:
it does not write extracted kernel files, patch bytes, sign images, or issue
device commands. Four synthetic Mach-O parser tests pass; no production
KernelCache from the user's local IPSWs has been inspected in the development
workspace. ARM64 identification alone does not establish that an A10 kernel
can execute on A9.


## Read-only prelinked Kext inventory

The KernelCache inspector now adds a `prelink_info` object to each IPSW report.
Check `parsed` before interpreting the Kext list. If it is false, retain the
reported segment hash and first bytes for format investigation; do not infer
that the firmware contains no Kexts. Compare bundle identifiers and
`OSBundleLibraries` across N71, J71, and J171, then audit the actual binary
implementations and hardware dependencies before considering any port.
