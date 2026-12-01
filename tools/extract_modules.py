#!/usr/bin/env python3
"""Reproduce the PKG110 stock module overlay without executing target code.

Python standard library + the host's installed liblz4 are the only dependencies.
The source SHA-256 is pinned. No cpio paths are passed to a system extractor,
no archive links are materialized, and no module or image is ever executed.
Outputs are restricted to this script's device tree and fixed relative paths.
Existing files must match both bytes and 0644 mode; there is no force option.
When the sibling extract_extra_modules.py is installed, its pinned stock DLKM
supplement and exact metadata transformations are required by both entry points.
That audited mode also requires the hash-pinned, trusted host dump.erofs reader.
Only an exact reconstructed stock predecessor can be transformed during apply;
--verify never accepts predecessor bytes in place of transformed output.

  python3 -B tools/extract_modules.py --dry-run
  python3 -B tools/extract_modules.py
  python3 -B tools/extract_modules.py --verify

--source accepts a relocated copy of the exact pinned stock vendor_boot image.
--reference-inventory optionally cross-checks the original analysis JSON. The
extractor does not import or depend on that analysis's Python source or outputs.
"""

import argparse
import collections
import ctypes
import ctypes.util
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import struct
import sys


TREE = Path(__file__).absolute().parent.parent
ANALYSIS = Path('/home/xiaochen/ace5-payload-analysis-20261122')
DEFAULT_SOURCE = ANALYSIS / 'artifacts/vendor_boot.img'
SOURCE_SHA256 = '123c4f33c21ef425e7011cb9c89e6e48ea9ff63b9c68f7b14d8aa77e93a6bd19'
SOURCE_BYTES = 201326592
RAMDISK_SHA256 = '805e005cdd2b8537177657e9fb6a48a4de42e6951e87b72d14f5b06acd3e7e9f'
INVENTORY_SHA256 = 'f37570e307dec51d6ab5f6f63203ed985b6b5973778172ae2d971835b1070f0a'
REFERENCE_SHA256 = '85c76dd3ec70f67399900885aa7943ca5c78b7db6564c9d3b9805fcae2691ad2'
VERMAGIC = '6.1.141-android14-11-o-g5de16d278e6c SMP preempt mod_unload modversions aarch64'
MAX_RAMDISK = 256 * 1024 * 1024
MODULE_PREFIX = 'recovery/root/lib/modules/'
VENDOR_LINK = 'recovery/root/vendor/lib/modules'
METADATA_SHA256 = {
    'modules.alias': '91ca8da45df1ac75cfcf82a62311466f819474314a0590e437600d77f2412940',
    'modules.blocklist': 'eb2122a830b93eca06c86860ba13f7189896088bff01577f40cf35e64b52bb88',
    'modules.dep': '71df5bf69de86d00495ab08763e7c0976fa2227ac49ede98517a8e32941eb154',
    'modules.load': '30283f539a0ab0479fb7904fd1b9d4837a80beb082a47dc1915bf26d5e44a695',
    'modules.load.recovery': '29069250edf380a2c4e4333e305edf7016dd32261ac7a07ff5673c70a5110b76',
    'modules.softdep': '9b8dd21a9510fadfdf07da7d700f06d3c346528b50d50b0bb9d335496b17bb54',
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def align(number, boundary):
    return (number + boundary - 1) // boundary * boundary


def read_region(stream, offset, size):
    require(0 <= offset and 0 <= size <= MAX_RAMDISK and
            offset + size <= SOURCE_BYTES, 'Image region outside input bounds')
    stream.seek(offset)
    content = stream.read(size)
    require(len(content) == size, 'Truncated image region')
    return content


def decode_lz4(data):
    require(data[:4] == b'\x02\x21\x4c\x18', 'Expected legacy LZ4 ramdisk')
    library = ctypes.util.find_library('lz4')
    require(library is not None, 'Install host liblz4 before extracting')
    lz4 = ctypes.CDLL(library)
    lz4.LZ4_decompress_safe.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                      ctypes.c_int, ctypes.c_int]
    lz4.LZ4_decompress_safe.restype = ctypes.c_int
    capacity = 8 * 1024 * 1024
    output_buffer = ctypes.create_string_buffer(capacity)
    output = bytearray()
    position = 4
    blocks = 0
    while position < len(data):
        require(position + 4 <= len(data), 'Truncated LZ4 block header')
        size = struct.unpack_from('<I', data, position)[0]
        position += 4
        require(0 < size <= capacity + capacity // 255 + 16 and
                position + size <= len(data), 'Invalid LZ4 block size')
        compressed = ctypes.create_string_buffer(data[position:position + size])
        count = lz4.LZ4_decompress_safe(compressed, output_buffer, size, capacity)
        require(0 < count <= capacity and len(output) + count <= MAX_RAMDISK,
                'Invalid or oversized LZ4 output')
        output.extend(output_buffer.raw[:count])
        position += size
        blocks += 1
    decoded = bytes(output)
    require(sha256(decoded) == RAMDISK_SHA256, 'Decoded ramdisk hash mismatch')
    return decoded, blocks


