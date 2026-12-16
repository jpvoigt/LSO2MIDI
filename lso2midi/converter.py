from __future__ import annotations

from pathlib import Path

from .cubase import CubaseFile
from .formats import FileFormat, detect_format
from .lso import LSOFile, Track
from .midi import MIDITrack, make_midi_file


def _expand_loop(track: Track, stop: int) -> list:
    events = list(track.events)
    if not track.loop or not events:
        return events
    if track.length <= 0:
        raise ValueError(f"Looping track {track.name!r} has no positive duration")
    source_events = list(events)
    current_time = track.length
    multiplier = 1
    index = 0
    while current_time < stop:
        original = source_events[index]
        new_position = original.position + track.length * multiplier
        if new_position >= stop:
            break
        events.append(
            type(original)(
                original.status,
                new_position,
                original.second,
                original.third,
                original.length,
                original.raw,
            )
        )
        if index == len(source_events) - 1:
            multiplier += 1
            index = 0
        else:
            index += 1
        current_time = new_position
    return events


def _track_events(track: Track, stop: int) -> MIDITrack:
    scheduled: list[tuple[int, tuple]] = [
        (0, ("program", track.channel - 1, track.instrument))
    ]
    for event in _expand_loop(track, stop):
        absolute = track.position + event.position
        channel = track.channel - 1
        event_type = event.status >> 4
        if event_type == 0xB:
            scheduled.append((absolute, ("controller", channel, event.second, event.third)))
        elif event_type == 0xC:
            scheduled.append((absolute, ("program", channel, event.third)))
        elif event_type == 0xD:
            scheduled.append((absolute, ("channel_pressure", channel, event.third)))
        elif event_type == 0xE:
            scheduled.append((absolute, ("pitch", channel, event.second, event.third)))
        elif event_type == 0xA:
            scheduled.append((absolute, ("poly_pressure", channel, event.second, event.third)))
        elif event_type == 0x8:
            scheduled.append((absolute, ("note_off", channel, event.second, event.third)))
        elif event_type == 0x9 and event.length == 0:
            scheduled.append((absolute, ("note", channel, event.second, event.third)))
        else:
            scheduled.append((absolute, ("note", channel, event.second, event.third)))
            scheduled.append((absolute + event.length, ("note", channel, event.second, 0)))

    scheduled.sort(key=lambda item: item[0])
    encoded = []
    previous = 0
    for absolute, event in scheduled:
        if absolute < previous:
            raise ValueError(f"Track {track.name!r} contains negative event timing")
        encoded.append(((absolute - previous) // 2, event))
        previous = absolute
    return MIDITrack(track.channel - 1, track.name, encoded)


def convert_bytes(data: bytes) -> bytes:
    if detect_format(data) == FileFormat.CUBASE_3:
        cubase = CubaseFile.parse(data)
        midi_tracks = [
            _track_events(track, track.length) for track in cubase.tracks
        ]
        print(f"Detected Cubase song file with {len(midi_tracks)} tracks.")
        return make_midi_file(
            cubase.bpm,
            midi_tracks,
            [],
            [
                (timing // 2, numerator, denominator)
                for timing, numerator, denominator in cubase.time_signatures
            ],
        )

    lso = LSOFile.parse(data)
    channels: dict[int, list[Track]] = {}
    for track in lso.tracks:
        channels.setdefault(track.channel, []).append(track)
    midi_tracks = []
    for channel_tracks in channels.values():
        channel_tracks.sort(key=lambda track: track.position)
        for index, track in enumerate(channel_tracks):
            stop = (
                channel_tracks[index + 1].position
                if index + 1 < len(channel_tracks)
                else lso.song_length
            )
            print(f"Processing track {track.name!r}...")
            midi_tracks.append(_track_events(track, stop))
    tempos = [(timing // 2, tempo) for timing, tempo in lso.tempos]
    return make_midi_file(lso.bpm, midi_tracks, tempos)



def convert_file(input_path: Path, output_path: Path) -> None:
    source_data = input_path.read_bytes()
    midi_data = convert_bytes(source_data)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(midi_data)
    print("Wrote MIDI file to", output_path.relative_to(Path.cwd()))
