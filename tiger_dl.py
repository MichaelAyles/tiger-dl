#!/usr/bin/env python3
"""Download the datalog from an Ion Science Tiger (USB 2178:1003) without TigerPC.

Read-only: the only commands this can send are StatusRead and DatalogRead.
Needs Python 3.8+ and pyserial. See README.md.
"""
import argparse
import csv
import hashlib
import struct
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

VID, PID = 0x2178, 0x1003
START = 0x18
STATUS_READ, DATALOG_READ = 3, 6  # do not add others casually: nearby IDs write/erase/format
MAX_PAYLOAD = 64 * 1024 * 1024


class TigerError(Exception):
    pass


def build_header(cmd, seq):
    h = struct.pack("<BIBH", START, 0, seq & 0xFF, cmd)
    return h + bytes([sum(h) & 0xFF])


def device_digest(data):
    """SHA-1 as the Tiger sends it: each 32-bit word byte-swapped."""
    d = hashlib.sha1(data).digest()
    return b"".join(d[i:i + 4][::-1] for i in range(0, 20, 4))


class Tiger:
    def __init__(self, port):
        self.port = port
        self.seq = 0

    def _read(self, n, idle):
        buf = bytearray()
        last = time.monotonic()
        while len(buf) < n:
            chunk = self.port.read(min(4096, n - len(buf)))
            if chunk:
                buf += chunk
                last = time.monotonic()
            elif time.monotonic() - last > idle:
                raise TigerError("timed out: got %d of %d bytes" % (len(buf), n))
        return bytes(buf)

    def command(self, cmd, idle):
        if cmd not in (STATUS_READ, DATALOG_READ):
            raise ValueError("refusing to send command %r" % cmd)
        self.port.reset_input_buffer()
        self.port.write(build_header(cmd, self.seq))
        self.port.flush()
        self.seq += 1

        hdr = self._read(9, idle)
        if hdr[0] != START or sum(hdr[:8]) & 0xFF != hdr[8]:
            raise TigerError("bad reply header: " + hdr.hex())
        length, _seq, status = struct.unpack_from("<IBh", hdr, 1)
        if status < 0:
            raise TigerError("instrument returned error %d" % status)
        if length > MAX_PAYLOAD:
            raise TigerError("implausible reply length %d" % length)
        inner = self._read(4, idle)
        if struct.unpack("<I", inner)[0] != length:
            raise TigerError("reply lengths disagree")
        payload = self._read(length, idle)
        digest = self._read(self._read(1, idle)[0], idle)
        if digest != device_digest(inner + payload):
            raise TigerError("SHA-1 mismatch, download is corrupt; try again")
        return payload

    def status(self):
        text = self.command(STATUS_READ, 5).decode("latin-1").replace("\0", "")
        return dict(l.split("=", 1) for l in text.splitlines() if "=" in l)

    def datalog(self):
        return self.command(DATALOG_READ, 60)


FIELDS = ["session", "zone", "session_start", "time", "elapsed_s",
          "gas", "reading", "unit", "adc", "uv"]


def parse(text):
    """Return (rows, warnings). Long sessions span several blocks; elapsed_s continues."""
    rows, warnings, s = [], [], None
    for n, line in enumerate(text.replace("\0", "").splitlines(), 1):
        f = [x.strip() for x in line.split(",")]
        if not line.strip():
            continue
        try:
            if f[0] == "Session":
                s = {"no": f[2], "zone": f[3], "start": f[4], "cols": [], "unit": ""}
                try:
                    s["t0"] = datetime.strptime(f[4], "%Y/%m/%d %H:%M:%S")
                except ValueError:
                    s["t0"] = None
            elif f[0] == "Columns":
                s["cols"] = f[1:]
            elif f[0] == "Units":
                s["unit"] = f[1]
            elif f[0] in ("SingleShot", "Mode", "CalibrationDates", "Calibration"):
                pass
            else:
                el = int(f[0])
                extra = dict(x.split("=", 1) for x in f[1:] if "=" in x)
                vals = [x for x in f[1:] if "=" not in x]
                if not vals or len(vals) != len(s["cols"]):
                    raise ValueError("column count")
                t = (s["t0"] + timedelta(seconds=el)).isoformat(" ") if s["t0"] else ""
                for gas, val in zip(s["cols"], vals):
                    rows.append([s["no"], s["zone"], s["start"], t, el, gas, val,
                                 s["unit"], extra.get("ADC", ""), extra.get("UV", "")])
        except (ValueError, IndexError, TypeError, KeyError, OverflowError):
            warnings.append("line %d not understood, left out of CSV: %s" % (n, line.strip()))
    return rows, warnings


def write_csv(text, path):
    rows, warnings = parse(text)
    with open(path, "x", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(FIELDS)
        w.writerows(rows)
    for m in warnings:
        print("warning: " + m, file=sys.stderr)
    print("%d readings -> %s" % (len(rows), path))


def find_port():
    from serial.tools import list_ports
    ports = [p.device for p in list_ports.comports() if (p.vid, p.pid) == (VID, PID)]
    if not ports:
        raise TigerError("no Tiger (USB %04x:%04x) found; plug it in and switch it on, "
                         "or use --port" % (VID, PID))
    if len(ports) > 1:
        raise TigerError("several found, pick one with --port: " + ", ".join(ports))
    return ports[0]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Download the datalog from an Ion Science Tiger (read-only).")
    ap.add_argument("--port", help="serial port (COM5, /dev/ttyACM0, /dev/cu.usbmodem...); default: autodetect")
    ap.add_argument("-o", "--out", type=Path, default=Path("."), help="output folder (default: current)")
    ap.add_argument("--status", action="store_true", help="print instrument status and exit")
    ap.add_argument("--parse", type=Path, metavar="FILE", help="convert a saved raw log; no instrument needed")
    a = ap.parse_args(argv)
    try:
        if a.parse:
            a.out.mkdir(parents=True, exist_ok=True)
            write_csv(a.parse.read_bytes().decode("latin-1"), a.out / (a.parse.stem + "-readings.csv"))
            return 0
        try:
            import serial
        except ImportError:
            raise TigerError("pyserial is missing: python -m pip install pyserial")
        name = a.port or find_port()
        try:
            with serial.Serial(name, 115200, timeout=0.2, write_timeout=5) as port:
                time.sleep(0.3)
                tiger = Tiger(port)
                st = tiger.status()
                if a.status:
                    for k, v in st.items():
                        print("%s=%s" % (k, v))
                    return 0
                print("%s: serial %s, firmware %s, log %s bytes" % (
                    name, st.get("SerialNo"), st.get("FirmwareVersion"), st.get("DatalogSize")))
                data = tiger.datalog()
        except serial.SerialException as e:
            raise TigerError("%s (is TigerPC or another program using it? on Linux, "
                             "are you in the dialout/uucp group?)" % e)
        a.out.mkdir(parents=True, exist_ok=True)
        raw = a.out / ("tiger-%s.txt" % datetime.now().strftime("%Y%m%d-%H%M%S"))
        with open(raw, "xb") as fh:
            fh.write(data)
        print("%d bytes, SHA-1 verified -> %s" % (len(data), raw))
        write_csv(data.decode("latin-1"), raw.with_name(raw.stem + "-readings.csv"))
        return 0
    except (TigerError, OSError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
