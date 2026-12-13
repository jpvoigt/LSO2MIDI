import unittest

from lso2midi.converter import convert_bytes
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

    def test_conversion_rejects_missing_instrument_table(self):
        data = bytearray(0x200)
        data[4:6] = (0x207).to_bytes(2, "little")
        data[0x11A:0x11E] = (1200000).to_bytes(4, "little", signed=True)
        with self.assertRaisesRegex(ValueError, "instrument table"):
            convert_bytes(bytes(data))

    def test_minimal_micro_logic_file_converts_to_midi(self):
        data = bytearray(0x1800)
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