def cpio_entries(data):
    """Bounded newc decoder; returns bytes, never host filesystem objects."""
    position = 0
    seen = set()
    while position < len(data):
        while position < len(data) and data[position] == 0:
            position += 1
        if position == len(data):
            return
        require(position + 110 <= len(data), 'Truncated CPIO header')
        header = data[position:position + 110]
        require(header[:6] in (b'070701', b'070702'), 'Unsupported CPIO format')
        fields = [int(header[6 + i * 8:14 + i * 8], 16) for i in range(13)]
        mode, links, size, name_size = fields[1], fields[4], fields[6], fields[11]
        start = position + 110
        end = start + name_size
        body = align(end, 4)
        require(0 < name_size <= 4096 and end <= len(data) and
                body + size <= len(data), 'CPIO entry outside archive bounds')
        name_bytes = data[start:end]
        require(name_bytes[-1:] == b'\0' and b'\0' not in name_bytes[:-1],
                'Invalid CPIO path terminator')
        name = name_bytes[:-1].decode('utf-8')
        content = data[body:body + size]
        position = align(body + size, 4)
        if name == 'TRAILER!!!':
            require(size == 0, 'CPIO trailer contains data')
            continue
        path = PurePosixPath(name)
        require(not path.is_absolute() and '..' not in path.parts and
                '\\' not in name, 'Unsafe CPIO path')
        canonical = path.as_posix()
        if canonical == '.':
            continue
        require(canonical not in seen, 'Duplicate CPIO path: ' + canonical)
        seen.add(canonical)
        if header[:6] == b'070702':
            require(sum(content) & 0xffffffff == fields[12], 'CPIO checksum mismatch')
        yield canonical, mode, links, content, body


def read_source(path):
    with path.open('rb') as stream:
        require(os.fstat(stream.fileno()).st_size == SOURCE_BYTES, 'Image size mismatch')
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        require(digest == SOURCE_SHA256, 'Source image SHA-256 mismatch')
        header = read_region(stream, 0, 4096)
        require(header[:8] == b'VNDRBOOT', 'Not a vendor_boot image')
        version, page_size = struct.unpack_from('<2I', header, 8)
        ramdisk_size = struct.unpack_from('<I', header, 24)[0]
        header_size, dtb_size = struct.unpack_from('<2I', header, 2096)
        table_size, entry_count, entry_size, _ = struct.unpack_from('<4I', header, 2112)
        require((version, page_size, header_size, entry_count, entry_size) ==
                (4, 4096, 2128, 1, 108), 'Unexpected vendor_boot v4 layout')
        require(table_size == entry_count * entry_size, 'Unexpected ramdisk table size')
        ramdisk_offset = align(header_size, page_size)
        dtb_offset = align(ramdisk_offset + ramdisk_size, page_size)
        table_offset = align(dtb_offset + dtb_size, page_size)
        table = read_region(stream, table_offset, table_size)
        fragment_size, fragment_offset, fragment_type = struct.unpack_from('<3I', table)
        require((fragment_size, fragment_offset) == (ramdisk_size, 0),
                'Ramdisk table does not cover expected single fragment')
        fragment_name = table[12:44].split(b'\0', 1)[0].decode('ascii')
        compressed = read_region(stream, ramdisk_offset, ramdisk_size)
    decoded, blocks = decode_lz4(compressed)
    files = {}
    offsets = {}
    for name, mode, links, data, offset in cpio_entries(decoded):
        if not name.startswith('lib/modules/'):
            continue
        basename = name.removeprefix('lib/modules/')
        require(re.fullmatch(r'[A-Za-z0-9_.+-]+', basename) is not None,
                'Module path must be a single safe basename')
        require(basename.endswith('.ko') or basename in METADATA_SHA256,
                'Unexpected file in stock module directory: ' + name)
        require(stat.S_ISREG(mode) and stat.S_IMODE(mode) == 0o644 and links == 1,
                'Module entry must be a regular, non-hardlinked 0644 file')
        files[basename] = data
        offsets[basename] = offset
    require(sum(name.endswith('.ko') for name in files) == 484 and len(files) == 490,
            'Expected exactly 484 modules plus 6 metadata files')
    require({n for n in files if not n.endswith('.ko')} == set(METADATA_SHA256),
            'Unexpected module metadata inventory')
    for name, expected in METADATA_SHA256.items():
        require(sha256(files[name]) == expected, 'Metadata hash mismatch: ' + name)
    inventory = [('lib/modules/' + name, sha256(data)) for name, data in sorted(files.items())]
    inventory_digest = sha256(json.dumps(inventory, separators=(',', ':')).encode())
    require(inventory_digest == INVENTORY_SHA256, 'Stock module inventory hash mismatch')
    layout = {
        'header_version': version, 'page_size': page_size,
        'ramdisk_offset': ramdisk_offset, 'ramdisk_compressed_bytes': len(compressed),
        'ramdisk_compressed_sha256': sha256(compressed),
        'ramdisk_decoded_bytes': len(decoded), 'ramdisk_decoded_sha256': sha256(decoded),
        'compression': 'legacy-lz4', 'lz4_blocks': blocks,
        'fragment': {'name': fragment_name, 'type': fragment_type,
                     'offset': fragment_offset, 'bytes': fragment_size},
    }
    return files, offsets, layout


