from __future__ import annotations

from dataclasses import dataclass


def variable_length(value: int) -> bytes:
    if value < 0 or value > 0x0FFFFFFF:
        raise ValueError(f"MIDI delta time out of range: {value}")
    encoded = [value & 0x7F]
    value >>= 7
    while value:
        encoded.append((value & 0x7F) | 0x80)
        value >>= 7
    return bytes(reversed(encoded))


def _meta(kind: int, payload: bytes) -> bytes:
    return b"\xFF" + bytes((kind,)) + variable_length(len(payload)) + payload


def _tempo_payload(bpm: float) -> bytes:
    microseconds_per_quarter = int(60_000_000 / bpm) & 0xFFFFFF
    return microseconds_per_quarter.to_bytes(3, "big")


def _event_data(event: tuple) -> bytes:
    kind = event[0]
    if kind == "note":
        _, channel, note, velocity = event
        return bytes((0x90 | channel, note, velocity))
    if kind == "note_off":
        _, channel, note, velocity = event
        return bytes((0x80 | channel, note, velocity))
    if kind == "program":
        _, channel, instrument = event
        return bytes((0xC0 | channel, instrument))
    if kind == "controller":
        _, channel, controller, value = event
        return bytes((0xB0 | channel, controller, value))
    if kind == "poly_pressure":
        _, channel, note, pressure = event
        return bytes((0xA0 | channel, note, pressure))
    if kind == "channel_pressure":
        _, channel, pressure = event
        return bytes((0xD0 | channel, pressure))
    if kind == "pitch":
        _, channel, low, high = event
        return bytes((0xE0 | channel, low, high))
    if kind == "meta":
        _, meta_type, payload = event
        return _meta(meta_type, payload)
    raise ValueError(f"Unsupported MIDI event: {kind}")


@dataclass
class MIDITrack:
    channel: int
    name: str
    events: list[tuple]

    def to_bytes(self) -> bytes:
        body = bytearray()
        if self.name:
            body.extend(variable_length(0))
            body.extend(_meta(0x20, bytes((self.channel,))))
            body.extend(variable_length(0))
            body.extend(_meta(0x03, self.name.encode("ascii", errors="replace")))
        for delta, event in self.events:
            body.extend(variable_length(delta))
            body.extend(_event_data(event))
        body.extend(b"\x00\xFF\x2F\x00")
        return b"MTrk" + len(body).to_bytes(4, "big") + body


def make_midi_file(
    bpm: float,
    tracks: list[MIDITrack],
    tempos: list[tuple[int, float]],
    time_signatures: list[tuple[int, int, int]] | None = None,
) -> bytes:
    conductor = MIDITrack(
        0,
        "",
        [
            (0, ("meta", 0x58, bytes((4, 2, 24, 8)))),
            (0, ("meta", 0x59, bytes((0, 0)))),
            (0, ("meta", 0x54, bytes((0x20, 0, 0, 0, 0)))),
            (0, ("meta", 0x51, _tempo_payload(bpm))),
        ],
    )
    for timing, tempo in tempos:
        conductor.events.append((timing, ("meta", 0x51, _tempo_payload(tempo))))
    previous_timing = 0
    for timing, numerator, denominator in time_signatures or []:
        if timing < previous_timing:
            raise ValueError("MIDI time-signature events are not in chronological order")
        if timing == 0 and (numerator, denominator) == (4, 2):
            continue
        conductor.events.append(
            (
                timing - previous_timing,
                ("meta", 0x58, bytes((numerator, denominator, 24, 8))),
            )
        )
        previous_timing = timing

    all_tracks = [conductor, *tracks]
    chunks = [track.to_bytes() for track in all_tracks]
    header = b"MThd" + (6).to_bytes(4, "big")
    header += (1).to_bytes(2, "big") + len(chunks).to_bytes(2, "big")
    header += (480).to_bytes(2, "big")
    return header + b"".join(chunks)


def inspect_midi(data: bytes) -> list[dict]:
    if len(data) < 14 or data[:4] != b"MThd":
        raise ValueError("Not a valid MIDI file (missing MThd header)")
    header_size = int.from_bytes(data[4:8], "big")
    if header_size != 6:
        raise ValueError(f"Unsupported MIDI header size: {header_size}")
    format_type = int.from_bytes(data[8:10], "big")
    track_count = int.from_bytes(data[10:12], "big")
    division = int.from_bytes(data[12:14], "big")
    result = [{"header": (format_type, track_count, division)}]
    offset = 14
    for _ in range(track_count):
        if offset + 8 > len(data) or data[offset : offset + 4] != b"MTrk":
            raise ValueError(f"Invalid or truncated MIDI track at offset 0x{offset:X}")
        size = int.from_bytes(data[offset + 4 : offset + 8], "big")
        end = offset + 8 + size
        if end > len(data):
            raise ValueError("MIDI track extends past end of file")
        cursor = offset + 8
        events = 0
        total_delta = 0
        channel = None
        name = ""
        while cursor < end:
            delta, cursor = _read_varlen(data, cursor, end)
            total_delta += delta
            if cursor >= end:
                raise ValueError("Truncated MIDI event")
            status = data[cursor]
            cursor += 1
            if status == 0xFF:
                if cursor >= end:
                    raise ValueError("Truncated MIDI meta event")
                meta_type = data[cursor]
                cursor += 1
                length, cursor = _read_varlen(data, cursor, end)
                payload = data[cursor : cursor + length]
                if len(payload) != length:
                    raise ValueError("Truncated MIDI meta-event payload")
                cursor += length
                if meta_type == 0x20 and payload:
                    channel = payload[0]
                elif meta_type == 0x03:
                    name = payload.decode("ascii", errors="replace")
            else:
                event_type = status >> 4
                channel = status & 0x0F if channel is None else channel
                data_bytes = 1 if event_type == 0xC or event_type == 0xD else 2
                cursor += data_bytes
                if cursor > end:
                    raise ValueError("Truncated MIDI channel event")
            events += 1
        result.append(
            {"name": name, "channel": channel, "size": size, "events": events, "delta": total_delta}
        )
        offset = end
    return result


def _read_varlen(data: bytes, offset: int, end: int) -> tuple[int, int]:
    value = 0
    for _ in range(4):
        if offset >= end:
            raise ValueError("Truncated MIDI variable-length quantity")
        byte = data[offset]
        offset += 1
        value = (value << 7) | (byte & 0x7F)
        if not byte & 0x80:
            return value, offset
    raise ValueError("Invalid MIDI variable-length quantity")
