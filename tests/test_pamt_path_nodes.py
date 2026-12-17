import struct
import tempfile
import unittest
from pathlib import Path

from crimson0020.archive import ArchiveFormatError, parse_pamt


def _varint(value: int) -> bytes:
    encoded = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            encoded.append(byte | 0x80)
            continue
        encoded.append(byte)
        return bytes(encoded)


def _relative_node(delta: int, name: str) -> bytes:
    encoded = name.encode("utf-8")
    return _varint(delta) + bytes([len(encoded)]) + encoded


def _absolute_node(parent: int, name: str) -> bytes:
    encoded = name.encode("utf-8")
    return struct.pack("<IB", parent, len(encoded)) + encoded


def _write_pamt(package: Path, payload: bytes) -> None:
    (package / "0.pamt").write_bytes(payload)


class PamtPathNodeTests(unittest.TestCase):
    def test_relative_utf8_suffixes_survive_section_length_byte(self) -> None:
        folder_root = _relative_node(0, "gamedata")
        folder = folder_root + _relative_node(len(folder_root), "/eng")
        stem = "x" * 233
        suffix = "_가"
        first = _relative_node(0, stem)
        second = _relative_node(len(first), suffix)
        node_section = first + second
        self.assertEqual(0xF2, len(node_section))
        self.assertEqual(b"\xf2", struct.pack("<I", len(node_section))[:1])

        payload = bytearray(struct.pack("<II", 0, 1))
        payload += struct.pack("<II", 0, 0)
        payload += struct.pack("<II", 0, 16)
        payload += struct.pack("<I", len(folder)) + folder
        payload += struct.pack("<I", len(node_section)) + node_section
        payload += struct.pack("<I", 1)
        payload += struct.pack("<IIII", 0, len(folder_root), 0, 1)
        payload += struct.pack("<I", 1)
        payload += struct.pack("<IIIII", len(first), 0, 16, 16, 0x01020000)
        extensions = b"\x00.paloc\x00"
        payload += struct.pack("<I", len(extensions)) + extensions

        with tempfile.TemporaryDirectory() as temp_dir:
            package = Path(temp_dir)
            _write_pamt(package, bytes(payload))
            index = parse_pamt(package / "0.pamt", package)

        self.assertEqual(
            [f"gamedata/eng/{stem}{suffix}.paloc"],
            [entry.path for entry in index.entries],
        )
        entry = index.entries[0]
        self.assertEqual(0, entry.paz_index)
        self.assertEqual(2, entry.compression_type)

    def test_absolute_utf8_names_stay_unchanged(self) -> None:
        filename = "localizationstring_eng.paloc"
        folder = _absolute_node(0xFFFFFFFF, "gamedata")
        node = _absolute_node(0xFFFFFFFF, filename)
        payload = bytearray(struct.pack("<II", 0, 1))
        payload += struct.pack("<II", 0, 0)
        payload += struct.pack("<II", 0, 16)
        payload += struct.pack("<I", len(folder)) + folder
        payload += struct.pack("<I", len(node)) + node
        payload += struct.pack("<II", 0, 0)
        payload += struct.pack("<IIIII", 0, 0, 16, 16, 0x00020000)

        with tempfile.TemporaryDirectory() as temp_dir:
            package = Path(temp_dir)
            _write_pamt(package, bytes(payload))
            index = parse_pamt(package / "0.pamt", package)

        self.assertEqual([f"gamedata/{filename}"], [entry.path for entry in index.entries])
        self.assertEqual(filename, index.entries[0].path.split("/", 1)[1])

    def test_legacy_invalid_utf8_name_is_still_reported(self) -> None:
        folder = _absolute_node(0xFFFFFFFF, "gamedata")
        node = struct.pack("<IB", 0xFFFFFFFF, 2) + bytes((0xF2, 0x41))
        payload = bytearray(struct.pack("<II", 0, 1))
        payload += struct.pack("<II", 0, 0)
        payload += struct.pack("<II", 0, 16)
        payload += struct.pack("<I", len(folder)) + folder
        payload += struct.pack("<I", len(node)) + node
        payload += struct.pack("<II", 0, 0)
        payload += struct.pack("<IIIII", 0, 0, 16, 16, 0x00020000)

        with tempfile.TemporaryDirectory() as temp_dir:
            package = Path(temp_dir)
            _write_pamt(package, bytes(payload))
            with self.assertRaises(ArchiveFormatError) as raised:
                parse_pamt(package / "0.pamt", package)

        message = str(raised.exception)
        self.assertIn("Invalid UTF-8", message)
        self.assertIn("0xf2", message)