def module_info(data):
    """Decode ELF64 .modinfo only; do not load or execute the ELF."""
    require(len(data) >= 64 and data[:6] == b'\x7fELF\x02\x01',
            'Expected little-endian ELF64 module')
    elf_type, machine = struct.unpack_from('<2H', data, 16)
    require((elf_type, machine) == (1, 183), 'Expected AArch64 ET_REL module')
    shoff = struct.unpack_from('<Q', data, 40)[0]
    entry_size, count, names_index = struct.unpack_from('<3H', data, 58)
    require(entry_size == 64 and 0 < count < 4096 and names_index < count and
            shoff + count * entry_size <= len(data), 'Invalid ELF section table')
    sections = [struct.unpack_from('<IIQQQQIIQQ', data, shoff + i * entry_size)
                for i in range(count)]
    names_section = sections[names_index]
    require(names_section[4] + names_section[5] <= len(data), 'Invalid ELF shstrtab')
    names = data[names_section[4]:names_section[4] + names_section[5]]
    matches = []
    for section in sections:
        require(section[0] < len(names), 'Invalid ELF section name')
        name = names[section[0]:].split(b'\0', 1)[0]
        if name == b'.modinfo':
            require(section[4] + section[5] <= len(data), 'Truncated .modinfo')
            matches.append(data[section[4]:section[4] + section[5]])
    require(len(matches) == 1, 'Expected exactly one .modinfo section')
    values = collections.defaultdict(list)
    for item in matches[0].split(b'\0'):
        if b'=' in item:
            key, value = item.split(b'=', 1)
            values[key.decode('ascii')].append(value.decode('utf-8'))
    require(values['vermagic'] == [VERMAGIC], 'Unexpected stock module vermagic')
    require(len(values['name']) == 1, 'Missing or ambiguous module name')
    dependencies = [d for value in values.get('depends', []) for d in value.split(',') if d]
    return {'name': values['name'][0], 'vermagic': values['vermagic'][0],
            'depends': dependencies}


def normalize(name):
    return name.removesuffix('.ko').replace('-', '_')


def load_list(content, names):
    entries = content.decode('ascii').splitlines()
    require(all(re.fullmatch(r'[A-Za-z0-9_.+-]+\.ko', name) for name in entries),
            'Unsafe module request in stock load list')
    missing = sorted(set(entries) - set(names))
    duplicates = {name: count for name, count in collections.Counter(entries).items() if count > 1}
    return entries, {'entries': len(entries), 'unique_entries': len(set(entries)),
                     'missing_files': missing, 'duplicates': duplicates}


