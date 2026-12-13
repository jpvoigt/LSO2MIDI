# LSO2MIDI

Cross-platform Python tools for converting MicroLogic/Logic `.lso` files to Standard MIDI (`.mid`). The converter supports MicroLogic 2.0.7, the Logic 4/5 layouts handled by the original project, and the legacy big-endian layout with monophonic note tracks.

## Requirements

- Python 3.10 or later
- No third-party runtime dependencies

## Run from the repository

```sh
python -m lso2midi input.lso output.mid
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

The original C# solution remains in the repository as a reference; the Python package is the portable, dependency-free implementation.
