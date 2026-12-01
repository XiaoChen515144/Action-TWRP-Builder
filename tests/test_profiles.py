import ast
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Profiles(unittest.TestCase):
    def parse(self, variant):
        with tempfile.TemporaryDirectory(prefix='ace5-profile-', dir='/tmp/opencode') as name:
            stage = Path(name)
            device = stage / 'device/oneplus/OP5D2BL1'
            device.parent.mkdir(parents=True)
            device.symlink_to(ROOT, target_is_directory=True)
            recovery = stage / 'bootable/recovery'
            recovery.mkdir(parents=True)
            marker = 'aera_config.mk' if variant == 'aera' else 'orangefox.mk'
            (recovery / marker).write_text('# Empty source-identity marker for parsing local configuration only.\n')
            (stage / 'Makefile').write_text(
                'inherit-product = $(eval include $(1))\n'
                'include device/oneplus/OP5D2BL1/device-OP5D2BL1.mk\n'
                'include device/oneplus/OP5D2BL1/BoardConfig.mk\n'
                '$(info MODULES=$(words $(subst ",,$(TW_LOAD_VENDOR_MODULES))))\n'
                '$(info MODULE_NAMES=$(TW_LOAD_VENDOR_MODULES))\n'
                '$(info AERA_MODULES=$(AERA_LOAD_VENDOR_MODULES))\n'
                '$(info COPY_FILES=$(PRODUCT_COPY_FILES))\n'
                '$(info DEVICE_DIRS=$(TARGET_RECOVERY_DEVICE_DIRS))\n'
                '$(info AERA_CRYPTO=$(AERA_INCLUDE_CRYPTO))\n'
                '$(info EXCLUDE_KERNEL=$(BOARD_EXCLUDE_KERNEL_FROM_RECOVERY_IMAGE))\n'
                'all:;@:\n')
            result = subprocess.run(['make', '--no-print-directory', '-s'], cwd=stage,
                                    capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            values = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
            for mapping in values['COPY_FILES'].split():
                source, destination = mapping.split(':')[:2]
                self.assertTrue((stage / source).is_file(), source)
                self.assertTrue(destination.startswith('recovery/root/'), destination)
                if {'bin', 'lib', 'lib64'}.intersection(Path(destination).parts):
                    with (stage / source).open('rb') as stream:
                        self.assertNotEqual(stream.read(4), b'\x7fELF', source)
            directories = values['DEVICE_DIRS'].split() or ['device/oneplus/OP5D2BL1']
            installed = {}
            for directory in directories:
                overlay = stage / directory / 'recovery/root'
                self.assertTrue(overlay.is_dir(), str(overlay))
                for path in overlay.rglob('*'):
                    if path.is_symlink() or path.is_file():
                        relative = path.relative_to(overlay).as_posix()
                        self.assertNotIn(relative, installed, 'Unreviewed overlay collision: ' + relative)
                        installed[relative] = path.resolve() if not path.is_symlink() else path
            for record in json.loads((ROOT / 'provenance/blobs.json').read_text())['files']:
                if record['group'] == 'aera' and variant != 'aera':
                    continue
                source = ROOT / record['destination']
                prefix = 'recovery/root/' if record['group'] == 'common' else 'profiles/aera/recovery/root/'
                self.assertTrue(record['destination'].startswith(prefix), record['destination'])
                target = record['destination'].removeprefix(prefix)
                self.assertIn(target, installed, target)
                self.assertEqual(installed[target], source.resolve())
            values['OVERLAY_FILES'] = installed
            self.assertEqual(values['EXCLUDE_KERNEL'], 'true')
            self.assertGreaterEqual(int(values['MODULES']), 457)
            env = os.environ.copy()
            env.pop('FOX_BUILD_DEVICE', None)
            env.pop('AERA_BUILD_DEVICE', None)
            env.pop('FOX_AB_DEVICE', None)
            env.pop('AERA_AB_DEVICE', None)
            env.pop('AERA_BUILD_TYPE', None)
            env['AERA_BUILD_DEVICE' if variant == 'aera' else 'FOX_BUILD_DEVICE'] = 'OP5D2BL1'
            query = 'source "$1"; printf "%s|%s|%s" "${AERA_AB_DEVICE:-}" "${FOX_AB_DEVICE:-}" "${AERA_BUILD_TYPE:-}"'
            result = subprocess.run(['bash', '-c', query, 'profile-check', str(ROOT / 'vendorsetup.sh')],
                                    cwd=stage, env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, '1||Alpha' if variant == 'aera' else '|1|')
            return values

    def test_orangefox_has_no_aera_runtime(self):
        values = self.parse('orangefox')
        self.assertEqual(values['COPY_FILES'], '')
        self.assertEqual(values['DEVICE_DIRS'], '')
        self.assertEqual(values['AERA_CRYPTO'], '')
        self.assertIn('init.recovery.qcom.rc', values['OVERLAY_FILES'])
        self.assertNotIn('vendor/lib64/egl/libEGL_adreno.so', values['OVERLAY_FILES'])
        self.assertNotIn('vendor/etc/init/ace5-allocator.rc', values['OVERLAY_FILES'])

    def test_aera_has_graphics_and_native_crypto(self):
        values = self.parse('aera')
        self.assertEqual(values['COPY_FILES'], '')
        self.assertEqual(values['DEVICE_DIRS'].split(),
                         ['device/oneplus/OP5D2BL1', 'device/oneplus/OP5D2BL1/profiles/aera'])
        self.assertIn('vendor/lib64/egl/libEGL_adreno.so', values['OVERLAY_FILES'])
        self.assertIn('vendor/etc/init/ace5-allocator.rc', values['OVERLAY_FILES'])
        self.assertIn('init.recovery.qcom.rc', values['OVERLAY_FILES'])
        self.assertEqual(values['AERA_CRYPTO'], 'true')

    def test_aera_module_list_survives_compiler_flags(self):
        values = self.parse('aera')
        compiler = shutil.which('clang++') or shutil.which('c++')
        self.assertIsNotNone(compiler, 'A C++ preprocessor is required for the module flag check')
        # Pinned AERA Android.mk emits this -D flag directly; its module loader
        # stringifies the macro with EXPAND before splitting it on spaces.
        command = (shlex.quote(compiler)
                   + ' -E -P -x c++ -DTW_LOAD_VENDOR_MODULES='
                   + values['AERA_MODULES'] + ' -')
        source = ('#define STRINGIFY_INNER(value) #value\n'
                  '#define EXPAND(value) STRINGIFY_INNER(value)\n'
                  'EXPAND(TW_LOAD_VENDOR_MODULES)\n')
        result = subprocess.run(['bash', '-c', command], input=source,
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr[:2000])
        self.assertEqual(ast.literal_eval(result.stdout.strip()).split(),
                         values['MODULE_NAMES'].split())

    def test_vendor_properties_do_not_override_generated_sdk(self):
        keys = [line.split('=', 1)[0].strip() for line in (ROOT / 'vendor.prop').read_text().splitlines()
                if line.strip() and not line.lstrip().startswith('#')]
        self.assertNotIn('ro.vendor.build.version.sdk', keys)
        self.assertEqual(len(keys), len(set(keys)))


if __name__ == '__main__':
    unittest.main()
