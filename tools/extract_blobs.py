#!/usr/bin/env python3
"""Extract selected, hash-pinned EROFS files; never mount or run target files.

The EROFS reader is an explicit host tool. Existing different files are never
overwritten. Core Android libraries are a source-build boundary, not blobs.
"""
import argparse
import collections
import concurrent.futures
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess

CORE = {
    'libc.so', 'libdl.so', 'libm.so', 'libc++.so', 'libbase.so',
    'libbinder.so', 'libbinder_ndk.so', 'libutils.so', 'libcutils.so',
    'liblog.so', 'libhidlbase.so', 'libhardware.so', 'libcrypto.so',
    'libssl.so', 'libz.so', 'libfmq.so', 'libprocessgroup.so',
    'libvndksupport.so', 'libselinux.so', 'libunwindstack.so',
    'liblzma.so', 'libpackagelistparser.so', 'libpcre2.so', 'libxml2.so',
}
PROGRAMS = [
    'vendor/bin/qseecomd', 'vendor/bin/ssgtzd',
    'vendor/bin/hw/android.hardware.security.keymint-service-qti',
    'vendor/bin/hw/android.hardware.gatekeeper-service-qti',
    'vendor/bin/hw/android.hardware.boot-service.qti',
    'vendor/bin/hw/android.hardware.health-service.qti',
    'odm/bin/hw/android.hardware.weaver-service.nxp',
    'odm/bin/hw/android.hardware.secure_element-service.qti',
    'odm/bin/hw/vendor.oplus.hardware.vibrator-service',
]
CONFIGS = [
    'vendor/etc/gpfspath_oem_config.xml', 'vendor/etc/hal_uuid_map_config.xml',
    'vendor/etc/ssg/ta_config.json', 'odm/etc/lra_model_0.conf',
    'vendor/etc/ueventd.rc', 'odm/etc/ueventd.rc', 'odm/etc/ueventd.reserve.rc',
    'vendor/etc/passwd', 'vendor/etc/group',
]
MANIFESTS = [
    'vendor/etc/vintf/manifest/android.hardware.security.keymint-service-qti.xml',
    'vendor/etc/vintf/manifest/boot-service.qti.xml',
    'vendor/etc/vintf/manifest/android.hardware.health-service.qti.xml',
    'odm/etc/vintf/manifest/android.hardware.weaver-service.nxp.xml',
    'odm/etc/vintf/manifest/secure_element-service.xml',
    'odm/etc/vintf/manifest/secure_element_omapi_service.xml',
    'odm/etc/vintf/manifest/manifest_oplus_weaver_aidl.xml',
    'odm/etc/vintf/manifest/vibrator-default.xml',
]
GRAPHICS = [
    'vendor/lib64/egl/libEGL_adreno.so',
    'vendor/lib64/egl/libGLESv1_CM_adreno.so',
    'vendor/lib64/egl/libGLESv2_adreno.so',
    'vendor/lib64/egl/eglSubDriverAndroid.so',
    'vendor/lib64/hw/gralloc.default.so',
    'vendor/lib64/hw/android.hardware.graphics.mapper@4.0-impl-qti-display.so',
    'vendor/bin/hw/vendor.qti.hardware.display.allocator-service',
]


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def clean(name):
    p = PurePosixPath(name)
    if p.is_absolute() or '..' in p.parts or '\0' in name:
        raise ValueError('Unsafe relative member: ' + name)
    return p.as_posix()