def make_config(requested):
    lines = [
        '# Generated by tools/extract_modules.py from the pinned stock vendor_boot image.',
        '# Stock baseline: 457 requests in modules.load.recovery order (456 unique).',
        '# These are candidate requests, NOT proof of compatibility with custom oki6.1.141.',
        '# All 484 stock .ko files and all six metadata files remain byte-for-byte stock.',
        '# modules.dep uses absolute /lib/modules paths; vendor/lib/modules -> /lib/modules.',
        '# This OrangeFox revision hardcodes those paths in kernel_module_loader.hpp.',
        '# No TW_LOAD_MODULES path variable is present in the inspected loader/build rules.',
        '# Write_Module_List uses readdir order, not the request order retained below.',
        '# It also enumerates the original requests rather than its deduped vector.',
        '# Keep the duplicate smcinvoke_dlkm.ko request to preserve stock candidate order.',
        '# Full stock scope is intentional: device-specific variant selection is unverified.',
        '# cfg80211 -> rfkill and mac80211 -> libarc4 are absent from this entire pool;',
        '# modules.softdep also names absent mtk_disp_notify. Kernel built-ins are unknown.',
        '# No hardware probing, ABI loading test, kernel replacement, or compilation was done.',
        '# Macro support: OrangeFox Android.mk:340-350; loader.cpp:306-325.',
        'TW_LOAD_PREBUILT_MODULES_AT_FIRST := true',
        'TW_LOAD_VENDOR_BOOT_MODULES := true',
        '',
        'TW_LOAD_VENDOR_MODULES := \\',
    ]
    for index, name in enumerate(requested):
        suffix = ' \\' if index + 1 < len(requested) else ''
        lines.append('    ' + name + suffix)
    return ('\n'.join(lines) + '\n').encode('ascii')


