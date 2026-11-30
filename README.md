# tiger-dl

Download the datalog from an Ion Science Tiger handheld VOC detector without the Windows-only TigerPC software.

This is a basic tool for getting your data off the instrument, nothing more. **Use it at your own risk**: there is
no warranty, and you should check the data before relying on it, especially for anything safety-related.

Unofficial; not affiliated with or endorsed by Ion Science. Product names belong to their owners, and no Ion
Science files are included here.

## Use

Needs Python 3.8 or newer. Plug the instrument in over USB and switch it on.

    python -m pip install -r requirements.txt
    python tiger_dl.py

Use `python3` on macOS and most Linux systems, or `py` on Windows. If Linux says the environment is externally
managed, create a venv first (`python3 -m venv .venv && . .venv/bin/activate`).

You get two files: `tiger-<timestamp>.txt` (the log exactly as sent) and `tiger-<timestamp>-readings.csv`
(one row per reading, with timestamps). Existing files are never overwritten.

    python tiger_dl.py -o logs                 # choose the output folder
    python tiger_dl.py --status                # serial, firmware, battery, calibration
    python tiger_dl.py --port COM5             # skip autodetection
    python tiger_dl.py --parse tiger-x.txt     # rebuild the CSV, no instrument needed

On Linux you may need to be in the `dialout` group (`uucp` on Arch): `sudo usermod -aG dialout $USER`, then log
in again.

## What has been tested

| | |
|---|---|
| Linux (Fedora 44), USB `2178:1003`, firmware V1.0.07 | works |
| Windows, macOS | untested; should appear as an ordinary serial port |
| Other firmware, Tiger LT / XT / Select | untested |
| USB `2178:1000` (uses a SEGGER bulk driver on Windows) | not supported |
| Health & Safety log | not supported |

Reports welcome. Before posting a log, remember it contains your readings, and `--status` includes your serial
number.

## Safety

The script can send two commands, StatusRead and DatalogRead, and refuses anything else. **Do not guess at other
command IDs**: the same protocol has commands for firmware, formatting and erasing. There is no delete feature.

## About the data

- Timestamps come from the instrument's clock. If it was wrong, so are they.
- Units can differ between sessions (ppb or ppm); check the `unit` column.
- Long sessions are split into several blocks in the raw log. `elapsed_s` carries on across them.
- Lines the parser doesn't recognise are reported and left out of the CSV. They stay in the raw file.

## Protocol

Worked out for interoperability by examining TigerPC's `T1IF.dll`, then checked against an instrument. It is a
USB CDC-ACM serial port; the DLL sets no baud rate that I found, and 115200 works. Integers are little-endian.

Request and reply header (9 bytes):

| Offset | Size | Meaning |
|---|---|---|
| 0 | 1 | `0x18` |
| 1 | 4 | payload length (0 in these requests) |
| 5 | 1 | sequence number |
| 6 | 2 | command; in replies, a signed status (negative = error) |
| 8 | 1 | sum of bytes 0-7, mod 256 |

A successful reply is the header, the payload length again (4 bytes), the payload, a digest length (1 byte, 20),
then SHA-1 of the repeated length plus payload with each 32-bit word byte-swapped.

| Command | ID | Payload |
|---|---|---|
| StatusRead | 3 | `key=value` lines |
| DatalogRead | 6 | CSV-like text |

Example: StatusRead with sequence 0 is `18 00 00 00 00 00 03 00 1b`.

## Tests

    python -m unittest

## Licence

MIT, see `LICENSE`.
