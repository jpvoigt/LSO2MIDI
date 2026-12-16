from __future__ import annotations

from dataclasses import dataclass

from .binary import real_offset
from .formats import MAGIC
from .lso import LogicEvent, Track

CUBASE_3_VERSION = 0x03E9
TRACK_TYPES = {0x94, 0xCA, 0xF2}
EVENT_SIZE = 12
EVENT_TIME_ORIGIN = 0x9600
TIME_SIGNATURE_RECORD_SIZE = 18
END_PREFIX = b"\x7F\xFF\xFF"
END_STATUSES = {0xF1, 0xFF}


@dataclass
class CubaseFile:
    bpm: float
    tracks: list[Track]
    time_signatures: list[tuple[int, int, int]]

    @classmethod
    def parse(cls, data: bytes) -> "CubaseFile":
        if len(data) < 0x2C or data[:4] != MAGIC:
            raise ValueError("Not a Cubase song file")
        version = int.from_bytes(data[4:6], "big")
        if version != CUBASE_3_VERSION:
            raise ValueError(f"Unsupported Cubase song version: 0x{version:04X}")

        bpm = int.from_bytes(data[0x26:0x2A], "big") / 65536
        if bpm < 20:
            raise ValueError(f"Invalid Cubase tempo: {bpm}")

        tracks = cls._read_tracks(data)
        if not tracks:
            raise ValueError("No Cubase MIDI tracks found")
        return cls(float(bpm), tracks, cls._read_time_signatures(data))

    @staticmethod
    def _read_time_signatures(data: bytes) -> list[tuple[int, int, int]]:
        marker = b"\x00\x20Sequence\x00"
        search_from = 0
        while (name_offset := data.find(marker, search_from)) >= 0:
            search_from = name_offset + len(marker)
            track_offset = name_offset + 2 - 0x0F
            if track_offset + 1 >= len(data) or data[track_offset + 1] != 0x94:
                continue

            stream_start = track_offset + 0x94
            cursor = stream_start
            end = len(data)
            while cursor + 4 <= len(data):
                if (
                    data[cursor : cursor + 3] == END_PREFIX
                    and data[cursor + 3] in END_STATUSES
                ):
                    end = cursor
                    break
                cursor += 1
            if end == len(data):
                continue

            signatures = []
            cursor = stream_start
            while cursor + 6 <= end:
                numerator, denominator = data[cursor + 1 : cursor + 3]
                if data[cursor] == 0x10 and numerator and denominator <= 7:
                    break
                cursor += 1

            while cursor + 6 <= end:
                numerator, denominator = data[cursor + 1 : cursor + 3]
                if data[cursor] != 0x10 or not numerator or denominator > 7:
                    break
                encoded_position = int.from_bytes(
                    data[cursor + 3 : cursor + 6], "big"
                )
                if encoded_position == 0:
                    break
                absolute_position = 0x1000000 - encoded_position
                position = absolute_position - EVENT_TIME_ORIGIN
                if position < 0 or (
                    signatures and position < signatures[-1][0]
                ):
                    break
                signatures.append((position, numerator, denominator))
                cursor += TIME_SIGNATURE_RECORD_SIZE
            if signatures:
                return signatures
        return []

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
            track_type = data[target + 1]
            if target in seen_offsets or track_type not in TRACK_TYPES:
                continue
            seen_offsets.add(target)
            tracks.extend(CubaseFile._read_track(data, target))
        return tracks

    @staticmethod
    def _read_track(data: bytes, offset: int) -> list[Track]:
        track_type = data[offset + 1]
        if track_type not in TRACK_TYPES:
            raise ValueError(f"Unsupported Cubase track type at offset 0x{offset:X}")
        if offset + track_type >= len(data):
            raise ValueError(f"Truncated Cubase track at offset 0x{offset:X}")

        name_start = offset + 0x0F
        name_end = data.find(b"\0", name_start, min(offset + 0x80, len(data)))
        if name_end < 0:
            name_end = min(offset + 0x80, len(data))
        name = data[name_start:name_end].decode("mac_roman", errors="replace").strip()

        events_by_channel: dict[int, list[LogicEvent]] = {}
        cursor = offset + track_type
        previous_position = -1
        while cursor < len(data):
            if cursor + 4 > len(data):
                raise ValueError(f"Truncated Cubase event at offset 0x{cursor:X}")
            if data[cursor : cursor + 3] == END_PREFIX and data[cursor + 3] in END_STATUSES:
                break

            if cursor + EVENT_SIZE <= len(data):
                raw = data[cursor : cursor + EVENT_SIZE]
                status = raw[3]
                absolute_position = int.from_bytes(raw[:3], "big")
                if (
                    raw[0] < 0x80
                    and status >> 4 == 0x9
                    and absolute_position >= EVENT_TIME_ORIGIN
                ):
                    position = absolute_position - EVENT_TIME_ORIGIN
                    if position < 0 or position < previous_position:
                        raise ValueError(
                            f"Invalid Cubase event time at offset 0x{cursor:X}"
                        )
                    event_channel = status & 0x0F
                    encoded_duration = int.from_bytes(raw[6:9], "big")
                    duration = (0x1000000 - encoded_duration) & 0xFFFFFF
                    if duration == 0:
                        raise ValueError(
                            f"Invalid Cubase note duration at offset 0x{cursor:X}"
                        )
                    events_by_channel.setdefault(event_channel, []).append(
                        LogicEvent(status, position, raw[4], raw[5], duration, raw)
                    )
                    previous_position = position
                    cursor += EVENT_SIZE
                    continue

            status = data[cursor]
            event_type = status >> 4
            if event_type in (0x8, 0x9, 0xA, 0xB, 0xC, 0xD, 0xE):
                event_size = 6 if event_type not in (0xC, 0xD) else 5
                if cursor + event_size > len(data):
                    raise ValueError(f"Truncated Cubase event at offset 0x{cursor:X}")
                raw = data[cursor : cursor + event_size]
                absolute_position = int.from_bytes(raw[1:4], "big")
                position = max(absolute_position - EVENT_TIME_ORIGIN, 0)
                event_channel = status & 0x0F
                second = raw[5] & 0x7F if event_size == 6 else 0
                events_by_channel.setdefault(event_channel, []).append(
                    LogicEvent(status, position, second, raw[4] & 0x7F, 0, raw)
                )
                cursor += event_size
                continue
            if status == 0:
                # Cubase sequence blocks can contain padding between events.
                cursor += 1
                continue
            if status in END_STATUSES:
                break
            if event_type == 0xF:
                raise ValueError(
                    f"Unsupported Cubase system event 0x{status:02X} at offset 0x{cursor:X}"
                )
            else:
                raise ValueError(
                    f"Unsupported Cubase event 0x{status:02X} at offset 0x{cursor:X}"
                )

        else:
            raise ValueError(f"Unterminated Cubase track at offset 0x{offset:X}")

        if not events_by_channel:
            if track_type == 0x94:
                return []
            raise ValueError(f"Empty Cubase track at offset 0x{offset:X}")
        return [
            Track(
                channel=channel + 1,
                name=name or "Cubase Track",
                length=max(event.position + event.length for event in events),
                position=0,
                loop=False,
                events=events,
            )
            for channel, events in sorted(events_by_channel.items())
        ]
