from __future__ import annotations

import struct


def int32(data: bytes, offset: int) -> int:
    if offset < 0 or offset + 4 > len(data):
        raise ValueError(f"Unexpected end of LSO data at offset 0x{offset:X}")
    return struct.unpack_from("<i", data, offset)[0]


def uint16(data: bytes, offset: int) -> int:
    if offset < 0 or offset + 2 > len(data):
        raise ValueError(f"Unexpected end of LSO data at offset 0x{offset:X}")
    return struct.unpack_from("<H", data, offset)[0]


def uint24_signed(data: bytes, offset: int) -> int:
    if offset < 0 or offset + 4 > len(data):
        raise ValueError(f"Unexpected end of LSO data at offset 0x{offset:X}")
    value = int32(data, offset)
    if value & 0x800000:
        value = (value & 0xFFFFFF) | 0xFF000000
        if value & 0x80000000:
            value -= 0x100000000
    return value


def real_offset(data: bytes, offset: int, byteorder: str = "little") -> int:
    if offset < 0 or offset + 4 > len(data):
        raise ValueError(f"Unexpected end of LSO data at offset 0x{offset:X}")
    if 0x0C + 4 > len(data):
        raise ValueError("LSO file is too small to contain its root pointer")
    pointer = int.from_bytes(data[offset : offset + 4], byteorder)
    root = int.from_bytes(data[0x0C : 0x10], byteorder)
    return pointer - root


def find_pattern(data: bytes, start: int, *patterns: int) -> int:
    patterns = {pattern & 0xFFFFFFFF for pattern in patterns}
    for offset in range(max(start, 0), len(data) - 3):
        if int32(data, offset) & 0xFFFFFFFF in patterns:
            return offset
    return -1


def subpattern(data: bytes, start: int, *patterns: int) -> bytes:
    end = find_pattern(data, start, *patterns)
    return data[start:end] if end >= start else b""
