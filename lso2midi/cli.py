from __future__ import annotations

import sys
from pathlib import Path
from typing import Annotated

from typer import Argument, Exit, Option, Typer

from .converter import convert_file

lso2midi_app = Typer(name="lso2midi", help="Convert Cubase, MicroLogic, and Logic song files to Standard MIDI.")

@lso2midi_app.command()
def _(
    input_file: Annotated[Path, Argument(..., help="source song file (format detected automatically)", exists=True, readable=True)],
    output_file: Annotated[Path | None, Argument(help="destination .mid file")] = None,
    yes: Annotated[bool, Option("-y", "--yes", help="answer 'yes' to all prompts")] = False
):
    try:
        if output_file is None:
            input_file = Path(input_file).resolve()
            output_file = input_file.with_suffix(".mid")
            if output_file.exists() and not yes:
                override: str = input(f'Output file "{output_file.relative_to(Path.cwd())}" already exists. Override? (y/n): ').strip().lower()
                if override != "y":
                    print("Aborted.")
                    return 1
        convert_file(input_file, output_file)
    except (OSError, ValueError, ZeroDivisionError) as error:
        print(f"lso2midi: {error}", file=sys.stderr)
        return 1
    print("Done.")
    raise Exit(0)


def main() -> int:
    try:
        lso2midi_app()
    except Exit as exit:
        return exit.code
    return 0
