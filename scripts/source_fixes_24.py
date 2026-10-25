#!/usr/bin/env python3
"""Recorded initial adaptations for the isolated, experimental Android 17 port."""
import difflib
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

PINS = {
    'device/realme/RMX2001L1': 'e409983a594e7ed13295682c0e8077a5db343702',
    'device/realme/RM6785-common': 'e82c2c397f84f5969ccd5aad27ba8485fc258327',
    'kernel/realme/mt6785': 'cced91f927cd007458876d7191999e2af81c0254',
    'vendor/realme/RM6785-common': '012cc67ad5558c33af5b79f9fd763fc7ec1dbc00',
    'hardware/mediatek': '43d88bb61a8689d75f57e98ffd4115a970832648',
    'device/mediatek/sepolicy_vndr': 'dfa114af03febcce88682c860b5fa45c95c56d99',
}
COMMON = 'device/realme/RM6785-common'
VENDOR = 'vendor/realme/RM6785-common'
LEGACY_HIDL = (
    'vendor.mediatek.hardware.bluetooth.audio@2.1',
    'vendor.mediatek.hardware.lbs@1.0',
    'vendor.mediatek.hardware.mtkradioex@2.0',
    'vendor.mediatek.hardware.netdagent@1.0',
)
OVERLAY = Path(__file__).parent / 'source_overlays' / 'realme6'
WIFI_SETTINGS = '''# Android 11 vendor Wi-Fi HAL function table.
$(call soong_config_set_bool,mediatek_wifi_hal,use_pre_u_qpr2_struct,true)
$(call soong_config_set_bool,mediatek_wifi_hal,use_pre_baklava_qpr0_struct,true)
'''
USB_GADGET_SETTINGS = '''# The device supplies init.mt6785.usb.rc.
$(call soong_config_set,mediatek_gadget,use_custom_usb_gadget_rc,true)
'''
VNDK = '''// Experimental port: v30 ABI providers from the pinned AOSP snapshot.
cc_prebuilt_library_shared {
    name: "libutils-v30",
    vendor: true,
    compile_multilib: "64",
    strip: { none: true },
    target: { android_arm64: { srcs: ["libutils-v30.so"] } },
    shared_libs: ["libcutils", "liblog", "libprocessgroup", "libvndksupport", "libc++", "libc", "libm", "libdl"],
}
cc_prebuilt_library_shared {
    name: "libmedia_helper-v30",
    vendor: true,
    compile_multilib: "32",
    strip: { none: true },
    target: { android_arm: { srcs: ["libmedia_helper-v30.so"] } },
    shared_libs: ["libutils", "liblog", "libc++", "libc", "libm", "libdl"],
}
'''
LINKS = {
    'libutils-v30.so': '../../../../prebuilts/vndk/v30/arm64/arch-arm64-armv8-a/shared/vndk-sp/libutils.so',
    'libmedia_helper-v30.so': '../../../../prebuilts/vndk/v30/arm64/arch-arm-armv8-a/shared/vndk-core/libmedia_helper.so',
}


def replace_once(text, before, after):
    if text.count(before) == 1:
        return text.replace(before, after)
    if after and text.count(after) == 1:
        return text
    raise ValueError('Unexpected source layout: ' + before[:100])


