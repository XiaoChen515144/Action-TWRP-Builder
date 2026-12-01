#!/usr/bin/env python3
"""Generate Ace 5 recovery fstab/services and extract selected boot resources."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
from android_boot import boot_ramdisk, vendor_boot_ramdisk
from extract_blobs import digest, save


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--artifacts', type=Path, required=True)
    ap.add_argument('--extraction', type=Path, required=True)
    ap.add_argument('--filesystem-inventory', type=Path, required=True)
    ap.add_argument('--tree', type=Path, default=Path(__file__).resolve().parents[1])
    args = ap.parse_args()
    source = {x['partition']: x for x in json.loads(args.extraction.read_text())}
    sources = []
    for name in ('boot', 'init_boot', 'recovery', 'vendor_boot', 'dtbo'):
        p = args.artifacts / (name + '.img')
        actual = digest(p)
        if not source[name].get('manifest_hash_verified') or actual != source[name]['sha256']:
            raise ValueError('Source hash mismatch: ' + name)
        sources.append({'partition': name, 'sha256': actual, 'bytes': p.stat().st_size})
    fs, layout = boot_ramdisk(args.artifacts / 'recovery.img')
    root = args.tree / 'recovery/root'
    extracted = []
    for name, (mode, data) in fs.items():
        if (name.startswith('vendor/firmware/tp/23851/') and name.endswith('.img')) or name in ('system/etc/ueventd.rc', 'ueventd.qcom.rc'):
            if not stat.S_ISREG(mode):
                raise ValueError('Expected regular firmware/configuration')
            original_hash = hashlib.sha256(data).hexdigest()
            if name == 'system/etc/ueventd.rc':
                save(args.tree / 'provenance/stock-configs/recovery' / name, data)
                data = data.replace(b'import /odm/etc/ueventd.wifi.rc\n', b'')
            save(root / name, data)
            extracted.append({'source_member': name, 'destination': 'recovery/root/' + name,
                              'source_sha256': original_hash,
                              'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)})
    raw_fstab = fs['etc/recovery.fstab'][1]
    save(args.tree / 'provenance/stock-configs/recovery/etc/recovery.fstab', raw_fstab)
    source_text = raw_fstab.decode()
    vendor_fs = vendor_boot_ramdisk(args.artifacts / 'vendor_boot.img')
    vendor_fstab = vendor_fs['first_stage_ramdisk/fstab.qcom'][1]
    save(args.tree / 'provenance/stock-configs/vendor_boot/first_stage_ramdisk/fstab.qcom', vendor_fstab)
    source_text += '\n' + vendor_fstab.decode()
    dyn = json.loads(args.filesystem_inventory.read_text())['dynamic_partitions']
    logical = dyn['groups'][0]['partitions']
    rows = ['# Derived from this exact stock recovery fstab; see provenance/firmware.json.\n',
            '# No automatic format/check/resize or first-stage mounting of ROM partitions.\n',
            '# source mount_point fs_type mount_flags fs_mgr_flags\n']
    found = set()
    for line in source_text.splitlines():
        words = line.split()
        if not words or words[0].startswith('#') or len(words) != 5:
            continue
        device, mount, fstype, options, flags = words
        if device in logical and fstype == 'erofs' and device not in found:
            mount = '/system_root' if device == 'system' else mount
            rows.append(f'{device} {mount} erofs ro wait,slotselect,logical\n')
            found.add(device)
        elif mount in ('/data', '/metadata') and not any(row.split()[1:2] == [mount] for row in rows):
            kept = [x for x in flags.split(',') if x not in ('formattable', 'check', 'resize', 'first_stage_mount')]
            rows.append(' '.join([device, mount, fstype, options, ','.join(kept)]) + '\n')
    if found != set(logical):
        raise ValueError('Logical partition coverage differs from payload manifest')
    rows += [
        '/dev/block/bootdevice/by-name/persist /persist ext4 ro,noload wait\n',
        '/dev/block/bootdevice/by-name/modem /vendor/firmware_mnt vfat ro wait,slotselect\n',
    ]
    for name in ('boot', 'init_boot', 'vendor_boot', 'recovery', 'dtbo', 'vbmeta', 'vbmeta_system', 'vbmeta_vendor'):
        rows.append(f'/dev/block/by-name/{name} /{name} emmc defaults slotselect\n')
    rows.append('/dev/block/by-name/misc /misc emmc defaults defaults\n')
    save(args.tree / 'recovery.fstab', ''.join(rows).encode())
    flags = ['# TWRP v1 overrides for display/backup; no automatic format operation.\n',
             '/data f2fs /dev/block/bootdevice/by-name/userdata flags=display="Data";backup=1;userdataencryptbackup=1\n',
             '/metadata f2fs /dev/block/by-name/metadata flags=display="Metadata";backup=1\n',
             '/persist ext4 /dev/block/bootdevice/by-name/persist flags=display="Persist";fsflags="ro,noload"\n']
    for name in ('boot', 'init_boot', 'vendor_boot', 'recovery', 'dtbo', 'vbmeta', 'vbmeta_system', 'vbmeta_vendor'):
        flags.append(f'/{name} emmc /dev/block/by-name/{name} flags=display="{name}";backup=1;slotselect\n')
    save(root / 'system/etc/twrp.flags', ''.join(flags).encode())

    wanted = {'vendor.qseecomd', 'vendor.ssgtzd', 'vendor.keymint-qti',
              'vendor.gatekeeper_default', 'vendor.secure_element', 'vendor.weaver_nxp',
              'vendor.boot-qti', 'vendor.health-default', 'vendor.oplus.vibrator'}
    services = []
    adaptations = []
    for p in sorted((args.tree / 'provenance/stock-configs').glob('*/etc/init/*.rc')):
        text = p.read_text()
        blocks = re.finditer(r'^service\s+(\S+)\s+([^\n]+)\n((?:[ \t].*\n|\n|#[^\n]*\n)*)', text, re.MULTILINE)
        for match in blocks:
            name, command, body = match.groups()
            if name not in wanted:
                continue
            if name in {x[0] for x in services}:
                raise ValueError('Duplicate chosen stock service: ' + name)
            options = []
            for line in body.splitlines():
                option = line.strip()
                if option.startswith(('socket ', 'capabilities ', 'setenv ', 'file ', 'interface ')):
                    options.append('    ' + option + '\n')
            if not (root / command.split()[0].lstrip('/')).is_file():
                raise ValueError('Missing selected service binary: ' + command)
            block = f'# Adapted from {p.relative_to(args.tree)}; original notices retained there.\n'
            block += f'service {name} {command}\n    class hal\n    disabled\n    user root\n'
            block += '    group root system drmrpc nfc input graphics wakelock\n    seclabel u:r:recovery:s0\n'
            block += '    setenv LD_LIBRARY_PATH /odm/lib64:/vendor/lib64:/vendor/lib64/hw:/system/lib64\n'
            block += ''.join(options) + '\n'
            services.append((name, block))
            adaptations.append({'service': name, 'stock_rc': str(p.relative_to(args.tree)),
                                'stock_sha256': digest(p),
                                'changes': ['manual start only; stock early on-actions omitted',
                                            'recovery SELinux domain and root identity',
                                            'explicit stock ODM/vendor library lookup',
                                            'stock executable path retained']})
    if {x[0] for x in services} != wanted:
        raise ValueError('Missing selected service declarations: ' + str(wanted - {x[0] for x in services}))
    rc = '# Generated recovery-only adaptations. OEM originals and notices are in provenance/stock-configs.\n\n'
    rc += 'service ace5-security-setup /system/bin/sh /system/bin/ace5-security-setup.sh\n'
    rc += '    class core\n    disabled\n    oneshot\n    user root\n    group root\n    seclabel u:r:recovery:s0\n\n'
    rc += ''.join(block for name, block in services)
    save(root / 'init.recovery.ace5.services.rc', rc.encode())
    # The allocator is AERA-only, matching its profile's optional GPU runtime.
    p = args.tree / 'provenance/stock-configs/vendor/etc/init/vendor.qti.hardware.display.allocator-service.rc'
    match = re.search(r'^service\s+(\S+)\s+([^\n]+)', p.read_text(), re.MULTILINE)
    if not match:
        raise ValueError('Missing allocator service declaration')
    name, command = match.groups()
    gpu = '# Recovery adaptation; original notice: provenance/stock-configs/vendor/etc/init/vendor.qti.hardware.display.allocator-service.rc\n'
    gpu += f'service {name} {command}\n    class hal\n    user root\n    group root graphics system\n'
    gpu += '    seclabel u:r:recovery:s0\n    setenv LD_LIBRARY_PATH /vendor/lib64:/vendor/lib64/hw:/odm/lib64:/system/lib64\n'
    save(args.tree / 'profiles/aera/recovery/root/vendor/etc/init/ace5-allocator.rc', gpu.encode())
    p = root / 'sbin/linker64'
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.is_symlink():
        if p.readlink().as_posix() != '/system/bin/linker64':
            raise ValueError('Unexpected linker compatibility link')
    elif p.exists():
        raise ValueError('Refusing existing linker compatibility file')
    else:
        p.symlink_to('/system/bin/linker64')
    report = {'firmware': 'PKG110_16.0.10.500(CN01)', 'artifacts': sources,
              'stock_recovery_header': layout, 'dynamic_partitions': dyn,
              'selected_ramdisk_files': extracted, 'service_adaptations': adaptations,
              'fstab_source_sha256': hashlib.sha256(raw_fstab).hexdigest(),
              'vendor_fstab_source_sha256': hashlib.sha256(vendor_fstab).hexdigest(),
              'fstab_changes': ['system mount point /system_root', 'EROFS entries only for actual payload logical partitions',
                                'remove automatic formattable/check/resize/first_stage_mount flags',
                                'keep FBE/metadata encryption options unchanged', 'persist ro,noload; modem ro,slotselect'],
              'current_kernel': {'version_prefix': '6.1.141', 'origin': 'oki custom, user provided', 'abi_verified': False},
              'device_accessed': False, 'compiled': False}
    save(args.tree / 'provenance/firmware.json', (json.dumps(report, ensure_ascii=False, indent=2) + '\n').encode())
    print(json.dumps({'services': len(services) + 1, 'touch_firmware_and_ueventd_files': len(extracted),
                      'logical_partitions': len(logical), 'device_accessed': False, 'compiled': False}))


if __name__ == '__main__':
    main()