def build_outputs(files, offsets, layout):
    names = sorted(name for name in files if name.endswith('.ko'))
    available = {normalize(name) for name in names}
    modules = []
    absent_dependencies = collections.defaultdict(list)
    for name in names:
        info = module_info(files[name])
        require(normalize(name) == normalize(info['name']), 'ELF module name mismatch')
        modules.append({'file': name, 'archive_path': 'lib/modules/' + name,
                        'recovery_path': '/lib/modules/' + name,
                        'bytes': len(files[name]), 'sha256': sha256(files[name]),
                        'mode': '0644', 'decoded_cpio_data_offset': offsets[name], **info})
        for dependency in info['depends']:
            if normalize(dependency) not in available:
                absent_dependencies[dependency].append(name)
    requested, recovery_check = load_list(files['modules.load.recovery'], names)
    _, normal_check = load_list(files['modules.load'], names)
    require(len(requested) == 457 and len(set(requested)) == 456,
            'Unexpected recovery request list size')
    require(not recovery_check['missing_files'] and not normal_check['missing_files'],
            'A stock load-list entry has no corresponding module')
    dep_paths = set()
    dep_keys = []
    for line in files['modules.dep'].decode('ascii').splitlines():
        owner, separator, dependencies = line.partition(':')
        require(separator and owner.startswith('/lib/modules/'), 'Invalid modules.dep line')
        dep_keys.append(owner)
        dep_paths.update([owner, *dependencies.split()])
    missing_dep_paths = sorted(p for p in dep_paths if not p.startswith('/lib/modules/')
                               or p.removeprefix('/lib/modules/') not in names)
    require(len(dep_keys) == len(set(dep_keys)) == 484 and not missing_dep_paths,
            'Stock modules.dep has unreachable or duplicate module paths')
    softdep_missing = collections.defaultdict(list)
    for line in files['modules.softdep'].decode('ascii').splitlines():
        if not line or line.startswith('#'):
            continue
        tokens = line.replace('pre:', ' pre: ').replace('post:', ' post: ').split()
        require(len(tokens) >= 3 and tokens[0] == 'softdep', 'Malformed stock softdep')
        for dependency in tokens[2:]:
            if dependency not in ('pre:', 'post:') and normalize(dependency) not in available:
                softdep_missing[dependency].append(tokens[1])
    config = make_config(requested)
    report = {
        'schema_version': 1,
        'scope': 'Offline stock vendor_boot module extraction for OrangeFox+AERA device tree',
        'device_context': {'model': 'OnePlus Ace 5', 'sku': 'PKG110',
                           'reported_os': 'ColorOS 16.0.10.500',
                           'requested_custom_kernel': 'oki6.1.141'},
        'source': {'image': str(DEFAULT_SOURCE), 'bytes': SOURCE_BYTES,
                   'sha256': SOURCE_SHA256, 'sha256_recomputed': True,
                   'manifest_record': 'artifacts/extraction.json:vendor_boot',
                   'manifest_sha256': 'e2060a4dea22daf07199aea0c7e2a582db098ae56022c31190cfceb5ded47a50'},
        'derivation': {'decoder': 'Self-contained Python standard library + host liblz4',
                       'target_executed': False, 'archive_symlinks_materialized': False,
                       'parser_reference': {'path': 'inspect_boot_images.py',
                         'sha256': '869ff23f67a37b7d84f8e07986d6783207f1006280b9b3d9bafe65302d380162'},
                       'layout': layout, 'inventory_sha256': INVENTORY_SHA256,
                       'inventory_hash_format': 'SHA256(compact JSON sorted [(archive_path, sha256), ...])',
                       'reference_inventory': {'path': 'boot-analysis-v2/boot-images.json',
                         'sha256': REFERENCE_SHA256,
                         'scope': 'vendor_boot ramdisk_entries, all 490 module directory files'}},
        'counts': {'kernel_modules': len(modules), 'metadata_files': 6,
                   'module_directory_regular_files': 490,
                   'recovery_requests': 457, 'unique_recovery_requests': 456},
        'layout': {'module_directory': '/lib/modules',
                   'compatibility_symlink': {'path': '/vendor/lib/modules', 'target': '/lib/modules'},
                   'modules_dep_absolute_paths_reachable': not missing_dep_paths,
                   'host_symlink_resolution_note': 'Absolute target is for recovery root; host realpath is not a valid check.'},
        'metadata': [{'file': name, 'bytes': len(files[name]), 'sha256': sha256(files[name]),
                      'mode': '0644', 'preserved_byte_for_byte': True,
                      'decoded_cpio_data_offset': offsets[name]} for name in sorted(METADATA_SHA256)],
        'modules': modules,
        'checks': {
            'modules.load': normal_check, 'modules.load.recovery': recovery_check,
            'modules.dep': {'owner_entries': len(dep_keys), 'unique_absolute_paths': len(dep_paths),
                            'missing_paths': missing_dep_paths,
                            'note': 'Path reachability does not prove completeness of ELF dependencies.'},
            'elf_modinfo_dependencies_absent_from_entire_stock_pool': dict(sorted(absent_dependencies.items())),
            'soft_dependencies_absent_from_entire_stock_pool': dict(sorted(softdep_missing.items())),
            'boundary_inventory': {name: normalize(name) in available for name in
                                   ('rfkill.ko', 'libarc4.ko', 'wlan.ko', 'qca_cld3_kiwi.ko', 'mtk_disp_notify.ko')},
            'stock_modules_not_explicitly_requested_for_recovery': sorted(set(names) - set(requested)),
            'all_stock_module_vermagic': VERMAGIC,
            'abi_compatibility_with_requested_custom_kernel': 'unverified',
            'kernel_release_config_symbol_crc_signature_policy_compared': False,
        },
        'loader_integration': {
            'source_root': str(ANALYSIS / 'orangefox-recovery-source'),
            'sources': {
                'kernel_module_loader.cpp': '506c4a5df2fc4463bab444f528afb0d9554359abbb2a28cef55d45c4736f05d5',
                'kernel_module_loader.hpp': '9a75a97124e53e2db962dd98bb8771d469dbde184aadd21d1eb1426ccbc74b64',
                'Android.mk': 'bda05cbf8797fd62cd9c1ceb6b7f3699976b736919ccaf2344fb7da420dde80f'},
            'config_file': 'config/modules.mk', 'config_sha256': sha256(config),
            'confirmed_macros': {'TW_LOAD_VENDOR_MODULES': 'stock 457-entry ordered candidate list',
                                 'TW_LOAD_VENDOR_BOOT_MODULES': True,
                                 'TW_LOAD_PREBUILT_MODULES_AT_FIRST': True},
            'macro_evidence': 'Android.mk:340-350; kernel_module_loader.cpp:22-27,306-325',
            'path_evidence': 'kernel_module_loader.hpp:22-25; kernel_module_loader.cpp:236-244,416-435',
            'tw_load_modules_path_variable': 'No TW_LOAD_MODULES variable in inspected loader/header/Android.mk; paths are hardcoded.',
            'selection_policy': 'Retain full stock recovery candidate list; no unverified hardware-variant filtering.',
            'request_order_preserved_in_make_variable': True,
            'runtime_order_guaranteed': False,
            'runtime_order_evidence': 'Write_Module_List (loader.cpp:460-493) walks readdir and matches original requests.',
            'runtime_duplicate_evidence': 'Duplicate smcinvoke_dlkm.ko is retained; expected count includes duplicates (line 279).',
            'runtime_permissions_note': 'Stock overlay stays 0644; loader copies regular files to tmpfs as 0700 (line 507).',
        },
        'limitations': [
            'This is a stock module baseline, not evidence that custom oki6.1.141 can load these modules.',
            'Same numeric kernel version does not establish release/vermagic, symbol CRC, config or signature compatibility.',
            'rfkill (needed by cfg80211) and libarc4 (needed by mac80211) are absent from all 484 files; built-in availability is unknown.',
            'modules.dep paths all resolve in the intended root, but omit the above missing ELF dependencies.',
            'Stock metadata is unchanged even when it references unavailable optional variants or soft dependencies.',
            'The stock recovery list spans hardware variants; no device probe or measured boot-time claim was made.',
            'No compilation, insmod/modprobe, image boot, flashing, kernel copying or phone/network access was performed.',
        ],
    }
    outputs = {MODULE_PREFIX + name: data for name, data in files.items()}
    outputs['config/modules.mk'] = config
    outputs['provenance/modules.json'] = (json.dumps(report, indent=2, ensure_ascii=False) + '\n').encode()
    return outputs, report


