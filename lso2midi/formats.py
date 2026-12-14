from __future__ import annotations

from enum import Enum


MAGIC = b"\xAB\xC0\x47\x13"


class FileFormat(Enum):
    CUBASE_3 = "Cubase 3"
    MICROLOGIC_207 = "MicroLogic 2.0.7"
    LOGIC = "Logic"
    LEGACY_LSO = "legacy LSO"


def detect_format(data: bytes) -> FileFormat:
    if len(data) < 6:
        raise ValueError("File is too small to contain a supported song header")
    if data[:4] != MAGIC:
        raise ValueError("Unrecognized song file signature")

    version_little = int.from_bytes(data[4:6], "little")
    version_big = int.from_bytes(data[4:6], "big")
    if version_big == 0x03E9:
        return FileFormat.CUBASE_3
    if version_little == 0x0207:
        return FileFormat.MICROLOGIC_207
    if len(data) >= 0x1E:
        root_little = int.from_bytes(data[0x0C:0x10], "little")
        root_big = int.from_bytes(data[0x0C:0x10], "big")
        pointer_little = int.from_bytes(data[0x1A:0x1E], "little")
        pointer_big = int.from_bytes(data[0x1A:0x1E], "big")
        target_little = pointer_little - root_little
        target_big = pointer_big - root_big
        little_valid = 0 <= target_little <= len(data) - 4
        big_valid = 0 <= target_big <= len(data) - 4
        if big_valid and not little_valid:
            return FileFormat.LEGACY_LSO
    if version_little >= 0x0400:
        return FileFormat.LOGIC
    return FileFormat.LEGACY_LSO
