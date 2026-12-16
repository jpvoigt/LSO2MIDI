import unittest
from importlib.resources import read_binary
from pathlib import Path

from lso2midi.converter import convert_bytes
from lso2midi.cubase import CubaseFile
from lso2midi.formats import MAGIC, FileFormat, detect_format
from lso2midi.midi import inspect_midi, variable_length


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
        self.assertEqual(sum(track["events"] - 4 for track in details[2:]), 1435)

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

    def test_cubase6_time_signature_changes_convert(self):
        data = self.sample("test-cubase6")
        cubase = CubaseFile.parse(data)
        midi = convert_bytes(data)

        self.assertEqual(
            cubase.time_signatures,
            [
                (1, 4, 2),
                (34560, 6, 3),
                (57600, 4, 2),
                (84480, 6, 3),
                (93120, 4, 2),
                (150720, 6, 3),
            ],
        )
        for timing, numerator, denominator in (
            (17280, 6, 3),
            (11520, 4, 2),
            (13440, 6, 3),
            (4320, 4, 2),
            (28800, 6, 3),
        ):
            event = (
                variable_length(timing)
                + b"\xFF\x58\x04"
                + bytes((numerator, denominator, 24, 8))
            )
            self.assertIn(event, midi)

    def test_cubase_short_midi_messages_keep_timing_and_channel(self):
        data = bytearray(0x240)
        root = 0x11305000
        data[:4] = MAGIC
        data[4:6] = (0x03E9).to_bytes(2, "big")
        data[0x0C:0x10] = root.to_bytes(4, "big")
        data[0x1A:0x1E] = (root + 0x80).to_bytes(4, "big")
        data[0x26:0x2A] = (120 * 65536).to_bytes(4, "big")
        data[0x80:0x84] = (root + 0x100).to_bytes(4, "big")
        data[0x101] = 0x94
        data[0x10F:0x115] = b"Mixed\0"

        messages = (
            (0xB2, b"\x63\x40"),
            (0xC2, b"\x0A"),
            (0xD2, b"\x46"),
            (0xE2, b"\x41\x01"),
            (0xA2, b"\x50\x3C"),
            (0x82, b"\x28\x3C"),
            (0x92, b"\x5A\x3D"),
        )
        cursor = 0x194
        expected = bytearray(b"\x00\xC2\x00")
        for index, (status, payload) in enumerate(messages, start=1):
            position = 0x9600 + index * 20
            timestamp = position.to_bytes(3, "big")
            data[cursor : cursor + 1] = bytes((status,))
            data[cursor + 1 : cursor + 4] = timestamp
            event_size = 5 if status >> 4 in (0xC, 0xD) else 6
            data[cursor + 4 : cursor + event_size] = payload
            cursor += event_size
            expected.extend((10, status))
            expected.extend(payload[::-1] if event_size == 6 else payload)

        data[cursor : cursor + 4] = b"\x7F\xFF\xFF\xFF"

        midi = convert_bytes(bytes(data))
        details = inspect_midi(midi)
        track_offset = 14 + 8 + int.from_bytes(midi[18:22], "big") + 8
        track_size = int.from_bytes(midi[track_offset + 4 : track_offset + 8], "big")
        track_data = midi[track_offset + 8 : track_offset + 8 + track_size]
        self.assertEqual(details[2]["channel"], 2)
        self.assertIn(expected, track_data)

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