def verify_reference(path, files):
    content = path.read_bytes()
    require(sha256(content) == REFERENCE_SHA256, 'Reference inventory JSON hash mismatch')
    records = json.loads(content)
    records = [row for row in records if Path(row['path']).name == 'vendor_boot.img']
    require(len(records) == 1, 'Expected one vendor_boot reference record')
    entries = records[0]['ramdisk_entries']
    expected = {entry['name']: entry['sha256'] for entry in entries
                if entry['name'].startswith('lib/modules/')}
    actual = {'lib/modules/' + name: sha256(data) for name, data in files.items()}
    require(expected == actual, 'Extracted module hashes differ from reference inventory')


def checked_relative(relative):
    path = PurePosixPath(relative)
    require(not path.is_absolute() and '..' not in path.parts and str(path) == relative,
            'Unsafe output relative path')
    return path


def open_directory(path, create=False):
    """Traverse using directory FDs and O_NOFOLLOW, including root ancestors."""
    path = Path(path)
    require(path.is_absolute() and '..' not in path.parts, 'Unsafe output directory')
    descriptor = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parts[1:]:
            try:
                following = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                    dir_fd=descriptor)
            except FileNotFoundError:
                if not create:
                    raise
                try:
                    os.mkdir(part, 0o755, dir_fd=descriptor)
                except FileExistsError:
                    pass
                following = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                    dir_fd=descriptor)
            os.close(descriptor)
            descriptor = following
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def inspect_file(relative, content):
    path = checked_relative(relative)
    try:
        parent = open_directory(TREE / str(path.parent))
    except FileNotFoundError:
        return 'missing'
    try:
        try:
            descriptor = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                                 dir_fd=parent)
        except FileNotFoundError:
            return 'missing'
        with os.fdopen(descriptor, 'rb') as stream:
            info = os.fstat(stream.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                    'Refuse nonregular or hardlinked output: ' + relative)
            require(info.st_size == len(content) and
                    hashlib.file_digest(stream, 'sha256').hexdigest() == sha256(content),
                    'Refuse overwrite of mismatching file: ' + relative)
            require(stat.S_IMODE(info.st_mode) == 0o644,
                    'Existing output mode must be 0644: ' + relative)
        return 'matching'
    finally:
        os.close(parent)


def inspect_link():
    path = PurePosixPath(VENDOR_LINK)
    try:
        parent = open_directory(TREE / str(path.parent))
    except FileNotFoundError:
        return 'missing'
    try:
        try:
            info = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            return 'missing'
        require(stat.S_ISLNK(info.st_mode) and
                os.readlink(path.name, dir_fd=parent) == '/lib/modules',
                'Vendor module compatibility path must be the exact /lib/modules symlink')
        return 'matching'
    finally:
        os.close(parent)


