from __future__ import annotations

from dataclasses import dataclass, field

from .binary import find_pattern, int32, real_offset, subpattern, uint16, uint24_signed

TRACK_HEADERS = {0x000300CA, 0x00030094, 0x000300F2, 0x000200CA}
END_MARKERS = (0x7FFFFFF1, 0x7FFFFFFF)


def _header_bpm(data: bytes) -> int:
    bpm_bytes = bytearray(data[0x11A : 0x11E])
    if len(bpm_bytes) != 4:
        raise ValueError("LSO file is too small to contain its tempo")
    bpm_bytes[3] = 0
    return int.from_bytes(bpm_bytes, "little") // 10000


@dataclass
class LogicEvent:
    status: int
    position: int
    second: int
    third: int
    length: int = 0
    raw: bytes = b""


@dataclass
class Track:
    channel: int
    name: str
    length: int
    position: int
    loop: bool
    events: list[LogicEvent] = field(default_factory=list)
    instrument: int = 0

    @classmethod
    def parse(cls, data: bytes) -> "Track":
        header = int32(data, 0) & 0xFFFFFF
        if header not in TRACK_HEADERS:
            raise ValueError("Not a MicroLogic music track")
        name = data[0x0F : 0x2D].decode("ascii", errors="replace").strip("\0") + "\0"
        channel = int32(data, 0x7C) // 4 - 0xF
        midi_data = subpattern(data, header & 0xFF, *END_MARKERS)
        track = cls(
            channel=channel,
            name=name,
            length=int32(data, 0x33),
            position=uint24_signed(data, 0x8B),
            loop=data[0x43] != 0,
        )
        cursor = 0
        while cursor < len(midi_data):
            status = midi_data[cursor]
            size = 12 if status >> 4 == 9 else 6
            raw = midi_data[cursor : cursor + size]
            if len(raw) != size:
                raise ValueError("Truncated MIDI event in LSO track")
            position = int.from_bytes(raw[1:4] + b"\0", "little")
            if position & 0x800000:
                position -= 0x1000000
            if position < 0x9600:
                position = 0
            else:
                position -= 0x9600
            event_length = 0
            if size >= 12:
                event_length = 0x1000000 - (int.from_bytes(raw[7:10], "little"))
            track.events.append(
                LogicEvent(status, position, raw[5] & 0x7F, raw[4], event_length, raw)
            )
            cursor += size
        return track


