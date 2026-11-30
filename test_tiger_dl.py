import struct
import unittest
import tiger_dl as t

LOG = """Session,4,3,001,2026/01/02 10:00:00,10,89,ppb,0,0,3\r
Mode,Single\r
Columns,Isobutylene\r
Units,ppb\r
    0,  5,ADC=100,UV=200\r
Session,4,3,001,2026/01/02 10:00:00,10,89,ppb,0,0,3\r
Columns,Isobutylene\r
Units,ppb\r
   10,  6,ADC=101,UV=201\r
Mystery,1\r
"""


class Fake:
    def __init__(self, payload, status=3, corrupt=False):
        inner = struct.pack("<I", len(payload))
        h = struct.pack("<BIBh", 0x18, len(payload), 0, status)
        self.sent, dig = b"", t.device_digest(inner + payload)
        if corrupt:
            payload = b"X" + payload[1:]
        self.buf = h + bytes([sum(h) & 255]) + inner + payload + b"\x14" + dig

    def reset_input_buffer(self): pass
    def flush(self): pass
    def write(self, b): self.sent += b

    def read(self, n):
        n = min(n, 7)  # force short reads
        r, self.buf = self.buf[:n], self.buf[n:]
        return r


class Tests(unittest.TestCase):
    def test_header_matches_capture(self):
        self.assertEqual(t.build_header(3, 0).hex(), "18000000000003001b")
        self.assertEqual(t.build_header(6, 1).hex(), "18000000000106001f")

    def test_digest_word_swap(self):
        # SHA-1("abc") = a9993e36 4706816a ba3e2571 7850c26c 9cd0d89d
        self.assertEqual(t.device_digest(b"abc").hex(), "363e99a96a81064771253eba6cc250789dd8d09c")

    def test_transfer(self):
        self.assertEqual(t.Tiger(Fake(b"A=1\r\nB=2\r\n")).status(), {"A": "1", "B": "2"})

    def test_errors(self):
        for f in (Fake(b"hello", corrupt=True), Fake(b"", status=-5)):
            with self.assertRaises(t.TigerError):
                t.Tiger(f).datalog()

    def test_refuses_other_commands(self):
        f = Fake(b"")
        for c in (0, 1, 2, 4, 5, 7, 0x16, 0x20):
            with self.assertRaises(ValueError):
                t.Tiger(f).command(c, 1)
        self.assertEqual(f.sent, b"")

    def test_parse(self):
        rows, warn = t.parse(LOG)
        self.assertEqual([r[3] for r in rows], ["2026-01-02 10:00:00", "2026-01-02 10:00:10"])
        self.assertEqual([r[6] for r in rows], ["5", "6"])
        self.assertEqual(len(warn), 1)

    def test_impossible_clock_keeps_reading(self):
        rows, warn = t.parse(LOG.replace("2026/01/02", "0000/00/00"))
        self.assertEqual((len(rows), rows[0][3], len(warn)), (2, "", 1))


if __name__ == "__main__":
    unittest.main()
