from __future__ import annotations

import argparse
import sys

from .midi import inspect_midi


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="midi-inspect", description="Show a summary of a Standard MIDI file."
    )
    parser.add_argument("midi_file", help="MIDI file to inspect")
    args = parser.parse_args(argv)
    try:
        with open(args.midi_file, "rb") as midi_file:
            details = inspect_midi(midi_file.read())
    except (OSError, ValueError) as error:
        print(f"midi-inspect: {error}", file=sys.stderr)
        return 1

    format_type, track_count, division = details[0]["header"]
    print("MIDI Header")
    print("-----------")
    print(
        f"Chunk Type: MThd, Size: 6, Format: {format_type:02X}, "
        f"NTRKS: {track_count:02X}, Division: {division:02X}"
    )
    for track in details[1:]:
        print(
            f"\nTrack ({track['name']} - {track['channel']}), Size: {track['size']}, "
            f"Total Events: {track['events']} Total Delta: {track['delta']}"
        )
    print("\nDone.")
    return 0
