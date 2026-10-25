import importlib.util
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('source_fixes_24', ROOT / 'scripts/source_fixes_24.py')
fixes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixes)


class ExperimentalPortTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / '.lineage-profile').write_text('realme6-24\n')
        self.originals = {
            fixes.COMMON + '/BoardConfigCommon.mk': 'TARGET_KERNEL_CONFIG := RM6785_defconfig\n'
                '$(call soong_config_set,mediatek_vibrator,supports_effects,true)\n'
                'TARGET_KERNEL_ADDITIONAL_FLAGS := HOSTCFLAGS="-fuse-ld=lld -Wno-unused-command-line-argument"\n',
            fixes.COMMON + '/BoardConfigLineage.mk': '# VINTF\n'
                'DEVICE_FRAMEWORK_COMPATIBILITY_MATRIX_FILE += \\\n    vendor/lineage/config/device_framework_matrix.xml\n',
            fixes.COMMON + '/RM6785.mk': '# original device configuration\n',
            fixes.COMMON + '/vndk/Android.bp': '// old libui provider\n',
            fixes.VENDOR + '/Android.bp': 'cc_prebuilt_library_shared {\n'
                '\tname: "libmnl",\n\tsoc_specific: true,\n'
                '\tsrcs: ["proprietary/vendor/lib/libmnl.so"],\n}\n'
                'cc_prebuilt_binary {\n\tname: "mnld",\n'
                '\tshared_libs: ["libmnl", "libcurl"],\n}\n'
                'cc_prebuilt_library_shared {\n\tname: "libsink",\n'
                '\tsrcs: ["proprietary/system_ext/lib64/libsink.so"],\n'
                '\tsystem_ext_specific: true,\n}\n',
            fixes.VENDOR + '/RM6785-common-vendor.mk': 'PRODUCT_PACKAGES += \\\n    libmnl \\\n    libsink \\\n    mnld\n',
            'kernel/realme/mt6785/arch/arm64/configs/RM6785_defconfig':
                '# CONFIG_MEMCG is not set\n# CONFIG_PSI is not set\nCONFIG_F2FS_FS=y\nCONFIG_USERFAULTFD=y\n',
        }
        for name in fixes.LEGACY_HIDL:
            self.originals[fixes.VENDOR + '/Android.bp'] += (
                f'cc_prebuilt_library_shared {{\n\tname: "{name}",\n'
                f'\tsrcs: ["proprietary/vendor/lib64/{name}.so"],\n'
                '\tsoc_specific: true,\n}\n')
            self.originals[fixes.VENDOR + '/RM6785-common-vendor.mk'] += f'    {name} \\\n'
        self.originals[fixes.VENDOR + '/Android.bp'] += (
            'cc_prebuilt_binary {\n\tname: "legacy-client",\n\tshared_libs: ['
            + ', '.join(f'"{name}"' for name in fixes.LEGACY_HIDL) + '],\n}\n')
        tool = self.root / 'prebuilts/extract-tools/linux-x86/bin/patchelf-0_17_2'
        tool.parent.mkdir(parents=True)
        tool.touch()
        self.real_run = subprocess.run
        for relative, text in self.originals.items():
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        for filename, target in fixes.LINKS.items():
            path = self.root / fixes.COMMON / 'vndk' / target
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'VNDK fixture')
        self.addCleanup(mock.patch.stopall)
        self.revisions = mock.patch.object(fixes.subprocess, 'check_output', side_effect=self.revision).start()
        mock.patch.object(fixes.subprocess, 'run', side_effect=self.upstream).start()

    def revision(self, args, **kwargs):
        relative = str(Path(args[2]).relative_to(self.root))
        return fixes.PINS[relative] + '\n'

    def upstream(self, args, **kwargs):
        if args[0].endswith('patchelf-0_17_2'):
            return subprocess.CompletedProcess(args, 0)
        if args[:3] == ['git', 'diff', '--no-index']:
            return self.real_run(args, **kwargs)
        repo = str(Path(args[2]).relative_to(self.root))
        relative = repo + '/' + args[-1].removeprefix('HEAD:')
        content = self.originals.get(relative)
        return subprocess.CompletedProcess(args, 0 if content is not None else 128,
                                           stdout=content.encode() if content is not None else b'')

    def test_adaptations_preserve_filesystems_and_are_reproducible(self):
        fixes.apply(self.root)
        patch = (self.root / '.lineage-source-fixes.patch').read_bytes()
        record = (self.root / '.lineage-source-fixes.json').read_bytes()
        fixes.apply(self.root)
        self.assertEqual(patch, (self.root / '.lineage-source-fixes.patch').read_bytes())
        self.assertEqual(record, (self.root / '.lineage-source-fixes.json').read_bytes())
        config = (self.root / 'kernel/realme/mt6785/arch/arm64/configs/RM6785_defconfig').read_text()
        for setting in ['MEMCG', 'PSI', 'F2FS_FS', 'USERFAULTFD']:
            self.assertIn(f'CONFIG_{setting}=y', config)
        for filename in fixes.LINKS:
            self.assertTrue((self.root / fixes.COMMON / 'vndk' / filename).is_file())
        self.assertTrue((self.root / 'hardware/mediatek/aidl/usb-legacy/Usb.cpp').is_file())
        mk = (self.root / fixes.COMMON / 'RM6785.mk').read_text()
        self.assertEqual(mk.count('soong_config_set,mediatek_gadget,use_custom_usb_gadget_rc,true'), 1)

    def test_gps_module_does_not_replace_platform_netlink_library(self):
        fixes.apply(self.root)
        bp = (self.root / fixes.VENDOR / 'Android.bp').read_text()
        self.assertIn('name: "libmnl_mtk",\n\tstem: "libmnl",', bp)
        self.assertIn('"proprietary/vendor/lib/libmnl.so"', bp)
        self.assertIn('shared_libs: ["libmnl_mtk", "libcurl"]', bp)
        self.assertNotIn('name: "libmnl",', bp)
        mk = (self.root / fixes.VENDOR / 'RM6785-common-vendor.mk').read_text()
        self.assertIn('\n    libmnl_mtk \\\n', mk)
        self.assertNotIn('\n    libmnl \\\n', mk)

    def test_upgrades_recorded_string_settings_to_boolean_select_inputs(self):
        fixes.apply(self.root)
        record_path = self.root / '.lineage-source-fixes.json'
        record = json.loads(record_path.read_text())
        for entry in record['fixes']:
            if entry['path'] in (fixes.COMMON + '/BoardConfigCommon.mk', fixes.COMMON + '/RM6785.mk'):
                path = self.root / entry['path']
                path.write_text(path.read_text().replace('soong_config_set_bool,', 'soong_config_set,'))
                entry['after_sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
        record_path.write_text(json.dumps(record))
        fixes.apply(self.root)
        board = (self.root / fixes.COMMON / 'BoardConfigCommon.mk').read_text()
        self.assertIn('$(call soong_config_set_bool,mediatek_vibrator,supports_effects,true)', board)
        mk = (self.root / fixes.COMMON / 'RM6785.mk').read_text()
        for setting in ('use_pre_u_qpr2_struct', 'use_pre_baklava_qpr0_struct'):
            self.assertEqual(mk.count(f'$(call soong_config_set_bool,mediatek_wifi_hal,{setting},true)'), 1)
            self.assertNotIn(f'$(call soong_config_set,mediatek_wifi_hal,{setting},true)', mk)

    def test_uses_packaged_lineage_matrix_and_preserves_device_matrix(self):
        path = self.root / fixes.COMMON / 'device_framework_matrix.xml'
        content = '<compatibility-matrix version="2.0" type="framework"/>\n'
        path.write_text(content)
        fixes.apply(self.root)
        board = (self.root / fixes.COMMON / 'BoardConfigLineage.mk').read_text()
        self.assertNotIn('vendor/lineage/config/device_framework_matrix.xml', board)
        self.assertIn('framework_compatibility_matrix.lineage.xml', board)
        self.assertEqual(path.read_text(), content)

    def test_refuses_wrong_tree_or_revision_before_writing(self):
        (self.root / '.lineage-profile').write_text('realme6\n')
        with self.assertRaisesRegex(ValueError, 'separate realme6-24'):
            fixes.apply(self.root)
        (self.root / '.lineage-profile').write_text('realme6-24\n')
        self.revisions.side_effect = None
        self.revisions.return_value = 'wrong-revision\n'
        with self.assertRaisesRegex(ValueError, 'Unexpected source revision'):
            fixes.apply(self.root)
        for relative, text in self.originals.items():
            self.assertEqual((self.root / relative).read_text(), text)

    def test_sink_module_keeps_its_filename_and_partition(self):
        fixes.apply(self.root)
        bp = (self.root / fixes.VENDOR / 'Android.bp').read_text()
        self.assertIn('name: "libsink_mtk",\n\tstem: "libsink",', bp)
        self.assertIn('"proprietary/system_ext/lib64/libsink.so"', bp)
        self.assertIn('system_ext_specific: true', bp)
        self.assertNotIn('name: "libsink",', bp)
        mk = (self.root / fixes.VENDOR / 'RM6785-common-vendor.mk').read_text()
        self.assertIn('\n    libsink_mtk \\\n', mk)

    def test_legacy_hidl_modules_keep_filenames_and_vendor_dependencies(self):
        fixes.apply(self.root)
        bp = (self.root / fixes.VENDOR / 'Android.bp').read_text()
        mk = (self.root / fixes.VENDOR / 'RM6785-common-vendor.mk').read_text()
        for name in fixes.LEGACY_HIDL:
            self.assertIn(f'name: "{name}_mtk",\n\tstem: "{name}",', bp)
            self.assertIn(f'"proprietary/vendor/lib64/{name}.so"', bp)
            self.assertNotIn(f'name: "{name}",', bp)
            self.assertIn(f'\n    {name}_mtk \\\n', mk)
        client = bp.split('name: "legacy-client"')[1]
        for name in fixes.LEGACY_HIDL:
            self.assertIn(f'"{name}_mtk"', client)
            self.assertNotIn(f'"{name}"', client)

    def test_upgrades_recorded_adaptations_but_rejects_unrecorded_edits(self):
        fixes.apply(self.root)
        record_path = self.root / '.lineage-source-fixes.json'
        record = json.loads(record_path.read_text())
        for entry in record['fixes']:
            if entry['path'].startswith(fixes.VENDOR + '/'):
                path = self.root / entry['path']
                text = path.read_text().replace(
                    '\tname: "libsink_mtk",\n\tstem: "libsink",\n', '\tname: "libsink",\n')
                text = text.replace('\n    libsink_mtk \\\n', '\n    libsink \\\n')
                path.write_text(text)
                entry['after_sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
        record_path.write_text(json.dumps(record))
        fixes.apply(self.root)
        bp_path = self.root / fixes.VENDOR / 'Android.bp'
        self.assertIn('name: "libsink_mtk"', bp_path.read_text())
        bp_path.write_text(bp_path.read_text() + '// unrecorded local edit\n')
        with self.assertRaisesRegex(ValueError, 'Conflicting local source'):
            fixes.apply(self.root)

    def test_missing_snapshot_and_local_conflicts_do_not_partially_patch(self):
        filename, target = next(iter(fixes.LINKS.items()))
        path = self.root / fixes.COMMON / 'vndk' / target
        path.unlink()
        with self.assertRaisesRegex(ValueError, 'Missing pinned v30'):
            fixes.apply(self.root)
        path.write_bytes(b'VNDK fixture')
        (self.root / fixes.COMMON / 'vndk/Android.bp').write_text('// local work\n')
        with self.assertRaisesRegex(ValueError, 'Conflicting local source'):
            fixes.apply(self.root)
        self.assertEqual((self.root / fixes.COMMON / 'BoardConfigCommon.mk').read_text(),
                         self.originals[fixes.COMMON + '/BoardConfigCommon.mk'])
