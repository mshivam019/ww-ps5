#!/usr/bin/env python3
"""Cemu keys.txt support of the disc extractor, on a synthetic image (no game data)."""
import hashlib
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
from Crypto.Cipher import AES
import wudextract as w

DISC, COMMON, TITLE, OTHER = (hashlib.md5(n).digest() for n in (b'disc', b'common', b'title', b'other'))
TITLE_ID = bytes.fromhex('0005000010143500')


def enc(key, data, iv=bytes(16)):
    return AES.new(key, AES.MODE_CBC, iv).encrypt(data + bytes(-len(data) % 16))


def fst(files):
    """One raw cluster at sector 1; files are (path, data offset, size), one folder deep."""
    names, rows, index = b'\0', [], 1
    for path, offset, size in files:
        folder, name = path.split('/')
        rows.append((1 << 24 | len(names), 0, index + 2, 0, 0)); names += folder.encode() + b'\0'
        rows.append((len(names), offset, size, 0, 0)); names += name.encode() + b'\0'
        index += 2
    rows.insert(0, (1 << 24, 0, index, 0, 0))
    head = struct.pack('>III', 0x46535400, 1, 1) + bytes(0x14)
    return head + struct.pack('>II', 1, 4) + bytes(0x18) + b''.join(struct.pack('>IIIHH', *r) for r in rows) + names


def image():
    S = w.SECTOR
    out = bytearray(S * 16)
    out[S * 2:S * 2 + 4] = struct.pack('>I', 0xCC549EB9)
    table = bytearray(S)
    struct.pack_into('>I', table, 0, 0xCCA6E67B); struct.pack_into('>I', table, 0x1C, 2)
    for i, (name, sector) in enumerate((('SI', 4), ('GM0005000010143500', 10))):
        table[0x800 + i * 0x80:0x800 + i * 0x80 + len(name)] = name.encode()
        struct.pack_into('>I', table, 0x800 + i * 0x80 + 0x20, sector)
    out[S * 3:S * 4] = enc(DISC, bytes(table))
    ticket = bytearray(0x200)
    ticket[0x1BF:0x1CF] = enc(COMMON, TITLE, TITLE_ID + bytes(8)); ticket[0x1DC:0x1E4] = TITLE_ID
    for sector, key, files, payload in ((4, DISC, [('01/title.tik', 0, len(ticket))], bytes(ticket)),
                                        (10, TITLE, [('code/a.txt', 0, 5)], b'hello')):
        body = fst(files)
        struct.pack_into('>II', out, S * sector + 0x14, len(body), 2)
        sealed = enc(key, body); out[S * (sector + 2):S * (sector + 2) + len(sealed)] = sealed
        data = enc(key, payload.ljust(S, b'\0')); out[S * (sector + 1):S * (sector + 2)] = data
    return bytes(out)


class KeysTxt(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(); self.addCleanup(self.dir.cleanup)
        self.path = Path(self.dir.name)
        (self.path / 'game.wud').write_bytes(image())

    def open(self, disc, common):
        for name, data in (('disc', disc), ('common', common)):
            (self.path / name).write_bytes(data)
        _, game, title = w.open_disc(str(self.path / 'game.wud'), str(self.path / 'disc'), str(self.path / 'common'))
        self.addCleanup(game.wud.f.close)
        entry = next(e for e in game.entries if e.path == 'code/a.txt')
        with open(self.path / 'out', 'wb') as out:
            game.read_file(entry, out)
        return title, (self.path / 'out').read_bytes()

    def test_separate_key_files_still_work(self):
        for disc, common in ((DISC, COMMON), (DISC.hex().encode() + b'\r\n', COMMON.hex().upper().encode())):
            self.assertEqual(self.open(disc, common), (TITLE_ID.hex(), b'hello'))

    def test_cemu_keys_txt_in_any_order(self):
        lines = ['\ufeff# this file contains keys needed for decryption', '', OTHER.hex() + ' # Another game',
                 COMMON.hex().upper() + ' # Wii U common key', 'not a key', '  ' + DISC.hex() + '# Wind Waker HD']
        for order in (lines, lines[:1] + lines[:0:-1]):
            text = '\r\n'.join(order).encode()
            self.assertEqual(self.open(text, text), (TITLE_ID.hex(), b'hello'))

    def test_missing_keys_are_named(self):
        only = lambda *keys: '\n'.join(k.hex() for k in keys).encode()
        with self.assertRaisesRegex(ValueError, "this disc's key"):
            self.open(only(OTHER, COMMON), only(COMMON))
        with self.assertRaisesRegex(ValueError, 'common key'):
            self.open(only(DISC), only(DISC, OTHER))


if __name__ == '__main__':
    unittest.main()
