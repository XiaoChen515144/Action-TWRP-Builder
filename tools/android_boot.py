"""Bounded Android v3/v4 boot ramdisk and newc readers; no target execution."""
import ctypes
import ctypes.util
from pathlib import PurePosixPath
import struct

LIMIT = 384 * 1024 * 1024


def align(n, boundary=4096):
    return (n + boundary - 1) // boundary * boundary


def decode(data):
    if data.startswith((b'070701', b'070702')):
        return data
    if data[:4] != b'\x02\x21\x4c\x18':
        raise ValueError('Expected newc or legacy LZ4 ramdisk')
    name = ctypes.util.find_library('lz4')
    if not name:
        raise ValueError('Host liblz4 unavailable')
    library = ctypes.CDLL(name)
    fn = library.LZ4_decompress_safe
    fn.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
    fn.restype = ctypes.c_int
    capacity = 8 * 1024 * 1024
    target = ctypes.create_string_buffer(capacity)
    out = bytearray()
    position = 4
    while position < len(data):
        if position + 4 > len(data):
            raise ValueError('Truncated LZ4 block length')
        size, = struct.unpack_from('<I', data, position)
        position += 4
        if not 0 < size <= capacity + capacity // 255 + 16 or position + size > len(data):
            raise ValueError('LZ4 block outside bounds')
        block = ctypes.create_string_buffer(data[position:position + size])
        n = fn(block, target, size, capacity)
        if n < 0 or len(out) + n > LIMIT:
            raise ValueError('Invalid/oversized LZ4 output')
        out.extend(target.raw[:n])
        position += size
    return bytes(out)


def entries(data):
    position = 0
    while position < len(data):
        while position < len(data) and data[position] == 0:
            position += 1
        if position == len(data):
            return
        if position + 110 > len(data):
            raise ValueError('Truncated newc header')
        header = data[position:position + 110]
        if header[:6] not in (b'070701', b'070702'):
            raise ValueError('Invalid newc magic')
        values = [int(header[6 + i * 8:14 + i * 8], 16) for i in range(13)]
        mode, size, namesize = values[1], values[6], values[11]
        start = position + 110
        end = start + namesize
        body = align(end, 4)
        if not 0 < namesize <= 4096 or end > len(data) or body + size > len(data):
            raise ValueError('newc record outside bounds')
        raw = data[start:end]
        if raw[-1:] != b'\0' or b'\0' in raw[:-1]:
            raise ValueError('Invalid newc name')
        name = raw[:-1].decode('utf-8')
        content = data[body:body + size]
        position = align(body + size, 4)
        if name == 'TRAILER!!!':
            continue
        p = PurePosixPath(name)
        if p.is_absolute() or '..' in p.parts or '\\' in name:
            raise ValueError('Unsafe newc member')
        if header[:6] == b'070702' and sum(content) & 0xffffffff != values[12]:
            raise ValueError('newc checksum mismatch')
        if p.as_posix() != '.':
            yield p.as_posix(), mode, content


def boot_ramdisk(path):
    with path.open('rb') as f:
        header = f.read(4096)
        if len(header) != 4096 or header[:8] != b'ANDROID!':
            raise ValueError('Expected Android boot image')
        kernel, ramdisk, osvalue, hsize = struct.unpack_from('<4I', header, 8)
        version, = struct.unpack_from('<I', header, 40)
        offset = 4096 + align(kernel)
        if version not in (3, 4) or hsize not in (1580, 1584) or ramdisk > LIMIT or offset + ramdisk > path.stat().st_size:
            raise ValueError('Unsupported/out-of-bounds Android image')
        layout = {'header_version': version, 'header_bytes': hsize, 'kernel_bytes': kernel,
                  'ramdisk_bytes': ramdisk, 'ramdisk_offset': offset,
                  'os_version': '%d.%d.%d' % ((osvalue >> 25) & 127, (osvalue >> 18) & 127, (osvalue >> 11) & 127),
                  'os_patch_month': '%04d-%02d' % (2000 + ((osvalue >> 4) & 127), osvalue & 15),
                  'cmdline': header[44:1580].split(b'\0', 1)[0].decode()}
        f.seek(offset)
        compressed = f.read(ramdisk)
    if not ramdisk:
        return {}, layout
    fs = {}
    for name, mode, data in entries(decode(compressed)):
        previous = fs.get(name)
        if previous and previous != (mode, data):
            raise ValueError('Conflicting duplicate archive member: ' + name)
        fs[name] = mode, data
    return fs, layout


def vendor_boot_ramdisk(path):
    with path.open('rb') as f:
        header = f.read(4096)
        if header[:8] != b'VNDRBOOT':
            raise ValueError('Expected vendor_boot image')
        version, page = struct.unpack_from('<II', header, 8)
        size, = struct.unpack_from('<I', header, 24)
        hsize, = struct.unpack_from('<I', header, 2096)
        offset = align(hsize, page)
        if version != 4 or page not in (4096, 8192, 16384) or size > LIMIT or offset + size > path.stat().st_size:
            raise ValueError('Unsupported/out-of-bounds vendor_boot')
        f.seek(offset)
        compressed = f.read(size)
    fs = {}
    for name, mode, content in entries(decode(compressed)):
        if name in fs and fs[name] != (mode, content):
            raise ValueError('Conflicting vendor ramdisk member')
        fs[name] = mode, content
    return fs
