#!/usr/bin/env python3
"""Offline tree inventory, source hashes, ELF structure and dependency checks.

This is deliberately not a final-image ABI or runtime decryption certificate.
It never connects to a phone or executes any ramdisk program.
"""
import argparse
import collections
import concurrent.futures
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
import struct
import subprocess


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def elf_header(data):
    if len(data) < 64 or data[:6] != b'\x7fELF\x02\x01':
        raise ValueError('Not an ELF64 little-endian object')
    typ, machine = struct.unpack_from('<HH', data, 16)
    phoff, = struct.unpack_from('<Q', data, 32)
    phentsize, phnum = struct.unpack_from('<HH', data, 54)
    if phnum and (phentsize < 56 or phoff + phnum * phentsize > len(data)):
        raise ValueError('Program header table outside file')
    interpreter = None
    dynamic = False
    for i in range(phnum):
        ptype, = struct.unpack_from('<I', data, phoff + i * phentsize)
        offset, = struct.unpack_from('<Q', data, phoff + i * phentsize + 8)
        size, = struct.unpack_from('<Q', data, phoff + i * phentsize + 32)
        if offset + size > len(data):
            raise ValueError('Program segment outside file')
        if ptype == 2:
            dynamic = True
        if ptype == 3:
            raw = data[offset:offset + size]
            head, separator, tail = raw.partition(b'\0')
            if not separator or not head or any(tail):
                raise ValueError('Invalid/non-zero-padded PT_INTERP')
            interpreter = head.decode('utf-8')
            if not interpreter.startswith('/') or '..' in PurePosixPath(interpreter).parts:
                raise ValueError('Unsafe PT_INTERP')
    return {'elf_type': typ, 'machine': machine, 'interpreter': interpreter,
            'has_dynamic_segment': dynamic}


