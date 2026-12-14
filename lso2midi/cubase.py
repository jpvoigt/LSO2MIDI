from __future__ import annotations

from dataclasses import dataclass

from .binary import real_offset
from .formats import MAGIC
from .lso import LogicEvent, Track

CUBASE_3_VERSION = 0x03E9
TRACK_HEADER = b"\x00\xF2\x00\x02"
TRACK_EVENT_OFFSET = 0xF2
EVENT_SIZE = 12
EVENT_TIME_ORIGIN = 0x9600
END_MARKER = b"\x7F\xFF\xFF\xFF"


@dataclass
class CubaseFile:
    bpm: float
    tracks: list[Track]

    @classmethod
    def parse(cls, data: bytes) -> "CubaseFile":
        if len(data) < 0x2C or data[:4] != MAGIC:
            raise ValueError("Not a Cubase song file")
        version = int.from_bytes(data[4:6], "big")
        if version != CUBASE_3_VERSION:
            raise ValueError(f"Unsupported Cubase song version: 0x{version:04X}")

        bpm = int.from_bytes(data[0x26:0x28], "big")
        if not 20 <= bpm <= 400:
            raise ValueError(f"Invalid Cubase tempo: {bpm}")

        tracks = cls._read_tracks(data)
        if not tracks:
            raise ValueError("No Cubase MIDI tracks found")
        return cls(float(bpm), tracks)

    @staticmethod
    def _read_tracks(data: bytes) -> list[Track]:
        table = real_offset(data, 0x1A, "big")
        tracks = []
        seen_offsets = set()
        cursor = table
        while cursor + 4 <= len(data):
            target = real_offset(data, cursor, "big")
            if target < 0 or target + 4 > len(data):
                break
            cursor += 4
            if target in seen_offsets or data[target : target + 4] != TRACK_HEADER:
                continue
            seen_offsets.add(target)
            tracks.append(CubaseFile._read_track(data, target))
        return tracks

    @staticmethod
    def _read_track(data: bytes, offset: int) -> Track:
        if offset + TRACK_EVENT_OFFSET >= len(data):
            raise ValueError(f"Truncated Cubase track at offset 0x{offset:X}")

        name_start = offset + 0x0F
        name_end = data.find(b"\0", name_start, min(offset + 0x80, len(data)))
        if name_end < 0:
            name_end = min(offset + 0x80, len(data))
        name = data[name_start:name_end].decode("mac_roman", errors="replace").strip()

        events = []
        cursor = offset + TRACK_EVENT_OFFSET
        previous_position = -1
        channel = None
        while cursor + EVENT_SIZE <= len(data):
            raw = data[cursor : cursor + EVENT_SIZE]
            if raw[:4] == END_MARKER:
                break
            status = raw[3]
            if status >> 4 != 0x9:
                raise ValueError(
                    f"Unsupported Cubase event 0x{status:02X} at offset 0x{cursor:X}"
                )
            absolute_position = int.from_bytes(raw[:3], "big")
            position = absolute_position - EVENT_TIME_ORIGIN
            if position < 0 or position < previous_position:
                raise ValueError(
                    f"Invalid Cubase event time at offset 0x{cursor:X}"
                )

            event_channel = status & 0x0F
            if channel is not None and channel != event_channel:
                raise ValueError(f"Mixed MIDI channels in Cubase track at 0x{offset:X}")
            channel = event_channel

            encoded_duration = int.from_bytes(raw[6:9], "big")
            duration = (0x1000000 - encoded_duration) & 0xFFFFFF
            if duration == 0:
                raise ValueError(
                    f"Invalid Cubase note duration at offset 0x{cursor:X}"
                )
            events.append(
                LogicEvent(status, position, raw[4], raw[5], duration, raw)
            )
            previous_position = position
            cursor += EVENT_SIZE
        else:
            raise ValueError(f"Unterminated Cubase track at offset 0x{offset:X}")

        if not events or channel is None:
            raise ValueError(f"Empty Cubase track at offset 0x{offset:X}")
        return Track(
            channel=channel + 1,
            name=name or "Cubase Track",
            length=max(event.position + event.length for event in events),
            position=0,
            loop=False,
            events=events,
        )
