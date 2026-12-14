import unittest

from lso2midi.converter import convert_bytes
from lso2midi.formats import MAGIC
from lso2midi.lso import LSOFile, _header_bpm
from lso2midi.midi import inspect_midi


class LsoTests(unittest.TestCase):
    def test_truncated_lso_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "too small"):
            LSOFile.parse(b"short")

    def test_header_tempo_ignores_unused_fourth_byte(self):
        data = bytearray(0x11E)
        data[4:6] = (0x207).to_bytes(2, "little")
        data[0x11A:0x11E] = bytes((0x80, 0x4F, 0x12, 0xA0))

        self.assertEqual(_header_bpm(data), 120)

    def test_big_endian_pointers_and_table_marker(self):
        data = bytearray(0x2000)
        root = 0x11305000
        data[:4] = MAGIC
        data[0x0C:0x10] = root.to_bytes(4, "big")
        data[0x1A:0x1E] = (root + 0x100).to_bytes(4, "big")
        data[0x100:0x104] = (root + 0x1000).to_bytes(4, "big")
        data[0x104:0x108] = bytes.fromhex("00 b2 00 40")
        data[0x1000:0x1004] = bytes.fromhex("00 e8 00 40")
        parser = LSOFile(data, 0x1705, 120, {}, [], [], 0, "big")

        self.assertEqual(parser._track_offsets(), [0x1000])

    def test_big_endian_monophonic_track_decoding(self):
        data = bytearray(0x200)
        data[0x20:0x24] = bytes.fromhex("00 e8 00 40")
        name = b"Track One\0"
        data[0x20 + 0x2C : 0x20 + 0x2C + len(name)] = name
        stream = 0x20 + 0xE8
        data[stream : stream + 12] = bytes.fromhex(
            "00 96 00 90 3c 64 ff ff 00 80 00 00"
        )
        data[stream + 12 : stream + 24] = bytes.fromhex(
            "7f ff ff ff 00 00 00 e8 00 40 00 00"
        )
        parser = LSOFile(data, 0x1705, 120, {}, [], [], 0, "big")

        track = parser._parse_big_endian_track(0x20)
        self.assertEqual(track.name, "Track One")
        self.assertEqual(track.channel, 1)
        self.assertEqual(track.events[0].position, 0)
        self.assertEqual(track.events[0].second, 60)
        self.assertEqual(track.events[0].third, 100)
        self.assertEqual(track.events[0].length, 256)

    def test_big_endian_four_track_file_converts_to_midi(self):
        data = bytearray(0x2000)
        root = 0x11305000
        data[:4] = MAGIC
        data[4:6] = (0x1705).to_bytes(2, "little")
        data[0x0C:0x10] = root.to_bytes(4, "big")
        data[0x1A:0x1E] = (root + 0x100).to_bytes(4, "big")
        data[0x11A:0x11E] = (12_000_000).to_bytes(4, "little")
        blocks = [0x300, 0x500, 0x700, 0x900]
        for channel, block in enumerate(blocks):
            entry = 0x100 + channel * 4
            data[entry : entry + 4] = (root + block).to_bytes(4, "big")
            data[block : block + 4] = bytes.fromhex("00 e8 00 40")
            name = f"Track {channel + 1}".encode("ascii") + b"\0"
            data[block + 0x2C : block + 0x2C + len(name)] = name
            stream = block + 0xE8
            timestamp = 0x9600 + channel * 120
            event = timestamp.to_bytes(3, "big") + bytes(
                (0x90 | channel, 60 + channel, 100, 0xFF, 0xFF, 0x00, 0x80, 0, 0)
            )
            data[stream : stream + 12] = event
            data[stream + 12 : stream + 24] = bytes.fromhex(
                "7f ff ff ff 00 00 00 e8 00 40 00 00"
            )
        data[0x110:0x114] = bytes.fromhex("00 b2 00 40")

        details = inspect_midi(convert_bytes(bytes(data)))
        self.assertEqual(details[0]["header"], (1, 5, 480))
        self.assertEqual(
            [(track["name"], track["channel"]) for track in details[2:]],
            [("Track 1", 0), ("Track 2", 1), ("Track 3", 2), ("Track 4", 3)],
        )
        self.assertTrue(all(track["events"] == 6 for track in details[2:]))

    def test_conversion_rejects_missing_instrument_table(self):
        data = bytearray(0x200)
        data[:4] = MAGIC
        data[4:6] = (0x207).to_bytes(2, "little")
        data[0x11A:0x11E] = (1200000).to_bytes(4, "little", signed=True)
        with self.assertRaisesRegex(ValueError, "instrument table"):
            convert_bytes(bytes(data))

    def test_minimal_micro_logic_file_converts_to_midi(self):
        data = bytearray(0x1800)
        data[:4] = MAGIC
        data[4:6] = (0x207).to_bytes(2, "little")
        data[0x11A:0x11E] = (1200000).to_bytes(4, "little", signed=True)
        data[0x1A:0x1E] = (0x1100).to_bytes(4, "little")
        for channel in range(16):
            entry = 0x760 + channel * 0x60
            data[entry : entry + 4] = (0x52).to_bytes(4, "little")
            data[entry + 0x4C] = channel
        data[0x1100:0x1104] = (0x1200).to_bytes(4, "little")
        data[0x1104:0x1108] = (0x94).to_bytes(4, "little")

        track = 0x1200
        data[track : track + 4] = bytes((0xCA, 0x00, 0x03, 0x00))
        data[track + 0x33 : track + 0x37] = (1000).to_bytes(4, "little")
        data[track + 0x7C : track + 0x80] = (64).to_bytes(4, "little")
        event = track + 0xCA
        data[event : event + 12] = bytes((0x90, 0, 0x96, 0, 90, 60, 0, 0x88, 0xFF, 0xFF, 0, 0))
        data[event + 12 : event + 16] = bytes((0xF1, 0xFF, 0xFF, 0x7F))

        data[0x7BC:0x7C0] = (0x1400).to_bytes(4, "little")
        data[0x1400:0x1404] = (0x1500).to_bytes(4, "little")
        data[0x1500] = 0
        data[0x1537:0x153B] = (1000).to_bytes(4, "little")

        result = inspect_midi(convert_bytes(bytes(data)))
        self.assertEqual(result[0]["header"], (1, 2, 480))
        self.assertEqual(result[2]["name"], "\0")
        self.assertEqual(result[2]["events"], 6)
        self.assertEqual(result[2]["delta"], 60)


if __name__ == "__main__":
    unittest.main()
