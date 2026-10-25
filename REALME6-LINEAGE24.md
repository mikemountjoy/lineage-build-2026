# Realme 6: LineageOS 24 feasibility

Source availability checked October 24, 2026 using live `git ls-remote --heads`
queries, followed by shallow source checkouts and static compatibility review.
An experimental build profile has now been added for the first sync/compile
attempt described below. No successful LineageOS 24 compilation or handset test
has been established.

## Verified source availability

| Component | Available starting point | Verified branch tip |
| --- | --- | --- |
| [LineageOS manifest](https://github.com/LineageOS/android/tree/lineage-24.0) | `lineage-24.0` | `b51a0c449a3279ca55fb6d4d91d2143e42e2fff5` |
| [Realme 6 device](https://github.com/realme-mt6785-devs/android_device_realme_RMX2001L1) | `lineage-21`; no 22/23/24 branch advertised | `e409983a594e7ed13295682c0e8077a5db343702` |
| [Shared device configuration](https://github.com/realme-mt6785-devs/android_device_realme_RM6785-common) | `lineage-23.0`; no 24 branch advertised | `e82c2c397f84f5969ccd5aad27ba8485fc258327` |
| [Kernel](https://github.com/realme-mt6785-devs/android_kernel_realme_mt6785/tree/lineage-24.0) | `lineage-24.0` | `cced91f927cd007458876d7191999e2af81c0254` |
| [Vendor blobs](https://github.com/realme-mt6785-devs/proprietary_vendor_realme_RM6785-common) | `lineage-22.2`; no 23/24 branch advertised | `012cc67ad5558c33af5b79f9fd763fc7ec1dbc00` |
| [Legacy MediaTek hardware](https://github.com/realme-mt6785-devs/android_hardware_mediatek-old) | `lineage-21`; no newer branch advertised | `d4f2080e8761d92c76706c2512e67eda91bf7c80` |
| [Legacy MediaTek vendor policy](https://github.com/realme-mt6785-devs/android_device_mediatek_sepolicy_vndr-old) | `lineage-21`; no newer branch advertised | `b2e91057424be1cc8e87aee1dadc9ffd80bdf330` |

Branch availability establishes that sources exist, not that these revisions
work together. Older proprietary blobs can sometimes be carried forward, but
that requires checking interfaces and testing; a newer branch name alone is not
evidence of a working phone. This audit covers the repositories used by our
current manifest, not every community fork.

## Source review findings

Reviewed the pinned community common/kernel/vendor trees above against these
LineageOS 24 snapshots. Selected files were fetched into separate
`/tmp/realme6-lineage24-review-*` checkouts; the completed Android 14 source tree
and its artifacts were not changed. These temporary checkouts are disposable;
the revisions below identify the evidence independently of those directories.

| Upstream component | Reviewed revision |
| --- | --- |
| `android_vendor_lineage` | `08c3f6db7201e66f3006a1f2742dff929060c995` |
| `android_build` | `90d006387398ae6899145e6531a304500cfa0f70` |
| `android_system_core` | `65d661b1a536701e8b118be4e9728d7b5ca727c9` |
| `android_hardware_interfaces` | `13fc23dae0dcd24fc2411d74f54a407999eaf555` |
| `android_hardware_mediatek` | `43d88bb61a8689d75f57e98ffd4115a970832648` |
| `android_device_mediatek_sepolicy_vndr` | `dfa114af03febcce88682c860b5fa45c95c56d99` |
| `android_hardware_lineage_compat` | `70abb57ff28a6af13837ad41acfe55d34773bd19` |
| `android_system_bpf` | `1787201ef62581ee5532fdb1e5b0cbc3fb137dab` |

### Kernel: two configurations with materially different features

The new kernel reports **4.14.357**, compared with 4.14.351 in our completed
build. It contains BPF and userfaultfd backports, including userfaultfd minor-fault
handling in `fs/userfaultfd.c`. Its branch name is not proof of Android 17 boot
compatibility. The LineageOS 24 manifest does select `android-17.0.0_r1` for its
AOSP remote.

The latest kernel commit is titled `RMX2001_defconfig: Enable required configs for
FCM 7`. The common tree still selects **`RM6785_defconfig`**, not that handset
configuration. Comparing the checked-in settings gives:

| Setting | `RM6785_defconfig` | `RMX2001_defconfig` |
| --- | --- | --- |
| BPF syscall / cgroup BPF | Enabled | Enabled |
| userfaultfd | Enabled | Enabled |
| userfaultfd minor-fault capability | Explicitly enabled | Not explicitly set |
| Memory cgroups / PSI | Disabled | Enabled |
| F2FS | Enabled | Disabled |
| Filesystem encryption / inline encryption | Enabled | Enabled |
| Unicode support | Disabled | Disabled |
| sdcardfs | Enabled | Enabled |

These are source configuration settings, not a generated `.config` or runtime
capability test. In particular, changing to the handset defconfig would disable
F2FS despite the common recovery/fstab offering F2FS userdata. The newer common
tree also enables `PRODUCT_ENABLE_UFFD_GC`; its required kernel capabilities must
be checked against the chosen generated configuration. Do not infer that the
older `CONFIG_F2FS_FS_ENCRYPTION` switch being off disables all encryption: the
reviewed F2FS Kconfig uses the enabled generic `CONFIG_FS_ENCRYPTION` setting.

**Required:** reconcile one deliberate defconfig, recovery filesystems and ART
requirements before compiling. Confirm networking/BPF behavior on the handset;
the reviewed BPF loader skips some maps/programs by kernel version and can fail
on required program-load errors. This review did not audit every Connectivity
BPF program or run any BPF/UFFD tests.

### USB: the current upstream implementation is not a drop-in replacement

The common tree requests `android.hardware.usb-service.mediatek-legacy`. That
module is absent from the reviewed LineageOS 24 MediaTek hardware tree, which
instead supplies `android.hardware.usb-service.mediatek`.

This is a hardware-interface difference as well as a name difference: our legacy
implementation accesses `/sys/class/dual_role_usb/` and `/sys/class/tcpc/`; the
modern implementation accesses `/sys/class/typec/` and UDC mode/cmode attributes.
Renaming the requested module does not establish compatibility. Both inspected
implementations link the USB V3 NDK interface, so a reviewed legacy-service port
is a plausible starting point. It still needs compilation, SELinux labeling and
USB role/charging tests. Preserve the modern tree's compatibility matrix rather
than blindly copying the old overlay bundle over it.

### Wi-Fi: select the old vendor ABI explicitly

The LineageOS 24 hardware tree has `libwifi-hal-wrapper` under
`wlan/libwifi-hal-wrapper/`. Its source and build file support two layout switches:
`mediatek_wifi_hal.use_pre_u_qpr2_struct` and
`mediatek_wifi_hal.use_pre_baklava_qpr0_struct`. The reviewed common tree sets
neither. The old wrapper uses a fixed legacy layout for `libwifi-hal-mtk.so`.

**Required:** compare the selected vendor library's function-table ABI with these
layouts and set the matching switches; then test Wi-Fi initialization, tethering
and suspend. Successful linking cannot validate function-pointer layout.

### Vendor libraries: useful shims exist, but the set is incomplete

LineageOS 24's default manifest already includes `hardware/lineage/compat`. That
repository provides `libbase_shim`, `libcamera_metadata_shim`, `libui_shim`,
`libutils-v32` and the requested protobuf compatibility library. These support
several changes already made in the newer common/vendor trees.

However, the `lineage-22.2` vendor `Android.bp` still references **`libutils-v30`**
and **`libmedia_helper-v30`**. Neither has a provider in the inspected common,
vendor, modern MediaTek hardware or Lineage compatibility trees. The old
LineageOS 21 common tree defines both prebuilts; the reviewed 23 common tree
does not. Resolve these dependencies with reviewed providers or verified blob
updates; do not suppress missing-library or ELF checks. This is a static gap in
the inspected source set, not a full Soong graph failure captured from a build.

There are also overlapping module names between the vendor and modern hardware
trees, including `libaedv`, `libion_mtk`, `libladder`, `mediatek-common`,
`mediatek-telecom-common`, `mediatek-telephony-common` and `wlan_assistant`.
`libui-v32` is defined by both the common tree and Lineage compatibility tree.
Namespace resolution and prebuilt preference can select providers; overlapping
names alone do not prove a build error. Audit which implementation each consumer
uses and which modules are exported to Make. The common tree's local `libui-v32`
also retains an old `android.hardware.graphics.common-V2-ndk_platform` dependency,
whereas the current compatibility provider uses `V7-ndk` and a newer dependency
set. Choose one supported path deliberately.

This pass inspected vendor build metadata and extraction fixups, not the ELF
dependencies/symbols of every proprietary binary or a fresh firmware extraction.

### HALs, init and non-A/B updates: there is a usable starting point

The inspected hardware-interface sources still define the requested health 2.1,
graphics composer 2.1, gatekeeper 1.0 and soundtrigger 2.3 implementations. Their
presence avoids assuming all older HIDL implementations must be replaced, but
does not prove VINTF compatibility or runtime behavior.

The newer common tree uses the `libinit.vendor_init_lib` Soong setting, matching
LineageOS 24's init hook, instead of the old `TARGET_INIT_VENDOR_LIB` variable.
It also moves charging control to the newer Lineage health service/settings.
These changes should be retained in a port.

It adds `bootable/deprecated-ota` to its Soong namespaces and sets
`AB_OTA_UPDATER := false`; the LineageOS 24 manifest includes that OTA project.
The current `breakfast RMX2001L1 userdebug` invocation remains structurally valid:
upstream `breakfast` supplies the release configuration from
`vendor/lineage/vars/aosp_target_release` (`cp2a` at the reviewed revision).
Do not hardcode that moving release name into the product files.

### SELinux: the old local fix paths do not apply to the modern tree

The modern MediaTek `SEPolicy.mk` uses `base/{vendor,private,public}` and
`debug/` directories; the old tree uses `basic/`, `bsp/` and `modem/` layouts.
Our compatibility script explicitly checks files under the old layout, so it
cannot be reused unchanged with modern policy. The modern policy also includes
Lineage libperfmgr policy and generic Trusty policy paths; their inputs must be
present in the selected manifest.

**Required:** compile recovery/platform/vendor policy and run framework/vendor
HAL compatibility checks on the assembled candidate. Retain enforcing SELinux
and neverallow/VINTF checks. Source inspection alone cannot approve either policy
tree for these vendor binaries.

### Firmware: newer vendor sources change LK

The newer common `releasetools.py` retains the preloader/LK/modem/TEE writes
described above. Comparing the checked firmware hashes in vendor `Android.mk`
shows one changed radio entry between our old pin and `lineage-22.2`:

| File | LineageOS 21 vendor SHA-1 | LineageOS 22.2 vendor SHA-1 |
| --- | --- | --- |
| `radio/lk.img` | `582aa0e251f9c5624a5ec48c0cafca4cd3331432` | `240a28ca64af0fca12276ac5851b9515ba70bd96` |

This establishes a changed firmware artifact, not why it changed or whether it
is compatible. The other checked radio hashes, including preloader, are unchanged.
Confirm firmware provenance/model/region and the intended OTA writes before a
handset test. No firmware was flashed during this review.

## Review decision and next implementation work

**Proceed with an isolated experimental port, but do not advertise a buildable
or flashable LineageOS 24 profile yet.** The current sources need these changes
before a full build is a useful test:

1. Reconcile the two kernel configurations, especially F2FS, memory cgroups/PSI
   and userfaultfd capabilities; check the generated config with the chosen
   toolchain. The old common tree's `HOSTCFLAGS` override also needs review
   against the newer kernel build rules' sysroot/header flags.
2. Select MediaTek module providers and import/port only the required legacy USB
   service. Resolve the two missing v30 library providers and the `libui-v32`
   selection; preserve provenance for any carried-forward prebuilts.
3. Verify Wi-Fi layout selection and adapt SELinux/source fixes to the chosen
   hardware/policy sources. Pin the resulting dependencies, then add the isolated
   profile and run configuration, kernel/recovery, policy and VINTF checks.

The branch inventory is sufficient to start that work. It is insufficient to
produce a responsible one-command build recipe by mixing those branch tips.

## First experimental build attempt

The new **`realme6-24`** profile is an initial compile experiment. Its mixed
generation dependencies are pinned in `local_manifests/realme6-24.xml`; the normal
`realme6` profile remains on LineageOS 21. The Android 17 base follows upstream
`lineage-24.0`; a successful build exports its resolved source manifest.

The first `all` job was launched October 24, 2026 at 17:05 UTC. All seven device
dependency remote checks and the Android manifest check passed; repo initialized
successfully and started source sync with four workers. Compilation follows a
successful full sync and source preparation automatically. The workflow test
suite passed all 76 tests before launch. These results do not establish a
successful Android compilation.

From this Ubuntu host, as the regular build user:

```bash
JOBS=4 SYNC_JOBS=4 bash bootstrap_docker.sh --profile realme6-24 --action all --detach
bash monitor_docker.sh --profile realme6-24
```

| Experimental data | Host path relative to this repository |
| --- | --- |
| Sources and build outputs | `android/realme6-24/` |
| Logs and run reports | `docker_source/realme6-24/logs/` |
| Exported artifacts, if successful | `docker_source/realme6-24/zips/` |

The launcher selects `docker_env/compose.realme6-24.yml` in addition to the main
Compose file. This mounts the existing `android/realme6` source tree **read-only**
at `/android/reference` and passes it to `repo init --reference`. Only downloaded
objects are reused; working files and compilation outputs are separate. The old
source tree must remain available while the new repositories reference its
objects. The reference mount is not used by the normal profiles. Native builds
can omit `SOURCE_REFERENCE` to download a fully independent tree.

Initial adaptations in `scripts/source_fixes_24.py`:

- Verify the six pinned device/kernel/vendor/MediaTek revisions and the new
  profile marker before preparing changes.
- Keep `RM6785_defconfig`, F2FS and its userfaultfd capabilities, while enabling
  memory cgroups and PSI. Generated-kernel configuration still needs validation.
- Remove the old common tree's host compiler override so the new kernel build
  rules supply their sysroot/header/linker flags.
- Drop the obsolete `vendor/lineage/config/device_framework_matrix.xml` reference:
  current Lineage installs `framework_compatibility_matrix.lineage.xml` through
  its common product configuration. Preserve the device matrix and VINTF checks.
- Use the current Wi-Fi wrapper with both old vendor layout switches enabled.
  Handset Wi-Fi functionality remains untested.
- Type the vibrator effects and both Wi-Fi layout switches with
  `soong_config_set_bool`, matching the boolean `select()` branches in the pinned
  MediaTek modules. String settings fail Soong graph generation on Android 17.
- Select the custom USB gadget init configuration so the device's
  `init.mt6785.usb.rc` is used and the generic MediaTek copy is disabled.
- Name the MediaTek GPS prebuilt module `libmnl_mtk` to avoid replacing Android
  17's netlink `libmnl`. Update its package and `mnld` dependency while keeping
  the vendor filename `libmnl.so` and binary unchanged.
- Name the MediaTek media sink prebuilt `libsink_mtk` to avoid colliding with
  Android 17's Rust `libsink`; retain `system_ext/lib64/libsink.so` unchanged.
- Give the legacy vendor Bluetooth audio 2.1, location 1.0, radio extension 2.0
  and netdagent 1.0 HIDL prebuilts `_mtk` module names, updating vendor package
  and dependency references. Preserve their filenames and vendor locations while
  allowing Android 17's source interfaces to use `system_ext`.
- Port only the six SHA-256-verified legacy USB V3 service files; use the modern
  policy's existing legacy USB executable label and current compatibility matrix.
- Use the upstream compatibility `libui-v32`, and supply the two missing v30
  libraries from the separately pinned Android 14 VNDK snapshot. Make local
  copies with matching SONAMEs using Android's extract-tools `patchelf`, retaining
  ELF checks and leaving snapshot binaries unchanged.
- Record source changes, including binary patches, in `.lineage-source-fixes.json`
  and `.lineage-source-fixes.patch`; export both after a successful build.

The workflow runs recovery/platform/vendor SELinux and VINTF checks before
`m bacon`. Other API, module-provider, policy, kernel-toolchain and blob failures
can still emerge; this is why the profile is experimental. No policy or VINTF
validation is disabled for this attempt. Even a successful ZIP would need the
firmware review and handset tests described above before installation.

After a failed stage, inspect its log and resume the same isolated profile:

```bash
# Reuse a matching successful sync and compiled outputs:
JOBS=4 bash bootstrap_docker.sh --profile realme6-24 --action build --detach
# If sync did not complete, resume it and then attempt the build:
JOBS=4 SYNC_JOBS=4 bash bootstrap_docker.sh --profile realme6-24 --action all --detach
```

The launcher refuses to replace an active workflow. Use the monitor command to
observe it; stopping the monitor leaves the build running.

## What needs porting

1. Inspect changes in the newer common tree and kernel, including dependencies,
   kernel build tools, filesystem/encryption support and the required firmware.
   Our existing LineageOS 21 kernel is 4.14.351. The source review above identified
   configuration differences at the new tip; generated-config and toolchain
   validation remain outstanding.
2. Adapt the RMX2001L1 product configuration to LineageOS 24 and the selected
   common tree. Resolve inherited makefiles, packages, properties, namespaces
   and any new product/release configuration requirements.
3. Select matching MediaTek hardware implementations and SELinux policy. Check
   the framework/vendor HAL manifests and compatibility matrices. Our current
   thermal, USB, Wi-Fi and policy fixes were written against specific LineageOS
   21 layouts; do not apply them unchanged to a new base.
4. Audit the proprietary binaries against the new framework and native library
   interfaces. Compilation cannot validate camera, modem, graphics or encryption
   behavior on the phone.
5. Review the OTA firmware writes before preparing a handset test. The current
   LineageOS 21 installer writes preloader, LK, modem and TEE firmware, and its
   suitability for the user's exact handset has not been established. A port
   must explicitly decide which compatible firmware is required and included.

## Proposed development sequence

- Keep the completed LineageOS 21 source tree and exported artifacts available.
  Use a separate source/output/log directory for 24; do not sync the existing
  `android/realme6` tree onto the new branch.
- Resolve the source review's kernel, module-provider, USB, Wi-Fi and policy
  issues, then pin the reviewed result in an experimental local manifest. The
  tables above are an inventory, not that manifest.
- Add an isolated experimental profile only once those dependencies are selected.
  Profile selection, Compose project names, source identity checks, local source
  fixes and tests currently assume `pixel` or `realme6`; they must be adapted
  together. Changing `PROFILE_BRANCH` alone is insufficient.
- Sync the new base and run configuration, recovery, SELinux and VINTF checks
  before attempting a complete ROM build. Fix failures without disabling policy
  or compatibility validation to obtain a ZIP.
- After a successful build, inspect OTA metadata, integrity and partition writes.
  Establish the handset model/region, firmware baseline and stock recovery route
  before flashing. Test recovery first, then boot, encryption, calls/SMS/data,
  Wi-Fi, Bluetooth, audio, cameras, sensors, charging and suspend on the handset.

The host currently has about 30 GiB RAM and 1.3 TiB free on the build filesystem.
Disk capacity allows investigating a separate tree; full-build memory use,
download size and duration have not been measured for this port. Start with a
small job count and retain the existing resource watchdogs.

**Assessment:** worth investigating as an experimental device port. There is a
24 kernel branch and newer common/vendor work to inspect, but no complete
matching LineageOS 24 source set has been verified for RMX2001L1 here.
