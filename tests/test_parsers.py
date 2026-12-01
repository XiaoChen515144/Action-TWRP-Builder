import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from android_boot import entries, decode
from verify_tree import elf_header


def cpio(name, data=b'', mode=0o100644):
    raw = name.encode() + b'\0'
    values = [1, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(raw), 0]
    header = b'070701' + b''.join(('%08x' % x).encode() for x in values)
    result = header + raw
    result += b'\0' * (-len(result) % 4)
    result += data
    return result + b'\0' * (-len(result) % 4)


def elf(interpreter):
    data = bytearray(120 + len(interpreter))
    data[:6] = b'\x7fELF\x02\x01'
    struct.pack_into('<HH', data, 16, 3, 183)
    struct.pack_into('<Q', data, 32, 64)
    struct.pack_into('<HH', data, 54, 56, 1)
    struct.pack_into('<I', data, 64, 3)
    struct.pack_into('<Q', data, 72, 120)
    struct.pack_into('<Q', data, 96, len(interpreter))
    data[120:] = interpreter
    return bytes(data)


class Parsers(unittest.TestCase):
    def test_newc_payload(self):
        self.assertEqual(list(entries(cpio('lib/example', b'content')))[0][2], b'content')

    def test_newc_reject_parent(self):
        with self.assertRaises(ValueError):
            list(entries(cpio('../outside')))

    def test_newc_reject_absolute(self):
        with self.assertRaises(ValueError):
            list(entries(cpio('/outside')))

    def test_newc_reject_truncation(self):
        with self.assertRaises(ValueError):
            list(entries(cpio('example', b'content')[:-8]))

    def test_lz4_reject_truncated_length(self):
        with self.assertRaises(ValueError):
            decode(b'\x02\x21\x4c\x18\x01')

    def test_interpreter_zero_padding(self):
        self.assertEqual(elf_header(elf(b'/system/bin/linker64\0\0\0'))['interpreter'], '/system/bin/linker64')

    def test_interpreter_nonzero_suffix(self):
        with self.assertRaises(ValueError):
            elf_header(elf(b'/system/bin/linker64\0bad'))

    def test_interpreter_no_terminator(self):
        with self.assertRaises(ValueError):
            elf_header(elf(b'/system/bin/linker64'))

    def test_interpreter_relative(self):
        with self.assertRaises(ValueError):
            elf_header(elf(b'outside/linker64\0'))

    def test_segment_outside_file(self):
        with self.assertRaises(ValueError):
            elf_header(elf(b'/system/bin/linker64\0')[:-1])


if __name__ == '__main__':
    unittest.main()