@dataclass
class LSOFile:
    data: bytes
    version: int
    bpm: float
    instruments: dict[int, int]
    tracks: list[Track]
    tempos: list[tuple[int, float]]
    song_length: int
    pointer_byteorder: str

    @classmethod
    def parse(cls, data: bytes) -> "LSOFile":
        if len(data) < 0x11E:
            raise ValueError("LSO file is too small to contain its header")
        version = uint16(data, 4)
        bpm = _header_bpm(data)
        if bpm <= 0:
            raise ValueError(f"Invalid LSO tempo: {bpm}")
        pointer_byteorder = cls._detect_pointer_byteorder(data)
        parser = cls(data, version, bpm, {}, [], [], 0, pointer_byteorder)
        parser.instruments = parser._channel_instruments()
        offsets = parser._track_offsets()
        if pointer_byteorder == "big":
            parser.bpm = int.from_bytes(data[0x11A:0x11D], "little") / 100000
            if parser.bpm <= 0:
                raise ValueError(f"Invalid LSO tempo: {parser.bpm}")
            parser.tracks = [
                parser._parse_big_endian_track(offset) for offset in offsets
            ]
            parser.song_length = max(
                (
                    event.position + event.length
                    for track in parser.tracks
                    for event in track.events
                ),
                default=0,
            )
            if not parser.tracks:
                raise ValueError(
                    f"No supported music tracks found in LSO version 0x{version:04X}"
                )
            return parser

        for offset in offsets:
            if offset < 0 or offset + 4 > len(data):
                raise ValueError(f"Invalid LSO track offset: 0x{offset:X}")
            if int32(data, offset) & 0xFFFFFF not in TRACK_HEADERS:
                continue
            track = Track.parse(data[offset:])
            if version >= 0x400 and track.channel > 15:
                track.channel -= 15
            if 0 < track.channel <= 16:
                if track.channel not in parser.instruments:
                    raise ValueError(f"Missing instrument for LSO channel {track.channel}")
                track.instrument = parser.instruments[track.channel]
                parser.tracks.append(track)
        if not parser.tracks:
            raise ValueError(
                f"No supported music tracks found in LSO version 0x{version:04X}"
            )
        parser._normalize_track_positions()
        parser.tempos = parser._tempo_table()
        parser.song_length = parser._song_end_time()
        return parser

    def _parse_big_endian_track(self, offset: int) -> Track:
        if offset < 0 or offset + 0xE8 > len(self.data):
            raise ValueError(f"Invalid LSO track block at 0x{offset:X}")
        if self.data[offset + 1] != 0xE8:
            raise ValueError(f"Unsupported LSO track block at 0x{offset:X}")

        name = self.data[offset + 0x2C : offset + 0x80].split(b"\0", 1)[0]
        track_name = name.decode("ascii", errors="replace").strip()
        cursor = offset + 0xE8
        events = []
        channel = None
        previous_position = -1
        while cursor + 12 <= len(self.data):
            raw = self.data[cursor : cursor + 12]
            absolute_position = int.from_bytes(raw[:3], "big")
            status = raw[3]
            if absolute_position == 0x7FFFFF and status in (0xF1, 0xFF):
                break
            if status >> 4 != 0x9:
                raise ValueError(
                    f"Invalid note event in LSO track at offset 0x{cursor:X}"
                )
            position = absolute_position - 0x9600
            if position < 0 or position < previous_position:
                raise ValueError(
                    f"Invalid event timing in LSO track at offset 0x{cursor:X}"
                )
            event_channel = status & 0x0F
            if channel is not None and channel != event_channel:
                raise ValueError(f"Mixed MIDI channels in LSO track at 0x{offset:X}")
            channel = event_channel
            duration_value = int.from_bytes(raw[6:9], "big")
            duration = (0x1000000 - duration_value) & 0xFFFFFF
            if duration <= 0:
                raise ValueError(
                    f"Invalid note duration in LSO track at offset 0x{cursor:X}"
                )
            events.append(
                LogicEvent(status, position, raw[4], raw[5], duration, raw)
            )
            previous_position = position
            cursor += 12
        else:
            raise ValueError(f"Unterminated LSO track at offset 0x{offset:X}")

        if not events or channel is None:
            raise ValueError(f"Empty LSO track at offset 0x{offset:X}")
        return Track(
            channel=channel + 1,
            name=track_name,
            length=max(event.position + event.length for event in events),
            position=0,
            loop=False,
            events=events,
            instrument=0,
        )

    @staticmethod
    def _detect_pointer_byteorder(data: bytes) -> str:
        candidates = []
        for byteorder in ("little", "big"):
            try:
                target = real_offset(data, 0x1A, byteorder)
            except ValueError:
                continue
            if 0 <= target <= len(data) - 4:
                candidates.append(byteorder)
        if len(candidates) == 1:
            return candidates[0]
        return "little"

    def _real_offset(self, offset: int) -> int:
        return real_offset(self.data, offset, self.pointer_byteorder)

    def _channel_instruments(self) -> dict[int, int]:
        if self.version >= 0x400:
            instruments: dict[int, int] = {}
            offset = find_pattern(self.data, 0x760, 0x000A0007)
            while offset >= 0:
                if offset + 0x49 <= len(self.data) and self.data[offset + 4] == 0x20:
                    instruments[len(instruments) + 1] = self.data[offset + 0x48]
                offset = find_pattern(self.data, offset + 4, 0x000A0007)
            return instruments

        offset = find_pattern(self.data, 0x760, 0x00000052, 0x00010052, 0x00000084)
        if offset < 0:
            raise ValueError("Could not locate the LSO channel instrument table")
        instruments = {}
        for channel in range(1, 17):
            if offset + 0x4C >= len(self.data):
                raise ValueError("Truncated LSO channel instrument table")
            instruments[channel] = self.data[offset + 0x4C]
            offset = find_pattern(
                self.data, offset + 0x4C, 0x00000052, 0x00010052, 0x00000084
            )
            if channel < 16 and offset < 0:
                raise ValueError("Incomplete LSO channel instrument table")
        return instruments

    def _track_offsets(self) -> list[int]:
        first = self._real_offset(0x1A)
        offsets: list[int] = []
        cursor = first
        if self.version >= 0x400:
            while cursor + 4 <= len(self.data):
                marker = int.from_bytes(
                    self.data[cursor : cursor + 2], self.pointer_byteorder
                )
                if marker in (0xB2, 0x94):
                    break
                offset = self._real_offset(cursor)
                if offset < 0 or offset >= len(self.data):
                    raise ValueError(f"Invalid LSO track table entry at 0x{cursor:X}")
                block_size = (
                    self.data[offset + 1]
                    if self.pointer_byteorder == "big"
                    else self.data[offset]
                )
                if block_size in (0xE8, 0xCA):
                    offsets.append(offset)
                cursor += 4
            else:
                raise ValueError("LSO track table has no end marker")
        else:
            while cursor + 4 <= len(self.data):
                marker = int.from_bytes(
                    self.data[cursor : cursor + 2], self.pointer_byteorder
                )
                if marker == 0x94:
                    break
                offset = self._real_offset(cursor)
                if offset < 0 or offset >= len(self.data):
                    raise ValueError(f"Invalid LSO track table entry at 0x{cursor:X}")
                offsets.append(offset)
                cursor += 4
            else:
                raise ValueError("LSO track table has no end marker")
        return offsets

    def _normalize_track_positions(self) -> None:
        if self.tracks and min(track.position for track in self.tracks) < 0:
            shift = -min(track.position for track in self.tracks)
            for track in self.tracks:
                track.position += shift

    def _tempo_table(self) -> list[tuple[int, float]]:
        tempo_offset = self._real_offset(0x800)
        tempo_start = tempo_offset + 0x94
        if int32(self.data, tempo_start) != 0x00960060:
            tempo_offset = self._real_offset(0x7FC)
            tempo_start = tempo_offset + 0x94
            if int32(self.data, tempo_start) != 0x00960060:
                return []
        tempos = []
        for offset in range(tempo_start, len(self.data) - 17, 18):
            if (
                self.data[offset] == 0xF1
                and self.data[offset + 1] == 0xFF
                and self.data[offset + 2] == 0xFF
                and self.data[offset + 3] == 0x7F
            ):
                break
            timing = int32(self.data, offset + 1) - 0x9600
            raw_tempo = bytearray(self.data[offset + 12 : offset + 16])
            raw_tempo[3] = 0
            tempo = int.from_bytes(raw_tempo, "little", signed=True) / 10000
            if tempo > 0:
                tempos.append((timing, tempo))
        return tempos

    def _song_end_time(self) -> int:
        offset = self._real_offset(self._real_offset(0x7BC))
        if offset < 0 or offset >= len(self.data):
            raise ValueError("Invalid LSO song structure offset")
        song_offset = offset + self.data[offset] + 4 + 0x33
        raw = self.data[song_offset : song_offset + 4]
        if len(raw) != 4:
            raise ValueError("Truncated LSO song length")
        return int.from_bytes(raw[:3] + b"\0", "little", signed=True)