def preflight(outputs):
    module_directory = TREE / MODULE_PREFIX.rstrip('/')
    try:
        descriptor = open_directory(module_directory)
    except FileNotFoundError:
        descriptor = None
    if descriptor is not None:
        try:
            allowed = {PurePosixPath(name).name for name in outputs if name.startswith(MODULE_PREFIX)}
            require(set(os.listdir(descriptor)) <= allowed,
                    'Unexpected entries in recovery/root/lib/modules; refusing changes')
        finally:
            os.close(descriptor)
    states = {relative: inspect_file(relative, content) for relative, content in outputs.items()}
    states[VENDOR_LINK] = inspect_link()
    return states


def write_missing(outputs, states):
    for relative, content in outputs.items():
        if states[relative] == 'matching':
            continue
        path = checked_relative(relative)
        parent = open_directory(TREE / str(path.parent), create=True)
        try:
            descriptor = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                 0o644, dir_fd=parent)
            with os.fdopen(descriptor, 'wb') as stream:
                os.fchmod(stream.fileno(), 0o644)
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
        finally:
            os.close(parent)
    if states[VENDOR_LINK] == 'missing':
        path = PurePosixPath(VENDOR_LINK)
        parent = open_directory(TREE / str(path.parent), create=True)
        try:
            os.symlink('/lib/modules', path.name, dir_fd=parent)
        finally:
            os.close(parent)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--source', type=Path, default=DEFAULT_SOURCE,
                        help='read-only source; exact pinned image hash is mandatory')
    parser.add_argument('--reference-inventory', type=Path,
                        help='optional read-only, hash-pinned prior inventory JSON')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--dry-run', action='store_true', help='decode and preflight; write nothing')
    mode.add_argument('--verify', action='store_true', help='decode and compare every output; write nothing')
    args = parser.parse_args()
    files, offsets, layout = read_source(args.source)
    if args.reference_inventory:
        verify_reference(args.reference_inventory, files)
    outputs, report = build_outputs(files, offsets, layout)
    extension_path = Path(__file__).absolute().with_name('extract_extra_modules.py')
    extension = None
    originals = None
    if extension_path.exists():
        require(not extension_path.is_symlink(), 'Refuse symlinked supplement script')
        spec = importlib.util.spec_from_file_location('ace5_extra_modules', extension_path)
        extension = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(extension)
        outputs, report, originals = extension.augment_outputs(sys.modules[__name__], files, outputs, report)
        states = extension.preflight(sys.modules[__name__], outputs,
                                     None if args.verify else originals)
    else:
        states = preflight(outputs)
    missing = [name for name, state in states.items() if state == 'missing']
    if args.verify:
        require(not missing, 'Missing outputs: ' + ', '.join(missing[:10]))
        action = 'verified'
    elif args.dry_run:
        action = 'dry-run'
    else:
        if extension is not None:
            extension.apply_outputs(sys.modules[__name__], outputs, originals, states)
            verified_states = extension.preflight(sys.modules[__name__], outputs)
        else:
            write_missing(outputs, states)
            verified_states = preflight(outputs)
        require(all(state == 'matching' for state in verified_states.values()),
                'Post-extraction verification failed')
        action = 'extracted-and-verified'
    print(json.dumps({'action': action, 'source_sha256': SOURCE_SHA256,
                      **report['counts'], 'generated_config_and_provenance': 3 if extension else 2,
                      'archived_stock_metadata_files': 8 if extension else 0,
                      'symlinks': 1, 'missing_before_run': len(missing),
                      'reference_inventory_cross_checked': args.reference_inventory is not None,
                      'modules_dep_missing_paths': report['checks']['modules.dep']['missing_paths'],
                      'absent_elf_dependencies_in_original_stock_pool': report['checks']['elf_modinfo_dependencies_absent_from_entire_stock_pool'],
                      'audited_transitions_before_run': sum(state == 'audited-original-to-transform' for state in states.values()),
                      'overlay_transformations': report.get('overlay_transformations'),
                      'abi_compatibility': 'unverified'}, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, struct.error, UnicodeError, KeyError) as error:
        print('extract_modules: ' + str(error), file=sys.stderr)
        sys.exit(1)
