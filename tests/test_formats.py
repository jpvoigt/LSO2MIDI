import unittest
from pathlib import Path

from lso2midi.converter import convert_bytes
from lso2midi.cubase import CubaseFile
from lso2midi.formats import FileFormat, detect_format
from lso2midi.midi import inspect_midi


class FormatTests(unittest.TestCase):
    def test_detects_cubase_from_header_without_extension(self):
        data = (Path(__file__).resolve().parents[1] / "test-cubase").read_bytes()

        self.assertEqual(detect_format(data), FileFormat.CUBASE_3)

    def test_cubase_master_sample_converts_to_midi(self):
        data = (Path(__file__).resolve().parents[1] / "test-cubase").read_bytes()

        details = inspect_midi(convert_bytes(data))

        self.assertEqual(CubaseFile.parse(data).bpm, 150)
        self.assertEqual(details[0]["header"], (1, 2, 480))
        self.assertEqual(details[2]["name"], "Cha 3*recorded")
        self.assertEqual(details[2]["channel"], 0)
        self.assertEqual(details[2]["events"], 894)
        self.assertIn(b"\xFF\x51\x03\x06\x1A\x80", convert_bytes(data))

    def test_detects_micrologic_207_and_logic_headers(self):
        micrologic = bytearray(6)
        micrologic[:4] = b"\xAB\xC0\x47\x13"
        micrologic[4:6] = (0x0207).to_bytes(2, "little")
        self.assertEqual(detect_format(micrologic), FileFormat.MICROLOGIC_207)

        logic = bytearray(0x40)
        logic[:4] = b"\xAB\xC0\x47\x13"
        logic[4:6] = (0x0400).to_bytes(2, "little")
        logic[0x1A:0x1E] = (0x20).to_bytes(4, "little")
        self.assertEqual(detect_format(logic), FileFormat.LOGIC)

    def test_detects_legacy_big_endian_lso(self):
        data = (Path(__file__).resolve().parents[1] / "test.lso").read_bytes()

        self.assertEqual(detect_format(data), FileFormat.LEGACY_LSO)


if __name__ == "__main__":
    unittest.main()
