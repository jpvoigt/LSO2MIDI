import unittest

from lso2midi.midi import MIDITrack, inspect_midi, make_midi_file, variable_length


class MidiTests(unittest.TestCase):
    def test_variable_length_boundaries(self):
        self.assertEqual(variable_length(0), b"\x00")
        self.assertEqual(variable_length(127), b"\x7f")
        self.assertEqual(variable_length(128), b"\x81\x00")
        self.assertEqual(variable_length(0x3FFF), b"\xff\x7f")

    def test_serialized_midi_has_valid_track_sizes(self):
        track = MIDITrack(
            channel=0,
            name="Piano",
            events=[(0, ("program", 0, 4)), (240, ("note", 0, 60, 90))],
        )
        data = make_midi_file(120, [track], [])
        details = inspect_midi(data)
        self.assertEqual(details[0]["header"], (1, 2, 480))
        self.assertEqual(details[2]["name"], "Piano")
        self.assertEqual(details[2]["events"], 5)
        self.assertEqual(details[2]["delta"], 240)

    def test_tempo_events_keep_source_delta_times(self):
        data = make_midi_file(120, [], [(120, 100), (240, 80)])
        details = inspect_midi(data)
        self.assertEqual(details[1]["delta"], 360)

    def test_invalid_midi_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "MThd"):
            inspect_midi(b"not midi")


if __name__ == "__main__":
    unittest.main()
