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