def apply(directory):
    root = Path(directory).resolve()
    if (root / '.lineage-profile').read_text().strip() != 'realme6-24':
        raise ValueError('Experimental fixes require a separate realme6-24 source tree.')
    for relative, expected in PINS.items():
        actual = subprocess.check_output(
            ['git', '-C', str(root / relative), 'rev-parse', 'HEAD'], text=True).strip()
        if actual != expected:
            raise ValueError(f'Unexpected source revision at {relative}: {actual}; expected {expected}')

    previous = {}
    record_path = root / '.lineage-source-fixes.json'
    if record_path.exists():
        record = json.loads(record_path.read_text())
        if record.get('profile') != 'realme6-24' or record.get('upstream_pins') != PINS:
            raise ValueError('Previous adaptation record does not match this port.')
        previous = {entry['path']: entry for entry in record['fixes']}
    changes = {}
    def upstream_bytes(relative):
        repo = max((r for r in PINS if relative.startswith(r + '/')), key=len)
        result = subprocess.run(
            ['git', '-C', str(root / repo), 'show', 'HEAD:' + relative[len(repo)+1:]],
            capture_output=True)
        return result.stdout if result.returncode == 0 else b''

    def change(relative, content, reason):
        path = root / relative
        if path.is_symlink():
            raise ValueError('Refusing to overwrite a source symlink: ' + relative)
        old = path.read_bytes() if path.exists() else b''
        new = content.encode() if isinstance(content, str) else content
        before = upstream_bytes(relative)
        recorded = previous.get(relative, {})
        previously_applied = (
            recorded.get('before_sha256') == hashlib.sha256(before).hexdigest()
            and recorded.get('after_sha256') == hashlib.sha256(old).hexdigest())
        if old not in (before, new) and not previously_applied:
            raise ValueError('Conflicting local source changes at ' + relative)
        changes[relative] = (before, new, reason)

    board = (root / COMMON / 'BoardConfigCommon.mk').read_text()
    flag = 'TARGET_KERNEL_ADDITIONAL_FLAGS := HOSTCFLAGS="-fuse-ld=lld -Wno-unused-command-line-argument"\n'
    board = replace_once(board, '$(call soong_config_set,mediatek_vibrator,supports_effects,true)',
                         '$(call soong_config_set_bool,mediatek_vibrator,supports_effects,true)')
    change(COMMON + '/BoardConfigCommon.mk', board.replace(flag, ''),
           'Use Android 17 kernel builder flags and type vibrator effects as a boolean for MediaTek select().')
    lineage_board = upstream_bytes(COMMON + '/BoardConfigLineage.mk').decode()
    lineage_board = replace_once(
        lineage_board,
        '# VINTF\nDEVICE_FRAMEWORK_COMPATIBILITY_MATRIX_FILE += \\\n    vendor/lineage/config/device_framework_matrix.xml\n',
        '# Lineage installs framework_compatibility_matrix.lineage.xml from config/common.mk.\n')
    change(COMMON + '/BoardConfigLineage.mk', lineage_board,
           'Use the Lineage framework matrix module already installed by common.mk; retain device matrix and VINTF validation.')
    mk = (root / COMMON / 'RM6785.mk').read_text()
    # Upgrade previously recorded Wi-Fi settings to the types used by select().
    for setting in ('use_pre_u_qpr2_struct', 'use_pre_baklava_qpr0_struct'):
        mk = mk.replace(f'$(call soong_config_set,mediatek_wifi_hal,{setting},true)',
                        f'$(call soong_config_set_bool,mediatek_wifi_hal,{setting},true)')
    if WIFI_SETTINGS not in mk:
        mk += '\n' + WIFI_SETTINGS
    if USB_GADGET_SETTINGS not in mk:
        mk += '\n' + USB_GADGET_SETTINGS
    change(COMMON + '/RM6785.mk', mk,
           'Select the legacy Wi-Fi ABI and device-specific USB gadget init file.')
    vendor_bp = upstream_bytes(VENDOR + '/Android.bp').decode()
    vendor_bp = replace_once(vendor_bp, '\tname: "libmnl",\n',
                             '\tname: "libmnl_mtk",\n\tstem: "libmnl",\n')
    vendor_bp = replace_once(vendor_bp, '"libmnl", "libcurl"',
                             '"libmnl_mtk", "libcurl"')
    vendor_bp = replace_once(vendor_bp, '\tname: "libsink",\n',
                             '\tname: "libsink_mtk",\n\tstem: "libsink",\n')
    for name in LEGACY_HIDL:
        vendor_bp = replace_once(vendor_bp, f'\tname: "{name}",\n',
                                 f'\tname: "{name}_mtk",\n\tstem: "{name}",\n')
        vendor_bp = vendor_bp.replace(f'"{name}"', f'"{name}_mtk"')
        # The replacement above also sees the stem: retain the on-device SONAME.
        vendor_bp = vendor_bp.replace(f'\tstem: "{name}_mtk",', f'\tstem: "{name}",')
    change(VENDOR + '/Android.bp', vendor_bp,
           'Separate legacy MediaTek prebuilts from Android source modules; preserve blob filenames, partitions and ABI.')
    vendor_mk = upstream_bytes(VENDOR + '/RM6785-common-vendor.mk').decode()
    vendor_mk = replace_once(vendor_mk, '\n    libmnl \\\n', '\n    libmnl_mtk \\\n')
    vendor_mk = replace_once(vendor_mk, '\n    libsink \\\n', '\n    libsink_mtk \\\n')
    for name in LEGACY_HIDL:
        vendor_mk = replace_once(vendor_mk, f'\n    {name} \\\n', f'\n    {name}_mtk \\\n')
    change(VENDOR + '/RM6785-common-vendor.mk', vendor_mk,
           'Package the renamed legacy MediaTek modules.')
    relative = 'kernel/realme/mt6785/arch/arm64/configs/RM6785_defconfig'
    config = (root / relative).read_text()
    for setting in ('MEMCG', 'PSI'):
        config = replace_once(config, f'# CONFIG_{setting} is not set', f'CONFIG_{setting}=y')
    change(relative, config, 'Retain F2FS and minor-fault userfaultfd; enable memory cgroups and PSI.')
    change(COMMON + '/vndk/Android.bp', VNDK,
           'Supply missing v30 providers; use upstream Lineage compatibility libui-v32.')
    patchelf = root / 'prebuilts/extract-tools/linux-x86/bin/patchelf-0_17_2'
    if not patchelf.is_file():
        raise ValueError('Missing pinned Android extract-tools patchelf.')
    for filename, target in LINKS.items():
        source = root / COMMON / 'vndk' / target
        if not source.is_file():
            raise ValueError('Missing pinned v30 snapshot file: ' + target)
        # These snapshots have their original SONAME. Rename a local copy to the
        # ABI-specific name already requested by the vendor blobs, retaining ELF checks.
        with tempfile.TemporaryDirectory(prefix='lineage24-vndk-') as temporary:
            output = Path(temporary) / filename
            output.write_bytes(source.read_bytes())
            subprocess.run([str(patchelf), '--set-soname', filename, str(output)], check=True)
            change(COMMON + '/vndk/' + filename, output.read_bytes(),
                   'Copy pinned v30 library and align SONAME with the vendor dependency; retain ELF checks.')
    metadata = json.loads((OVERLAY / 'manifest.json').read_text())
    usb = {name: digest for name, digest in metadata['files'].items()
           if name.startswith('hardware/mediatek/aidl/usb-legacy/')}
    if len(usb) != 6:
        raise ValueError('Expected six provenance-checked USB source files.')
    for relative, digest in usb.items():
        content = (OVERLAY / relative).read_bytes()
        if hashlib.sha256(content).hexdigest() != digest:
            raise ValueError('USB source hash mismatch: ' + relative)
        change(relative, content, 'Use the legacy TCPC/dual-role sysfs USB V3 service.')

    record = {'profile': 'realme6-24', 'experimental': True, 'upstream_pins': PINS,
              'usb_upstream': metadata['upstream'], 'usb_revision': metadata['revision'], 'fixes': []}
    patches = []
    for relative, (before, after, reason) in changes.items():
        if relative.endswith('.so'):
            with tempfile.TemporaryDirectory(prefix='lineage24-diff-') as temporary:
                output = Path(temporary) / 'library.so'
                output.write_bytes(after)
                result = subprocess.run(['git', 'diff', '--no-index', '--binary', '--', '/dev/null', str(output)],
                                        capture_output=True, text=True)
                if result.returncode != 1:
                    raise ValueError('Could not record binary patch for ' + relative)
                patches.append(result.stdout.replace('b' + str(output), 'b/' + relative)
                               .replace('a' + str(output), 'a/' + relative))
        else:
            patches.append(''.join(difflib.unified_diff(
                before.decode().splitlines(True), after.decode().splitlines(True),
                fromfile='a/' + relative if before else '/dev/null', tofile='b/' + relative)))
        record['fixes'].append({'path': relative, 'reason': reason,
                               'before_sha256': hashlib.sha256(before).hexdigest(),
                               'after_sha256': hashlib.sha256(after).hexdigest()})
    # Validate the complete plan before writing any source files.
    for relative, (_, content, _) in changes.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + '.lineage-tmp')
        temporary.write_bytes(content)
        temporary.replace(path)
    (root / '.lineage-source-fixes.patch').write_text(''.join(patches))
    (root / '.lineage-source-fixes.json').write_text(json.dumps(record, indent=2) + '\n')
    print('Experimental Android 17 adaptations applied and recorded; compilation and handset behavior unverified.')


if __name__ == '__main__':
    try:
        apply(sys.argv[1])
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f'Cannot prepare experimental port: {error}')
