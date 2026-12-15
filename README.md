# LSO2MIDI

Cross-platform Python tools for converting Cubase, MicroLogic, and Logic song files to Standard MIDI (`.mid`). The input format is detected from the file header, so the file extension is not required.

Supported formats include Cubase 3, MicroLogic 2.0.7, Logic 4/5, and the legacy big-endian LSO layout with monophonic note tracks.

> This project was previously forked from <https://github.com/omeriko9/LSO2MIDI>. Vibe Coding using GitHub CoPilot AI Coding was used to first translate it to python.
> Then support for Cubase files was added.

## Requirements

- Python 3.14 or later
- No third-party runtime dependencies

## Run from the repository

```sh
python -m lso2midi input.lso output.mid
python -m lso2midi input.all output.mid
python -m lso2midi.inspect_cli output.mid
```

Or install the project in an environment:

```sh
python -m pip install .
lso2midi input.lso output.mid
midi-inspect output.mid
```

The converter reports invalid or unsupported input on standard error and exits with a non-zero status.

## Development

Run the test suite with:

```sh
python -m unittest discover -s tests
```

The original C# solution was removed but can be inspected at <https://github.com/omeriko9/LSO2MIDI>; the Python package is the portable, dependency-free implementation.