def inspect_elf(item):
    name, path = item
    data = path.read_bytes()
    firmware = '/firmware/' in name
    if firmware:
        result = subprocess.run(['readelf', '-W', '-h', '-l', str(path)],
                                capture_output=True, timeout=20)
        if result.returncode:
            raise ValueError('Firmware ELF header/program parse failed: ' + name)
        return {'path': name, 'sha256': hashlib.sha256(data).hexdigest(),
                'classification': 'firmware_elf_not_android_userspace',
                'readelf_header_and_segments': result.stdout.decode()}
    info = elf_header(data)
    if info['machine'] != 183 or info['elf_type'] not in (1, 2, 3):
        raise ValueError('Expected AArch64 ET_REL/ET_EXEC/ET_DYN: ' + name)
    info.update({'path': name, 'sha256': hashlib.sha256(data).hexdigest()})
    if info['elf_type'] == 1:
        info['classification'] = 'kernel_module'
        return info
    result = subprocess.run(['readelf', '-W', '-d', '--dyn-syms', '--version-info', str(path)],
                            capture_output=True, timeout=20)
    if result.returncode or b'Error:' in result.stderr:
        raise ValueError('Userspace dynamic/symbol parse failed: ' + name)
    text = result.stdout.decode()
    info['classification'] = 'android_userspace'
    info['needed'] = re.findall(r'\(NEEDED\).*?\[([^\]]+)\]', text)
    soname = re.search(r'\(SONAME\).*?\[([^\]]+)\]', text)
    info['soname'] = soname[1] if soname else path.name
    imported, exported = [], []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 8 or not re.fullmatch(r'\d+:', fields[0]):
            continue
        if fields[4] not in ('GLOBAL', 'WEAK'):
            continue
        if fields[6] == 'UND' and fields[4] == 'GLOBAL':
            imported.append(fields[7])
        elif fields[6] != 'UND' and fields[5] in ('DEFAULT', 'PROTECTED'):
            exported.append(fields[7])
    info['strong_imports'] = sorted(set(imported))
    info['exports'] = sorted(set(exported))
    return info


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--tree', type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument('--report', type=Path, required=True)
    args = ap.parse_args()
    root = args.tree
    errors, warnings = [], []
    inventory, elfs = [], []
    for p in sorted(root.rglob('*')):
        rel = p.relative_to(root).as_posix()
        if '__pycache__' in p.parts or '.git' in p.parts or rel.startswith('reports/'):
            continue
        mode = p.lstat().st_mode
        if stat.S_ISLNK(mode):
            inventory.append({'path': rel, 'type': 'symlink', 'target': p.readlink().as_posix()})
        elif stat.S_ISREG(mode):
            rec = {'path': rel, 'type': 'file', 'bytes': p.stat().st_size,
                   'mode': oct(stat.S_IMODE(mode)), 'sha256': digest(p)}
            inventory.append(rec)
            if rel.startswith(('recovery/root/', 'profiles/aera/recovery/root/')):
                with p.open('rb') as f:
                    if f.read(4) == b'\x7fELF':
                        elfs.append((rel, p))
    required = ['AndroidProducts.mk', 'BoardConfig.mk', 'twrp_OP5D2BL1.mk', 'device-OP5D2BL1.mk',
                'aera_OP5D2BL1.mk', 'vendorsetup.sh', 'recovery.fstab', 'vendor.prop',
                'provenance/modules.json', 'provenance/blobs.json', 'provenance/firmware.json',
                'provenance/extra-modules.json', 'provenance/source-pins.json',
                'provenance/integration-source-evidence.json', 'README.md', 'docs/SOURCES.md',
                'docs/VALIDATION.md', 'docs/INTEGRATION.md', 'config/blobs-aera.mk',
                'profiles/aera/recovery/root/vendor/etc/init/ace5-allocator.rc',
                'recovery/root/vendor/etc/passwd', 'recovery/root/vendor/etc/group',
                'recovery/root/init.recovery.qcom.rc', 'recovery/root/init.recovery.ace5.services.rc']
    for name in required:
        if not (root / name).is_file():
            errors.append('Missing required tree file: ' + name)
    for name in ('blobs.json', 'firmware.json'):
        manifest = json.loads((root / 'provenance' / name).read_text())
        records = manifest.get('files', manifest.get('selected_ramdisk_files', []))
        for rec in records:
            p = root / rec['destination']
            if p.is_symlink() or not p.is_file() or digest(p) != rec['sha256']:
                errors.append('Source-inventory mismatch: ' + rec['destination'])
    blobs = json.loads((root / 'provenance/blobs.json').read_text())
    if blobs['unresolved']:
        errors.append('Unresolved proprietary dependency candidates')
    props = (root / 'vendor.prop').read_text()
    if any(line.strip().startswith('ro.vendor.build.version.sdk=') for line in props.splitlines()):
        errors.append('Local vendor SDK overrides build-generated property')
    if (root / 'profiles/aera/root').exists():
        errors.append('Obsolete AERA profile layout remains')
    if 'ro.crypto.metadata_init_delete_all_keys.enabled=false' not in props:
        errors.append('Missing metadata key-preservation property')
    crypto = (root / 'config/crypto.mk').read_text()
    if '2099-' in crypto or '99.87.36' in crypto:
        errors.append('Fabricated firmware anti-rollback values')
    fstab = (root / 'recovery.fstab').read_text()
    if any(x in fstab for x in ('formattable', ',check,', ',resize,')):
        # Ignore the explanatory comments.
        if any(any(x in line.split()[-1].split(',') for x in ('formattable', 'check', 'resize'))
               for line in fstab.splitlines() if line and not line.startswith('#')):
            errors.append('Automatic format/check/resize flag present')
    for expected in ('fileencryption=aes-256-xts:aes-256-cts:v2+inlinecrypt_optimized+wrappedkey_v0',
                     'keydirectory=/metadata/vold/metadata_encryption',
                     'metadata_encryption=aes-256-xts:wrappedkey_v0', 'ro,noload'):
        if expected not in fstab:
            errors.append('Missing stock encryption/mount setting: ' + expected)
    for p in root.rglob('*.sh'):
        if 'provenance' in p.parts:
            continue
        result = subprocess.run(['bash', '-n', str(p)], capture_output=True, timeout=10)
        if result.returncode:
            errors.append('Shell syntax: ' + str(p.relative_to(root)))
    linker = root / 'recovery/root/sbin/linker64'
    if not linker.is_symlink() or str(linker.readlink()) != '/system/bin/linker64':
        errors.append('Missing exact bootstrap-linker compatibility symlink')
    parsed = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(inspect_elf, x): x[0] for x in elfs}
        for future in concurrent.futures.as_completed(futures):
            try:
                parsed.append(future.result())
            except Exception as exc:
                errors.append(futures[future] + ': ' + str(exc))
    parsed.sort(key=lambda x: x['path'])
    boundaries = set(blobs['core_source_build_boundaries'])
    profiles = {}
    for profile in ('orangefox', 'aera'):
        selected = [x for x in parsed if x['classification'] == 'android_userspace'
                    and (profile == 'aera' or x['path'].startswith('recovery/root/'))]
        providers = collections.defaultdict(list)
        for x in selected:
            providers[x['soname']].append(x)
        missing = []
        interpreter_boundaries = set()
        for x in selected:
            for lib in x['needed']:
                if lib not in providers and lib not in boundaries:
                    missing.append({'caller': x['path'], 'needed': lib})
            if x['interpreter']:
                interpreter_boundaries.add(x['interpreter'])
        errors.extend(profile + ': missing DT_NEEDED ' + str(x) for x in missing)
        collisions = {k: [x['path'] for x in v] for k, v in providers.items()
                      if len({x['sha256'] for x in v}) > 1}
        if collisions:
            warnings.append(profile + ': distinct packaged providers require namespace review: ' + str(list(collisions)))
        profiles[profile] = {'userspace_elf_count': len(selected), 'missing_packaged_or_declared_source_libraries': missing,
                             'source_built_interpreters_required': sorted(interpreter_boundaries),
                             'different_byte_soname_collisions': collisions,
                             'strong_symbol_and_version_resolution': 'deferred until built runtime libraries are present'}
    for rel in ('recovery/root/init.recovery.qcom.rc', 'recovery/root/init.recovery.ace5.services.rc'):
        for target in re.findall(r'^import\s+(\S+)', (root / rel).read_text(), re.MULTILINE):
            if '$' not in target and not (root / 'recovery/root' / target.lstrip('/')).is_file():
                errors.append('Missing explicit init import: ' + target)
    inherited_missing_ueventd_imports = []
    for rel in ('ueventd.qcom.rc', 'system/etc/ueventd.rc', 'vendor/etc/ueventd.rc',
                'odm/etc/ueventd.rc', 'odm/etc/ueventd.reserve.rc'):
        path = root / 'recovery/root' / rel
        if not path.is_file():
            errors.append('Missing selected ueventd rules: ' + rel)
            continue
        for target in re.findall(r'^import\s+(/\S+)', path.read_text(), re.MULTILINE):
            if '$' in target or (root / 'recovery/root' / target.lstrip('/')).is_file():
                continue
            if rel in ('ueventd.qcom.rc', 'vendor/etc/ueventd.rc') and target == '/vendor/etc/ueventd.qcom.userdebug.rc':
                inherited_missing_ueventd_imports.append({'rules': rel, 'target': target})
            else:
                errors.append('Missing ueventd import: ' + rel + ' -> ' + target)
    if inherited_missing_ueventd_imports:
        warnings.append('Two inherited stock ueventd imports reference absent /vendor/etc/ueventd.qcom.userdebug.rc; no replacement rules supplied.')
    warnings += [
        'The user supplied only oki / 6.1.141, not an exact boot image or KMI/CRC configuration.',
        'Firmware-file SPL 2026-08-01 differs from historical runtime SPL 2026-11-01.',
        'No build, final image, service registration, hardware initialization or credential decryption tested.',
        'Platform libraries and interpreters are explicit build boundaries, not silently assumed present.',
        'DT_NEEDED names do not model runtime namespaces, dlopen or symbol-version satisfaction.',
    ]
    report = {'status': 'FAIL' if errors else 'TREE_CHECKS_PASS_WITH_BUILD_BOUNDARIES',
              'ready_to_flash': False, 'compiled': False, 'phone_accessed': False,
              'errors': errors, 'warnings': warnings, 'profiles': profiles,
              'inherited_missing_ueventd_imports': inherited_missing_ueventd_imports,
              'counts': {'regular_files': sum(x['type'] == 'file' for x in inventory),
                         'symlinks': sum(x['type'] == 'symlink' for x in inventory),
                         'elf_classifications': dict(collections.Counter(x['classification'] for x in parsed))},
              'source_build_boundaries': sorted(boundaries), 'elf_inventory': parsed,
              'file_inventory': inventory}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    if args.report.is_symlink():
        raise ValueError('Refusing report symlink')
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({k: report[k] for k in ('status', 'counts', 'errors', 'profiles')}, ensure_ascii=False))
    if errors:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
