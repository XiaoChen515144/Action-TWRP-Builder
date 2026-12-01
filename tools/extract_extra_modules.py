#!/usr/bin/env python3
"""Audit the minimal stock DLKM supplement and the exact module transformations.

Run this file or extract_modules.py with --dry-run / --verify / no mode flag.
Both entry points reconstruct the same expected output from hash-pinned stock
images. Only the trusted host dump.erofs is executed, never an extracted binary.
The original 484 vendor_boot modules remain byte-for-byte unchanged. The six
original metadata files are archived under provenance/stock-modules before any
audited replacement. No filesystem is mounted and no whole partition extracted.
"""

import collections
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import struct
import subprocess
import sys
import tempfile


TREE = Path(__file__).absolute().parent.parent
ANALYSIS = Path('/home/xiaochen/ace5-payload-analysis-20261122')
DUMP = ANALYSIS / 'tools/erofs/usr/bin/dump.erofs'
DUMP_SHA256 = '0126df0b151edaf7729b1f81cc68c015008a196960f788557383fc49096b09ae'
FS_RECORD_SHA256 = '721efdfd1ff8b11334dc2acaf4d9547d645908be8bfff14f67bbd083102e4c44'
SYSTEM_VERSION = '6.1.141-android14-11-o-g41d58e50fc53'
IMAGES = {
    'vendor_dlkm': {'bytes': 48721920, 'sha256': '09434e89000ce28bd05b8070bfe5d6370dacc1b87bd3515aef69f0f157a6216d',
                    'root': '/lib/modules', 'dep_sha256': 'c4831fe99250775b35c1be7b26b27af47f8bbc6c27721aa87bf6300087996b53'},
    'system_dlkm': {'bytes': 14544896, 'sha256': 'c017299d356cca7391cf466e62b92a35c54793138f405e8fffd660e800278174',
                    'root': '/lib/modules/' + SYSTEM_VERSION,
                    'dep_sha256': 'dd3b390a0597d3c2dd0c156bfaac26b4a8b23ff5b7d5104960e77b0e633f0a73'},
}
SEEDS = ('msm_kgsl.ko', 'rfkill.ko', 'libarc4.ko')
EXTRA_SHA256 = {
    'msm_kgsl.ko': 'c5d2ec0a0e2e8d19d8d9845050bf9ac3cbb1d418e80f64e9a4069fdf62c864ae',
    'rfkill.ko': '7adf54145e55c83265ec286d1dcb7a6b04e874f01c84645253ade422fa04e33a',
    'libarc4.ko': '1876172b85bc1a564ae453f4c67f138e0d6b6d016502ebd4ff9e768d8be39d70',
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def normal(name):
    return name.removesuffix('.ko').replace('-', '_')


def host_dump(partition, path, listing=False):
    virtual = PurePosixPath(path)
    require(virtual.is_absolute() and '..' not in virtual.parts and '\\' not in path,
            'Unsafe virtual EROFS path')
    image = ANALYSIS / 'fs-images' / (partition + '.img')
    result = subprocess.run([str(DUMP), '--ls' if listing else '--cat', '--path=' + path,
                             str(image)], capture_output=True, timeout=30)
    require(result.returncode == 0, 'Host EROFS read failed: ' + partition + ':' + path + ': ' +
            result.stderr.decode('utf-8', errors='replace')[:400])
    require(len(result.stdout) <= 16 * 1024 * 1024, 'EROFS member exceeds read budget')
    return result.stdout


def inventory(partition, root):
    queue = [root]
    output = []
    seen = set()
    while queue:
        directory = queue.pop(0)
        require(directory not in seen and len(seen) < 256, 'Unexpected EROFS directory graph')
        seen.add(directory)
        listing = host_dump(partition, directory, listing=True).decode('utf-8')
        require('NID TYPE  FILENAME' in listing, 'Unrecognized dump.erofs directory listing')
        for line in listing.splitlines():
            match = re.fullmatch(r'\s*(\d+)\s+(\d+)\s+(\S+)\s*', line)
            if not match or match[3] in ('.', '..'):
                continue
            name = match[3]
            require(re.fullmatch(r'[A-Za-z0-9_.+-]+', name) is not None, 'Unsafe EROFS member name')
            kind = int(match[2])
            path = directory + '/' + name
            output.append({'path': path, 'nid': int(match[1]), 'type': kind})
            if kind == 2:
                queue.append(path)
            else:
                require(kind == 1, 'Unexpected nonregular DLKM inventory member')
    return output


def elf(data):
    """Read AArch64 ET_REL modinfo, version imports and exported symbol CRCs."""
    require(len(data) >= 64 and data[:6] == b'\x7fELF\x02\x01', 'Expected little-endian ELF64')
    require(struct.unpack_from('<2H', data, 16) == (1, 183), 'Expected AArch64 ET_REL')
    offset = struct.unpack_from('<Q', data, 40)[0]
    size, count, strings_index = struct.unpack_from('<3H', data, 58)
    require(size == 64 and 0 < count < 4096 and strings_index < count and
            offset + count * size <= len(data), 'Invalid ELF section table')
    sections = [struct.unpack_from('<IIQQQQIIQQ', data, offset + i * size) for i in range(count)]

    def content(section):
        require(section[4] + section[5] <= len(data), 'ELF section outside input')
        return data[section[4]:section[4] + section[5]]

    strings = content(sections[strings_index])
    section_names = []
    for section in sections:
        require(section[0] < len(strings), 'Invalid ELF section name')
        section_names.append(strings[section[0]:].split(b'\0', 1)[0].decode('ascii'))
    modinfo = collections.defaultdict(list)
    imports = {}
    exports = {}
    for index, section in enumerate(sections):
        name = section_names[index]
        if name == '.modinfo':
            for item in content(section).split(b'\0'):
                if b'=' in item:
                    key, value = item.split(b'=', 1)
                    modinfo[key.decode('ascii')].append(value.decode('utf-8'))
        elif name == '__versions':
            raw = content(section)
            require(len(raw) % 64 == 0, 'Unsupported modversion record size')
            for position in range(0, len(raw), 64):
                crc = struct.unpack_from('<Q', raw, position)[0]
                symbol = raw[position + 8:position + 64].split(b'\0', 1)[0].decode('ascii')
                require(symbol and symbol not in imports and crc <= 0xffffffff,
                        'Invalid module import CRC record')
                imports[symbol] = crc
        if section[1] == 2:
            require(section[9] == 24 and section[5] % 24 == 0 and section[6] < len(sections),
                    'Invalid ELF symbol table')
            symbols = content(section)
            names = content(sections[section[6]])
            for position in range(0, len(symbols), 24):
                ni, _, _, si, value, _ = struct.unpack_from('<IBBHQQ', symbols, position)
                require(ni < len(names), 'Invalid ELF symbol name')
                symbol = names[ni:].split(b'\0', 1)[0].decode('ascii')
                if not symbol.startswith('__crc_'):
                    continue
                if si == 0xfff1:
                    crc = value
                else:
                    require(0 < si < len(sections) and section_names[si].startswith('__kcrctab') and
                            value + 4 <= sections[si][5], 'Unsupported export CRC location')
                    crc = struct.unpack_from('<I', content(sections[si]), value)[0]
                exports[symbol[6:]] = crc
    require(len(modinfo['name']) == len(modinfo['vermagic']) == 1, 'Ambiguous ELF identity')
    return {'name': modinfo['name'][0], 'vermagic': modinfo['vermagic'][0],
            'depends': [n for value in modinfo.get('depends', []) for n in value.split(',') if n],
            'aliases': modinfo.get('alias', []), 'imports': imports, 'exports': exports,
            'signature_trailer_present': data.endswith(b'~Module signature appended~\n')}


def dep_rows(content):
    rows = {}
    for line in content.decode('ascii').splitlines():
        owner, colon, dependencies = line.partition(':')
        require(colon and owner.endswith('.ko'), 'Invalid source depmod row')
        require(owner not in rows, 'Duplicate source depmod row')
        rows[owner] = dependencies.split()
    return rows


def source_material():
    require(file_hash(DUMP) == DUMP_SHA256, 'Trusted host dump.erofs hash mismatch')
    record_path = ANALYSIS / 'fs-images/extraction.json'
    record_data = record_path.read_bytes()
    require(sha256(record_data) == FS_RECORD_SHA256, 'FS extraction record hash mismatch')
    records = {r['partition']: r for r in json.loads(record_data)}
    catalog = collections.defaultdict(list)
    sources = {}
    depmod = {}
    inventories = {}
    for partition, expected in IMAGES.items():
        image = ANALYSIS / 'fs-images' / (partition + '.img')
        require(image.stat().st_size == expected['bytes'] and file_hash(image) == expected['sha256'],
                'Source image identity mismatch: ' + partition)
        record = records[partition]
        require(record['sha256'] == expected['sha256'] and record['manifest_hash_verified'],
                'Source manifest identity mismatch: ' + partition)
        # Inventory the version-directory layer before using any system module.
        if partition == 'system_dlkm':
            top = host_dump(partition, '/lib/modules', listing=True).decode()
            require(SYSTEM_VERSION in top, 'Expected system_dlkm version directory is absent')
        rows = inventory(partition, expected['root'])
        inventories[partition] = rows
        for row in rows:
            if row['type'] == 1 and row['path'].endswith('.ko'):
                catalog[normal(PurePosixPath(row['path']).name)].append({'partition': partition, **row})
        raw_dep = host_dump(partition, expected['root'] + '/modules.dep')
        require(sha256(raw_dep) == expected['dep_sha256'], 'Source modules.dep hash mismatch')
        depmod[partition] = raw_dep
        sources[partition] = {'image': str(image), 'bytes': expected['bytes'], 'sha256': expected['sha256'],
                              'sha256_recomputed': True, 'module_root': expected['root'],
                              'inventory_module_count': sum(r['path'].endswith('.ko') for r in rows),
                              'source_depmod_sha256': sha256(raw_dep)}
    return catalog, sources, depmod, inventories


def crc_audit(parsed, extras):
    providers = collections.defaultdict(list)
    baseline_imports = collections.defaultdict(set)
    for filename, info in parsed.items():
        for symbol, crc in info['exports'].items():
            providers[symbol].append((filename, crc))
        if filename not in extras:
            for symbol, crc in info['imports'].items():
                baseline_imports[symbol].add(crc)
    pairs = []
    for consumer, info in parsed.items():
        for symbol, wanted in info['imports'].items():
            for provider, actual in providers.get(symbol, []):
                if consumer == provider or (consumer not in extras and provider not in extras):
                    continue
                pairs.append({'consumer': consumer, 'provider': provider, 'symbol': symbol,
                              'consumer_crc': f'{wanted:08x}', 'provider_crc': f'{actual:08x}',
                              'matches': wanted == actual})
    shared = {}
    for filename in sorted(extras):
        info = parsed[filename]
        common = {s: c for s, c in info['imports'].items() if s in baseline_imports}
        inconsistent = {s: {'extra_crc': f'{c:08x}',
                            'base_consumer_crcs': sorted(f'{v:08x}' for v in baseline_imports[s])}
                        for s, c in common.items() if baseline_imports[s] != {c}}
        unresolved = sorted(s for s in info['imports'] if s not in providers)
        shared[filename] = {
            'import_crc_count': len(info['imports']), 'export_crc_count': len(info['exports']),
            'module_layout_crc': f"{info['imports']['module_layout']:08x}",
            'shared_import_names_with_stock_base': len(common), 'shared_import_crc_disagreements': inconsistent,
            'imports_without_a_packaged_module_export_provider': unresolved,
            'unresolved_import_boundary': 'Likely kernel/vmlinux exports or unmodeled providers; not validated against custom oki.',
        }
    mismatches = [row for row in pairs if not row['matches']]
    require(not mismatches, 'Supplement has a demonstrated CRC conflict with a packaged provider')
    return {'cross_module_comparisons': pairs, 'comparison_count': len(pairs),
            'mismatches': mismatches, 'extra_module_import_summary': shared,
            'custom_kernel_export_crcs_verified': False,
            'boundary': 'Matching shipped-module CRCs and module_layout do not prove custom oki kernel ABI or signature-policy compatibility.'}


def augment_outputs(base, files, outputs, report):
    original_outputs = dict(outputs)
    catalog, sources, source_depmod, inventories = source_material()
    module_bytes = {n: data for n, data in files.items() if n.endswith('.ko')}
    parsed = {n: elf(data) for n, data in module_bytes.items()}
    by_name = {normal(info['name']): n for n, info in parsed.items()}
    require(len(by_name) == 484, 'Ambiguous base module identities')
    extras = {}
    queue = list(SEEDS)
    visited = set()
    while queue:
        wanted = normal(queue.pop(0))
        if wanted in visited:
            continue
        visited.add(wanted)
        filename = by_name.get(wanted)
        if filename is None:
            candidates = catalog.get(wanted, [])
            require(len(candidates) == 1, 'Missing or ambiguous stock provider for ' + wanted)
            candidate = candidates[0]
            filename = PurePosixPath(candidate['path']).name
            require(filename in EXTRA_SHA256, 'Unreviewed additional provider required: ' + filename)
            data = host_dump(candidate['partition'], candidate['path'])
            require(sha256(data) == EXTRA_SHA256[filename], 'Supplement module hash mismatch: ' + filename)
            info = elf(data)
            require(normal(info['name']) == wanted, 'Supplement ELF name mismatch')
            parsed[filename] = info
            module_bytes[filename] = data
            by_name[wanted] = filename
            extras[filename] = {**candidate, 'file': filename, 'bytes': len(data), 'sha256': sha256(data),
                                'vermagic': info['vermagic'], 'depends': info['depends'],
                                'signature_trailer_present': info['signature_trailer_present']}
        queue.extend(parsed[filename]['depends'])
    require(set(extras) == set(EXTRA_SHA256), 'Unexpected minimal dependency closure')
    missing_hard = {name: [d for d in info['depends'] if normal(d) not in by_name]
                    for name, info in parsed.items()
                    if any(normal(d) not in by_name for d in info['depends'])}
    require(not missing_hard, 'Packaged ELF hard-dependency closure remains incomplete')

    # Archive exact stock metadata before applying any change to its installed copy.
    stock_backups = {}
    for name in sorted(base.METADATA_SHA256):
        relative = 'provenance/stock-modules/' + name
        outputs[relative] = files[name]
        stock_backups[relative] = sha256(files[name])
    source_rows = {}
    for partition, raw_dep in source_depmod.items():
        relative = 'provenance/stock-modules/' + partition + '.modules.dep'
        outputs[relative] = raw_dep
        stock_backups[relative] = sha256(raw_dep)
        source_rows[partition] = dep_rows(raw_dep)

    # Keep all existing stock row order and dependency tokens, appending only
    # missing ELF hard providers; add just the three selected stock module rows.
    rows = dep_rows(files['modules.dep'])
    row_by_file = {PurePosixPath(owner).name: owner for owner in rows}
    edits = []
    for filename in sorted(extras):
        entry = extras[filename]
        partition = entry['partition']
        if partition == 'vendor_dlkm':
            original_owner = '/vendor/lib/modules/' + filename
        else:
            original_owner = str(PurePosixPath(entry['path']).relative_to(IMAGES[partition]['root']))
        require(original_owner in source_rows[partition], 'Selected module absent from original depmod')
        original_dependencies = source_rows[partition][original_owner]
        mapped = []
        for dependency in original_dependencies:
            provider = by_name.get(normal(PurePosixPath(dependency).name))
            require(provider is not None, 'Original depmod provider is not packaged: ' + dependency)
            destination = '/lib/modules/' + provider
            if destination not in mapped:
                mapped.append(destination)
        owner = '/lib/modules/' + filename
        require(filename not in row_by_file and owner not in rows, 'Supplement collides with stock row')
        rows[owner] = mapped
        row_by_file[filename] = owner
        entry['source_depmod_owner'] = original_owner
        entry['source_depmod_dependencies'] = original_dependencies
        entry['elf_dependencies_not_named_by_source_depmod'] = [d for d in parsed[filename]['depends']
            if normal(d) not in {normal(PurePosixPath(p).name) for p in original_dependencies}]
    for filename, info in parsed.items():
        owner = row_by_file[filename]
        added = []
        for dependency in info['depends']:
            destination = '/lib/modules/' + by_name[normal(dependency)]
            if destination not in rows[owner]:
                rows[owner].append(destination)
                added.append(destination)
        if added:
            edits.append({'module': filename, 'appended_elf_dependency_paths': added})
    installed_dep = ''.join(owner + ':' + (' ' + ' '.join(deps) if deps else '') + '\n'
                            for owner, deps in rows.items()).encode('ascii')
    require(set(rows) == {'/lib/modules/' + n for n in module_bytes}, 'Installed depmod owner inventory mismatch')
    require(all(p in rows for deps in rows.values() for p in deps), 'Installed depmod has an unreachable path')
    require(all('/lib/modules/' + by_name[normal(d)] in rows[row_by_file[name]]
                for name, info in parsed.items() for d in info['depends']), 'Installed depmod omits a hard dependency')
    outputs[base.MODULE_PREFIX + 'modules.dep'] = installed_dep
    for name, entry in extras.items():
        outputs[base.MODULE_PREFIX + name] = module_bytes[name]

    old_config = outputs['config/modules.mk']
    config = old_config.decode('ascii').replace(
        '# cfg80211 -> rfkill and mac80211 -> libarc4 are absent from this entire pool;\n'
        '# modules.softdep also names absent mtk_disp_notify. Kernel built-ins are unknown.\n',
        '# The original pool lacks rfkill/libarc4; audited stock system_dlkm providers are added.\n'
        '# Original metadata backups and exact dependency changes: provenance/extra-modules.json.\n'
        '# Optional softdeps can still be absent; matching stock CRCs do not prove custom oki ABI.\n')
    require(config != old_config.decode('ascii'), 'Expected baseline config annotation not found')
    config += ('\n# Common OrangeFox+AERA base: KGSL is required by the native GPU path.\n'
               '# rfkill/libarc4 are dependency providers, not blanket GKI module requests.\n'
               'TW_LOAD_VENDOR_MODULES += msm_kgsl.ko\n')
    outputs['config/modules.mk'] = config.encode('ascii')
    crc = crc_audit(parsed, extras)
    transformations = {
        'recovery/root/lib/modules/modules.dep': {
            'original_sha256': sha256(files['modules.dep']), 'modified_sha256': sha256(installed_dep),
            'original_backup': 'provenance/stock-modules/modules.dep',
            'algorithm': 'Preserve stock row order/tokens; append 3 rebased source rows and missing direct ELF depends.',
            'added_owners': ['/lib/modules/' + name for name in sorted(extras)], 'dependency_edits': edits},
        'config/modules.mk': {'original_sha256': sha256(old_config),
                              'modified_sha256': sha256(outputs['config/modules.mk']),
                              'algorithm': 'Keep original 457 candidate sequence; update supplement notes; append msm_kgsl.ko.'},
    }
    extra_report = {
        'schema_version': 1, 'scope': 'Common OrangeFox+AERA stock module supplement; static file/metadata closure only',
        'target_tree': str(TREE),
        'source_images': sources, 'fs_extraction_record_sha256': FS_RECORD_SHA256,
        'host_reader': {'path': str(DUMP), 'sha256': DUMP_SHA256, 'operation': 'read-only --ls/--cat',
                        'target_code_executed': False, 'filesystems_mounted': False},
        'selection': {'seed_requests': list(SEEDS), 'added_modules': sorted(extras),
                      'additional_modules_required_by_recursive_hard_depends': [],
                      'kgsl_hard_dependency_count': len(parsed['msm_kgsl.ko']['depends']),
                      'kgsl_providers_already_in_base': [by_name[normal(d)] for d in parsed['msm_kgsl.ko']['depends']],
                      'reason_for_system_dlkm_modules': 'rfkill/libarc4 are the only missing ELF hard providers in the original 484 pool; their consumer export CRC edges match.',
                      'whole_partition_copied': False},
        'inventory': {partition: {'module_root': IMAGES[partition]['root'],
                                 'entries': len(items),
                                 'module_files': sum(x['path'].endswith('.ko') for x in items),
                                 'inventory_sha256': sha256(json.dumps(items, sort_keys=True, separators=(',', ':')).encode())}
                      for partition, items in inventories.items()},
        'modules': [extras[name] for name in sorted(extras)],
        'stock_metadata_backups': stock_backups,
        'transformations': transformations,
        'closure': {'base_modules_exact': 484, 'extra_modules': 3, 'packaged_modules': len(module_bytes),
                    'elf_hard_dependencies_without_packaged_provider': missing_hard,
                    'installed_depmod_owner_count': len(rows), 'installed_depmod_missing_paths': [],
                    'installed_depmod_missing_direct_elf_edges': [],
                    'stock_recovery_requests_preserved': 457, 'total_requests_with_kgsl': 458,
                    'unique_requests_with_kgsl': 457,
                    'remaining_optional_softdeps': report['checks']['soft_dependencies_absent_from_entire_stock_pool']},
        'vermagic': {'base_484': base.VERMAGIC,
                     'extra': {name: parsed[name]['vermagic'] for name in sorted(extras)},
                     'all_match_base': False,
                     'boundary': 'Different release/localversion strings are recorded unchanged; acceptance by custom oki has not been demonstrated.'},
        'crc_audit': crc,
        'limitations': [
            'All 487 ELF depends names have packaged providers; this does not resolve every undefined ELF symbol against the running kernel.',
            'Stock source depmod spans separate builtin/module layouts; msm_kgsl lists 5 source depmod providers but 17 ELF module dependencies.',
            'No custom oki vmlinux/Module.symvers, kernel configuration, trusted-key policy, or runtime module loading was validated.',
            'The system_dlkm module release and vendor_dlkm KGSL release differ from the vendor_boot base release; no vermagic or CRC was patched.',
            'Optional soft dependencies, hardware variant selection, firmware, GPU userspace drivers and actual /dev/kgsl readiness remain separate integration boundaries.',
            'No target execution, module loading, compilation, kernel copying, flashing, phone access or network access was performed.',
        ],
    }
    extra_json = (json.dumps(extra_report, indent=2, ensure_ascii=False) + '\n').encode()
    outputs['provenance/extra-modules.json'] = extra_json
    report['stock_baseline_counts'] = dict(report['counts'])
    report['counts'].update(kernel_modules=487, module_directory_regular_files=493,
                            recovery_requests=458, unique_recovery_requests=457)
    report['scope'] += '; installed overlay includes the explicitly audited stock DLKM supplement'
    report['overlay_transformations'] = {
        'audit_file': 'provenance/extra-modules.json', 'audit_sha256': sha256(extra_json),
        'stock_metadata_backup_directory': 'provenance/stock-modules',
        'original_484_modules_remain_exact': True, 'extra_modules': sorted(extras),
        'changed_installed_metadata': ['modules.dep'],
        'installed_elf_hard_dependencies_missing': {}, 'installed_depmod_paths_missing': [],
        'cross_module_crc_comparisons': crc['comparison_count'], 'cross_module_crc_mismatches': [],
        'validation_policy': 'Recompute transform from pinned images; --verify requires exact final bytes and every stock backup.',
    }
    for metadata in report['metadata']:
        name = metadata['file']
        metadata['stock_archive_path'] = 'provenance/stock-modules/' + name
        metadata['installed_sha256'] = sha256(outputs[base.MODULE_PREFIX + name])
        metadata['installed_byte_for_byte_stock'] = metadata['installed_sha256'] == metadata['sha256']
    report['loader_integration']['config_sha256'] = sha256(outputs['config/modules.mk'])
    report['loader_integration']['confirmed_macros']['TW_LOAD_VENDOR_MODULES'] = '457 original ordered candidates plus explicit msm_kgsl.ko'
    report['loader_integration']['selection_policy'] += ' Add only KGSL and the missing rfkill/libarc4 providers.'
    report['limitations'].append('Installed modules.dep is the explicitly recorded transformation; original six metadata files remain exact in provenance/stock-modules.')
    outputs['provenance/modules.json'] = (json.dumps(report, indent=2, ensure_ascii=False) + '\n').encode()
    return outputs, report, original_outputs


def preflight(base, outputs, original_outputs=None):
    """Only dry-run/apply can recognize an exact, explicitly audited old state."""
    module_directory = base.TREE / base.MODULE_PREFIX.rstrip('/')
    try:
        descriptor = base.open_directory(module_directory)
    except FileNotFoundError:
        descriptor = None
    if descriptor is not None:
        try:
            allowed = {PurePosixPath(p).name for p in outputs if p.startswith(base.MODULE_PREFIX)}
            require(set(os.listdir(descriptor)) <= allowed, 'Unexpected module directory entry')
        finally:
            os.close(descriptor)
    states = {}
    for relative, expected in outputs.items():
        try:
            states[relative] = base.inspect_file(relative, expected)
        except ValueError:
            require(original_outputs is not None and relative in original_outputs and
                    original_outputs[relative] != expected,
                    'Unaudited or mismatching output: ' + relative)
            require(base.inspect_file(relative, original_outputs[relative]) == 'matching',
                    'Output does not match the audited original: ' + relative)
            states[relative] = 'audited-original-to-transform'
    states[base.VENDOR_LINK] = base.inspect_link()
    return states


def apply_outputs(base, outputs, originals, states):
    # Complete stock backups and missing supplements before replacing any metadata.
    missing = {path: data for path, data in outputs.items() if states[path] == 'missing'}
    base.write_missing(missing, states)
    for relative, expected in outputs.items():
        if states[relative] != 'audited-original-to-transform':
            continue
        require(base.inspect_file(relative, originals[relative]) == 'matching',
                'Audited original changed before replacement: ' + relative)
        if relative == base.MODULE_PREFIX + 'modules.dep':
            require(base.inspect_file('provenance/stock-modules/modules.dep', originals[relative]) == 'matching',
                    'Original modules.dep must be archived first')
        path = PurePosixPath(relative)
        parent = base.open_directory(base.TREE / str(path.parent))
        stage = None
        try:
            # /tmp/opencode can be a different filesystem. Stage only inside the
            # authorized module directory so each audited replacement is atomic.
            staging_directory = base.TREE / base.MODULE_PREFIX.rstrip('/')
            stage_directory_fd = base.open_directory(staging_directory)
            os.close(stage_directory_fd)
            with tempfile.NamedTemporaryFile(prefix='.ace5-modules-transition-',
                                             dir=str(staging_directory), delete=False) as stream:
                stage = Path(stream.name)
                os.fchmod(stream.fileno(), 0o644)
                stream.write(expected)
                stream.flush()
                os.fsync(stream.fileno())
            require(base.inspect_file(relative, originals[relative]) == 'matching',
                    'Refuse replacing a concurrently changed output: ' + relative)
            os.replace(str(stage), path.name, dst_dir_fd=parent)
            stage = None
            os.fsync(parent)
        finally:
            if stage is not None:
                stage.unlink(missing_ok=True)
            os.close(parent)


def load_base():
    spec = importlib.util.spec_from_file_location('ace5_stock_modules', TREE / 'tools/extract_modules.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


if __name__ == '__main__':
    try:
        load_base().main()
    except (OSError, ValueError, struct.error, UnicodeError, KeyError, subprocess.TimeoutExpired) as error:
        print('extract_extra_modules: ' + str(error), file=sys.stderr)
        sys.exit(1)
