# Highest iOS feasibility for iPhone 6s (N71AP / A9)

## Executive conclusion

For the specific N71AP iPhone 6s, the highest reproducible target in the currently inspected public code is the existing custom iOS 16.7.16 (20H392) path in `n71_ios16`.

A credible next research target is iOS 17.7.11. A public progress report claims that an iPhone 6s Plus (A9) booted it, and a later update reports SEP operation and GPU acceleration while noting remaining driver work and local-only activation. This is an unfinished report for the 6s Plus, not a released installer and not evidence that the base iPhone 6s N71AP is supported.

The supplied iOS 26.7.5 project is not a direct route to N71. Its installer explicitly accepts only iPhone 7 / 7 Plus A10 board IDs (D10, D101, D11, D111), and its kernel/SEP/AOP/driver choices are built around A10/T8010 and an A10X donor chain. Reusing those artifacts on A9 would be a different port, not a configuration change.

## Device identity to preserve

- Target: iPhone 6s, N71AP (Samsung A9)
- Product: iPhone8,1
- Existing target: `n71_ios16`
- Existing custom version: iOS 16.7.16, build 20H392
- N71 hardware identity in the inspected target configuration: CPID 0x8000, BDID 0x04

N66 (iPhone 6s Plus) is also A9, but it has a different board identity and hardware configuration. A successful N66 build does not automatically validate N71.

## Projects inspected

### 1. yigitzra1n

Repository: https://github.com/yigitocak0-sys/yigitzra1n

The inspected v2 branch contains a mature A9/N71 iOS 16.7.16 build path and separate A10 iOS 18 paths. The current N71 scripts include IPSW fetching, kernel patching, DeviceTree construction, ramdisk construction, root filesystem work, and N71-specific radio / dyld-cache patches.

The A10 iOS 18 path has separate A10 kernel, DeviceTree, SEP, LLB, installer, and tethered-boot components. The A10 boot path checks CPID 0x8010; N71 uses 0x8000. This is why the A10 pipeline must not be relabelled as N71.

### 2. iPhone 7 / 7 Plus iOS 17

Repository: https://github.com/amy-and-nicole/iphone-7-7p-ios-17

This is an A10/T8010 port. It uses iPad 7 iPadOS 17.7 components, iPhone 7 drivers and DeviceTree data, iPhone SE 2 userland pieces, and a custom SEP derived from iPad Pro 2 firmware for T8010. It is not an A9 donor implementation.

### 3. iPhone 7 / 7 Plus iOS 18

Repository: https://github.com/amy-and-nicole/iphone-7-7p-ios-18

This is also A10/T8010 only. Its iPadOS 18.7.13 userland and iPad 7 kernel are combined with iPhone 7-specific drivers and DeviceTree properties. It uses an A10-compatible custom SEP and board-specific modem paths.

### 4. iPhone 7 / 7 Plus iOS 26

Repository: https://github.com/amy-and-nicole/iphone-7-7p-ios-26

This is an A10 port built from iPadOS 26.7.5 on an A12X iPad Pro, a tvOS 26.6.1 Apple TV kernel with iPhone 7 drivers, iPhone SE 2 files, and iPhone 7 hardware files from iOS 15.8.8. Its run script's device check accepts only d10ap, d101ap, d11ap, and d111ap; every other model is rejected. It also documents a macOS 12+ host requirement, so it is not a drop-in Linux path.

### 5. iPad Pro 2 iPadOS 26

Repository: https://github.com/amy-and-nicole/ipad-pro-2-ios-26

This is an A10X/T8011 port and part of the donor chain used by the iPhone 7 iOS 26 project. It helps explain the A10X/A10 kernel and SEP reuse, but does not provide an A9 kernel or an N71 hardware port.

## New lead: iOS 17.7.11 on A9

Public progress:
- 10 Dec 2026: a developer posted a boot of iOS 17.7.11 to the Hello screen on an iPhone 6s Plus.
- 12 Dec 2026: the developer reported SEP working and GPU acceleration working, while stating that some drivers still needed work and that activation was local; Sileo was not yet present.
- The report concerns a 6s Plus, not the N71AP base 6s. The post discussion itself distinguishes the A9 phone from the A10 iPad donor and says the root filesystem needs adaptation.

Sources:
- https://www.reddit.com/r/LegacyJailbreak/comments/1yhs8nm/ios_17711_on_iphone_6s_plus/
- https://www.reddit.com/r/jailbreak_/comments/1yje8po/progress_update_ios_17711_on_iphone_6s_plus/

This is the most promising public lead beyond iOS 16 found during this review. However, no public, reproducible source tree or installer for that N66 experiment was located in the repositories searched. Its method and current code need to be obtained and reviewed before any N71 implementation can be designed responsibly.

## Recommended target order

1. **Keep iOS 16.7.16 as the known-good N71 baseline.**
2. **Investigate iOS 17.7.11 for A9 first.** Obtain the N66 implementation or technical notes from its author; compare its kernel, SEP, DeviceTree, AOP, modem, and APFS assumptions with N71.
3. **Only after the N66-to-N71 gap is understood, create a dedicated N71 iOS 17 target.** Do not reuse N66 device trees or modem configuration without validation.
4. **Treat iOS 18 as a later research branch.** The A10 iOS 18 artifacts are useful as userland/donor references only where compatibility is demonstrated; their kernel and A10 hardware components are not N71 components.
5. **Treat iOS 26 as a long-range experiment, not the current deliverable.** Its A10/A10X kernel and SEP path does not currently map to N71.

## Validation gates before any install attempt

- Confirm exact board, CPID, BDID, product type, and modem on the physical N71.
- Identify a compatible A9 kernel and SEP path for the intended iOS userland.
- Validate N71 DeviceTree and every required A9 driver.
- Confirm baseband and factory-data compatibility for the actual N71 modem.
- Build and verify firmware/images on the host without touching the phone.
- Run a boot-only test with a recoverable baseline and captured logs before considering an install.
- Validate activation, cellular, Wi-Fi, Bluetooth, audio, cameras, sensors, power management, APFS, and Touch ID separately.

## Current status

This is a research assessment and roadmap, not a built firmware image. No N71 iOS 17/18/26 kernel, SEP, installer, or boot bundle has been built or tested here. Do not select an A10 target or flash the iOS 26 project to N71.