def save(path, data, executable=False, replace_generated=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError('Refusing output symlink: ' + str(path))
    if path.exists():
        if path.read_bytes() != data:
            if replace_generated:
                path.write_bytes(data)
                return
            raise ValueError('Refusing different existing file: ' + str(path))
        return
    with path.open('xb') as f:
        f.write(data)
    path.chmod(0o755 if executable else 0o644)


class Erofs:
    def __init__(self, images, tool):
        self.images, self.tool, self.dirs = images, tool, {}

    def run(self, volume, *options):
        result = subprocess.run([str(self.tool), *options,
                                 str(self.images / (volume + '.img'))],
                                capture_output=True, timeout=40)
        if b'read inode failed @' in result.stderr:
            raise FileNotFoundError(str((volume, options)))
        if result.returncode or b'<E>' in result.stderr:
            raise ValueError('EROFS read failed: ' + str((volume, options)))
        return result.stdout

    def ls(self, volume, directory):
        key = volume, directory
        if key not in self.dirs:
            try:
                out = self.run(volume, '--ls', '--path=/' + directory)
            except FileNotFoundError:
                self.dirs[key] = {}
                return self.dirs[key]
            self.dirs[key] = {m[3].decode(): int(m[2]) for line in out.splitlines()
                              if (m := re.fullmatch(rb'\s*(\d+)\s+(\d+)\s+(.+)', line))
                              and m[3] not in (b'.', b'..')}
        return self.dirs[key]

    def exists(self, name):
        volume, relative = clean(name).split('/', 1)
        p = PurePosixPath(relative)
        return self.ls(volume, str(p.parent)).get(p.name) == 1

    def read(self, name):
        volume, relative = clean(name).split('/', 1)
        if not self.exists(name):
            raise ValueError('Not a stock regular file: ' + name)
        info = self.run(volume, '--path=/' + relative)
        match = re.search(rb'^Size:\s*(\d+)\s+', info, re.MULTILINE)
        if not match or int(match[1]) > 128 * 1024 * 1024:
            raise ValueError('Invalid stock file size: ' + name)
        data = self.run(volume, '--cat', '--path=/' + relative)
        if len(data) != int(match[1]):
            raise ValueError('Truncated EROFS output: ' + name)
        return data

    def walk(self, volume, relative):
        for name, kind in sorted(self.ls(volume, relative).items()):
            child = relative + '/' + name
            if kind == 1:
                yield volume + '/' + child
            elif kind == 2:
                yield from self.walk(volume, child)


def needed(path):
    data = path.read_bytes()[:20]
    if not data.startswith(b'\x7fELF'):
        return None
    if data[:6] != b'\x7fELF\x02\x01' or data[18:20] != b'\xb7\x00':
        raise ValueError('Expected AArch64 ELF: ' + str(path))
    result = subprocess.run(['readelf', '-W', '-d', str(path)],
                            capture_output=True, check=True, timeout=20)
    return re.findall(r'\(NEEDED\).*?\[([^\]]+)\]', result.stdout.decode())


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--images', type=Path, required=True)
    ap.add_argument('--extraction', type=Path, required=True)
    ap.add_argument('--tool', type=Path, required=True)
    ap.add_argument('--tree', type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument('--update-generated', action='store_true',
                    help='replace only generated provenance/blobs.json and config/blobs-aera.mk')
    args = ap.parse_args()
    metadata = json.loads(args.extraction.read_text())
    selected = {x['partition']: x for x in metadata
                if x['partition'] in ('vendor', 'odm', 'system')}
    if set(selected) != {'vendor', 'odm', 'system'}:
        raise ValueError('Missing firmware hash records')
    def verify(item):
        volume, record = item
        path = args.images / (volume + '.img')
        actual = digest(path)
        if not record.get('manifest_hash_verified') or actual != record['sha256']:
            raise ValueError('Firmware digest mismatch: ' + volume)
        return {'partition': volume, 'bytes': path.stat().st_size, 'sha256': actual}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        source_images = list(pool.map(verify, selected.items()))
    reader = Erofs(args.images, args.tool)
    root = args.tree / 'recovery/root'
    files, edges, unresolved, boundaries = {}, [], [], set()
    def install(name, reason, group='common', destination=None):
        key = group, name
        if key in files:
            return files[key]
        if group == 'aera' and ('common', name) in files:
            return files['common', name]
        destination = destination or name
        base = root if group == 'common' else args.tree / 'profiles/aera/recovery/root'
        dest = base / clean(destination)
        data = reader.read(name)
        save(dest, data, '/bin/' in name)
        record = {'source_member': name, 'destination': str(dest.relative_to(args.tree)),
                  'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data),
                  'reason': reason, 'group': group}
        files[key] = record
        return record
    def closure(seeds, group):
        queue = collections.deque(seeds)
        visited = set()
        while queue:
            name = queue.popleft()
            if name in visited:
                continue
            visited.add(name)
            volume, relative = name.split('/', 1)
            destination = 'vendor/' + relative.removeprefix('system/') if volume == 'system' else name
            rec = install(name, 'selected service/library or DT_NEEDED closure', group, destination)
            libs = needed(args.tree / rec['destination'])
            rec['needed'] = libs
            if libs is None:
                raise ValueError('Non-ELF service/library selected: ' + name)
            for lib in libs:
                edge = {'caller': name, 'needed': lib, 'group': group}
                if '/' in lib or '\0' in lib:
                    raise ValueError('Unsafe DT_NEEDED')
                if lib in CORE:
                    edge['status'] = 'source_build_boundary'
                    boundaries.add(lib)
                else:
                    candidates = []
                    for v in dict.fromkeys([volume, 'vendor', 'odm', 'system']):
                        dirs = ['system/lib64', 'lib64'] if v == 'system' else ['lib64', 'lib64/hw', 'lib64/egl']
                        for directory in dirs:
                            candidate = v + '/' + directory + '/' + lib
                            if reader.exists(candidate):
                                candidates.append(candidate)
                    edge['candidates'] = candidates
                    if candidates:
                        edge['status'] = 'stock_candidate_not_runtime_resolution'
                        edge['selected'] = candidates[0]
                        queue.append(candidates[0])
                    else:
                        edge['status'] = 'missing_stock_provider'
                        unresolved.append(edge.copy())
                edges.append(edge)
            if len(visited) > 384:
                raise ValueError('Dependency closure exceeds review bound')
    closure(PROGRAMS, 'common')
    for name in CONFIGS + MANIFESTS:
        install(name, 'selected runtime configuration')
    # Gatekeeper is HIDL on this firmware and has no dedicated stock fragment.
    # Its authored manifest lives separately; never copy unrelated StrongBox HALs.
    for directory in ('etc/vibrator', 'etc/wave_lib'):
        for name in reader.walk('odm', directory):
            install(name, 'absolute-path vibrator resource')
    for volume in ('vendor', 'odm'):
        for name in sorted(reader.ls(volume, 'etc/init')):
            if any(x in name.lower() for x in ('keymint', 'gatekeeper', 'weaver', 'secure_element',
                                               'omapi', 'qseecomd', 'ssgtzd', 'vibrator',
                                               'android.hardware.boot-', 'android.hardware.health-')):
                member = volume + '/etc/init/' + name
                if reader.exists(member):
                    save(args.tree / 'provenance/stock-configs' / member, reader.read(member))
    closure(GRAPHICS, 'aera')
    for name in ('vendor/etc/vintf/manifest/vendor.qti.hardware.display.allocator-service.xml',
                 'vendor/etc/vintf/manifest/android.hardware.graphics.mapper-impl-qti-display.xml'):
        install(name, 'AERA graphics declaration', 'aera')
    for name in ('vendor/etc/init/vendor.qti.hardware.display.allocator-service.rc',):
        save(args.tree / 'provenance/stock-configs' / name, reader.read(name))
    for name in sorted(reader.ls('vendor', 'firmware')):
        if name.startswith(('gen70900_', 'gmu_gen70900', 'gen71100_')):
            install('vendor/firmware/' + name, 'Adreno firmware variants from this exact stock vendor', 'aera')
    # Install AERA ELF files through the native recovery/root overlay mechanism.
    # PRODUCT_COPY_FILES into bin/lib/lib64 would fail the build's ELF guard.
    rows = ['# Generated by tools/extract_blobs.py; included only by the AERA BoardConfig branch.\n',
            '# Both roots are required: common hardware first, then the AERA graphics profile.\n',
            'TARGET_RECOVERY_DEVICE_DIRS := $(DEVICE_PATH) $(DEVICE_PATH)/profiles/aera\n']
    save(args.tree / 'config/blobs-aera.mk', ''.join(rows).encode(),
         replace_generated=args.update_generated)
    report = {'source_images': source_images, 'host_reader_sha256': digest(args.tool),
              'files': sorted(files.values(), key=lambda x: (x['group'], x['destination'])),
              'edges': edges, 'core_source_build_boundaries': sorted(boundaries),
              'unresolved': unresolved,
              'limitations': ['DT_NEEDED candidates are not observed linker namespace/ABI resolution.',
                              'No target file executed; no mounts, ADB, build or credentials.',
                              'Current oki kernel ABI is unverified.',
                              'TA firmware is not copied from old Recovery; runtime modem mount is required.',
                              'Wi-Fi/audio/camera are not enabled by this initial bring-up.']}
    save(args.tree / 'provenance/blobs.json', (json.dumps(report, ensure_ascii=False, indent=2) + '\n').encode(),
         replace_generated=args.update_generated)
    print(json.dumps({'files': len(files), 'groups': dict(collections.Counter(x['group'] for x in files.values())),
                      'core_boundaries': len(boundaries), 'missing_stock_providers': unresolved}, ensure_ascii=False))
    if unresolved:
        raise SystemExit(2)


if __name__ == '__main__':
    main()
