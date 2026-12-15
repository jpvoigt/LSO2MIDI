import unittest
from importlib.resources import read_binary
from pathlib import Path

from lso2midi.converter import convert_bytes
from lso2midi.cubase import CubaseFile
from lso2midi.formats import FileFormat, detect_format
from lso2midi.midi import inspect_midi


class FormatTests(unittest.TestCase):
    @staticmethod
    def sample(name: str) -> bytes:
        return read_binary('tests', name)
        # return (Path(__file__).resolve().parents[1] / name).read_bytes()

    def test_detects_cubase_from_header_without_extension(self):
        data = self.sample("test-cubase1")

        self.assertEqual(detect_format(data), FileFormat.CUBASE_3)

    def test_cubase_master_sample_converts_to_midi(self):
        data = self.sample("test-cubase1")

        details = inspect_midi(convert_bytes(data))

        self.assertEqual(CubaseFile.parse(data).bpm, 150)
        self.assertEqual(details[0]["header"], (1, 2, 480))
        self.assertEqual(details[2]["name"], "Cha 3*recorded")
        self.assertEqual(details[2]["channel"], 0)
        self.assertEqual(details[2]["events"], 894)
        self.assertIn(b"\xFF\x51\x03\x06\x1A\x80", convert_bytes(data))

    def test_cubase2_mixed_events_and_channels_convert(self):
        data = self.sample("test-cubase2")

        details = inspect_midi(convert_bytes(data))

        self.assertEqual(detect_format(data), FileFormat.CUBASE_3)
        self.assertEqual(details[0]["header"], (1, 44, 480))
        self.assertEqual({track["channel"] for track in details[2:]}, {0, 2})
        self.assertEqual(sum((track["events"] - 4) // 2 for track in details[2:]), 708)

    def test_cubase3_ca_records_convert(self):
        data = self.sample("test-cubase3")

        details = inspect_midi(convert_bytes(data))

        self.assertEqual(detect_format(data), FileFormat.CUBASE_3)
        self.assertEqual(details[0]["header"], (1, 2, 480))
        self.assertEqual(details[2]["name"], "Sequence")
        self.assertEqual(details[2]["events"], 292)

    def test_cubase4_fixed_point_tempo_converts(self):
        data = self.sample("test-cubase4")
        midi = convert_bytes(data)
        details = inspect_midi(midi)

        self.assertEqual(CubaseFile.parse(data).bpm, 586.453125)
        self.assertEqual(details[0]["header"], (1, 3, 480))
        self.assertIn(
            b"\xFF\x51\x03" + int(60_000_000 / 586.453125).to_bytes(3, "big"),
            midi,
        )

    def test_cubase5_type_94_track_converts(self):
        data = self.sample("test-cubase5")

        details = inspect_midi(convert_bytes(data))

        self.assertEqual(detect_format(data), FileFormat.CUBASE_3)
        self.assertEqual(details[0]["header"], (1, 2, 480))
        self.assertEqual(details[2]["name"], "Cha 1*recorded")
        self.assertEqual(details[2]["channel"], 0)
        self.assertEqual(details[2]["events"], 102)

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
        data = self.sample("test.lso")

        self.assertEqual(detect_format(data), FileFormat.LEGACY_LSO)


if __name__ == "__main__":
    unittest.main()
