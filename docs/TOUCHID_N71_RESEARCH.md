# iPhone 6s Touch ID (N71) — Research and implementation plan

**Status:** investigation only; no Touch ID-enabling patch is claimed or included yet.  
**Target:** iPhone 6s (iPhone8,1; N71AP/N71mAP; A9), iOS 16.7.16 (20H392).  
**Working branch:** `touchid-n71-research`.

## Confirmed baseline in this repository

- The v2 / v6.0.4 support table explicitly marks Touch ID as unavailable for `n71_ios16` and `n66_ios16`, while the A10 iPhone 7 targets are listed with Touch ID.
- `scripts/03_build_kernel.py` extracts the iPad 5 iOS 16.7.16 kernelcache as the donor kernel, then applies A9 hardware adaptations and patches the `AppleMultitouchSPIC1F15` prelink personality.
- The AppleMultitouch personality is for the touchscreen digitizer. It is not the fingerprint sensor driver (Mesa); changes to it must not be described as Touch ID support.
- The kernel patch list includes SEP-related bypasses. The builder excludes the offsets in `SEP_LESS_PATCH_OFFSETS` from its active base patch list, but other SEP/credential-manager related modifications remain. Their interaction with Touch ID must be audited before enabling biometric services.
- `scripts/04_build_dtree.py` builds an N71 DeviceTree from the device's iOS 15.8.8 DeviceTree and iPad 5 iOS 16.7.16 properties. It removes `function-mesa_pwr` and `function-mesa_pwr1v8` from the Mesa node. This is a concrete difference to investigate, not proof that restoring those properties alone fixes Touch ID.
- `scripts/patch_pmu.py` verifies the generated kernelcache and DeviceTree before staging them in Preboot. Any future experiment must preserve these validation and backup/rollback guarantees.

## Engineering hypothesis

The likely compatibility boundary is the full biometric path, not the touchscreen path: Mesa sensor hardware and its firmware/driver, the AppleMesa/biometric IOKit service chain, SEP firmware and its message protocol, and the SEP-related kernel patches must agree. A sensor responding on SPI does not prove that secure enrollment/authentication is supported.

The user's reported error occurs after initial sensor communication during a secure exchange. This makes a SEP/driver protocol mismatch a stronger lead than assuming that Mesa power rails are the sole cause. This hypothesis needs fresh, redacted logs and firmware-level comparison to confirm.

## Work plan

1. **Inventory the current N71 build (read-only):** enumerate all SEP-related kernel patches, Mesa/AppleMesa strings and personalities, DeviceTree Mesa properties, SEP firmware staging paths, and signing/entitlement assumptions.
2. **Establish the stock N71 reference:** extract matching iPhone 6s iOS 15.8.8 kernelcache, DeviceTree, SEP firmware and relevant kext/prelink metadata. Keep Samsung N71AP and TSMC N71mAP paths distinct.
3. **Compare against the iPad 5 donor:** identify exactly which SEP and biometric components are taken from the donor, and which N71-specific components are retained. Do not mix A10/iPhone 7 binaries into A9 without ABI and hardware validation.
4. **Audit SEP bypasses:** determine whether each active bypass disables or changes the AppleMesa/AppleBiometricServices secure path. Do not simply remove all SEP patches; some may be required for boot or non-biometric services.
5. **Build an offline diagnostic first:** check the generated kernelcache and DeviceTree for expected Mesa nodes, driver personalities, SEP components and patch signatures. The diagnostic must not write to a connected device.
6. **Only then create a narrowly gated experiment:** require an explicit build flag, separate artifact names, exact N71 board matching, preflight checks, and a tested rollback path. Never make an experimental configuration the default.
7. **Hardware validation:** first confirm Touch ID settings can enroll a new fingerprint, then test unlock and authorization. Merely showing the Touch ID menu or detecting the sensor is not success.

## Safety and scope

- No changes to the on-device `yigitzra1n.app`, its feature switches, or its branding are part of this work.
- No changes to the default `v2` branch.
- No firmware flashing or Preboot writes are performed by this research branch at this stage.
- Do not use a DeviceTree-only power-rail change as a claimed fix without verifying the actual N71 board wiring, power sequence, and sensor response.
- Do not transplant an A10 SEP or driver into A9 based only on the fact that Touch ID works on iPhone 7.
- A successful build is not evidence of working Touch ID. Hardware enrollment and authentication are required.

## Acceptance criteria

A future implementation can be called Touch ID support only after:
- the N71 build completes with reproducible, validated artifacts;
- the sensor and biometric services initialize without SEP transaction errors;
- a new fingerprint can be enrolled;
- the enrolled fingerprint unlocks the phone and authorizes a protected operation;
- existing passcode, Keychain, Apple Pay-related security boundaries and normal boot behavior are not bypassed or weakened; and
- rollback to the known-good build is documented and tested.
