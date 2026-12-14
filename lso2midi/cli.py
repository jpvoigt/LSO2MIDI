from __future__ import annotations

import argparse
import sys

from .converter import convert_file


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="lso2midi",
        description="Convert Cubase, MicroLogic, and Logic song files to Standard MIDI.",
    )
    parser.add_argument("input", help="source song file (format detected automatically)")
    parser.add_argument("output", help="destination .mid file")
    args = parser.parse_args(argv)
    try:
        convert_file(args.input, args.output)
    except (OSError, ValueError, ZeroDivisionError) as error:
        print(f"lso2midi: {error}", file=sys.stderr)
        return 1
    print("Done.")
    return 0
