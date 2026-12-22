"""Test offline del modulo protocol con pacchetti SINTETICI (nessun dato reale).  python3 -m unittest"""
import datetime as dt
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bionny import protocol as P  # noqa: E402


def pk(cmd, *d):
    return P.pkt(cmd, *d)


class TestBase(unittest.TestCase):
    def test_checksum(self):
        p = P.pkt(0x03)
        self.assertEqual(len(p), 16)
        self.assertTrue(P.checksum_ok(p))
        self.assertEqual(p[15], 0x03)

    def test_bcd(self):
        self.assertEqual(P.bcd(26), 0x26)
        self.assertEqual(P.unbcd(0x12), 12)

    def test_set_time(self):
        p = P.set_time(dt.datetime(2026, 12, 3, 13, 5, 9))
        self.assertEqual(list(p[:8]), [0x01, 0x26, 0x12, 0x03, 0x13, 0x05, 0x09, 0x01])
        self.assertTrue(P.checksum_ok(p))

    def test_error_packet(self):
        self.assertTrue(P.is_error(pk(0xF4, 0xEE)))
        self.assertFalse(P.is_error(pk(0x03, 0x62)))

    def test_utc_midnight(self):
        self.assertEqual(P.utc_midnight(dt.date(1970, 1, 2)), 86400)

    def test_battery(self):
        self.assertEqual(P.decode_battery(pk(0x03, 98, 0)), (98, False))


class TestSerie(unittest.TestCase):
    def test_hr_log(self):
        g = dt.date(2026, 12, 3)
        ts = struct.pack("<I", P.utc_midnight(g))
        hdr = pk(0x15, 0, 24, 5)
        p1 = pk(0x15, 1, *ts, *([0] * 9))
        v = [0] * 13
        v[0], v[1] = 61, 64
        p2 = pk(0x15, 2, *v)
        r = P.decode_hr_log([hdr, p1, p2], g)
        # il pacchetto 2 inizia allo slot 9 (dopo i 9 del pacchetto 1): 9*5 = 45 minuti
        self.assertEqual(r[0], (dt.datetime(2026, 12, 3, 0, 45), 61))
        self.assertEqual(r[1], (dt.datetime(2026, 12, 3, 0, 50), 64))

    def test_no_data(self):
        self.assertEqual(P.decode_hr_log([pk(0x15, 0xFF)], dt.date(2026, 12, 3)), [])

    def test_series_first_packet_has_12_values(self):
        g = dt.date(2026, 12, 3)
        hdr = pk(0x37, 0, 5, 30)
        p1 = pk(0x37, 1, 0, 10, *([0] * 11))          # byte 2 non e' un valore: il primo valore e' a byte 3
        p2 = pk(0x37, 2, 20, *([0] * 12))
        r = P.decode_series([hdr, p1, p2], g)
        self.assertEqual(r[0], (dt.datetime(2026, 12, 3, 0, 0), 10))
        self.assertEqual(r[1], (dt.datetime(2026, 12, 3, 6, 0), 20))   # slot 12 * 30 min

    def test_steps(self):
        data = pk(0x43, P.bcd(26), P.bcd(12), P.bcd(3), 48, 0, 1, *struct.pack("<HHH", 157, 42, 27))
        r = P.decode_steps([pk(0x43, 0xF0, 1, 1), data, pk(0x43, 0xFF)])
        self.assertEqual(len(r), 1)
        self.assertEqual((r[0]["passi"], r[0]["distanza_m"], r[0]["slot"]), (42, 27, 48))
        self.assertEqual(r[0]["ora"], dt.datetime(2026, 12, 3, 12, 0))


class TestCompleta(unittest.TestCase):
    def test_serie(self):
        pp = [pk(0x37, 0, 5, 30)] + [pk(0x37, i) for i in range(1, 5)]   # 5 = header compreso
        self.assertTrue(P.response_complete(pp))
        self.assertFalse(P.response_complete(pp[:-1]))
        self.assertFalse(P.response_complete(pp[:-1] + [pp[-2]]))        # un duplicato non conta

    def test_passi(self):
        pp = [pk(0x43, 0xF0, 2, 1)] + [pk(0x43, 0x26, 0x12, 0x03, 48, i, 2) for i in range(2)]   # 2 = soli dati
        self.assertTrue(P.response_complete(pp))
        self.assertFalse(P.response_complete(pp[:-1]))

    def test_vuote(self):
        self.assertFalse(P.response_complete([]))
        self.assertTrue(P.response_complete([pk(0x15, 0xFF)]))
        self.assertFalse(P.response_complete([pk(0x37, 1)]))             # header perso
        self.assertTrue(P.response_complete([pk(0x03, 98, 0)]))

    def test_big(self):
        raw = bytes.fromhex("bc270100bf4000")
        self.assertTrue(P.big_complete(raw))
        self.assertFalse(P.big_complete(raw[:-1]))
        self.assertFalse(P.big_complete(b""))


class TestPersi(unittest.TestCase):
    G = dt.date(2026, 12, 3)

    def test_missing(self):
        pp = [pk(0x37, 0, 5, 30)] + [pk(0x37, i) for i in range(1, 5)]
        self.assertIsNone(P.missing(pp))
        self.assertEqual(P.missing(pp[:-1]), "4 pacchetti su 5")
        self.assertEqual(P.missing(pp[1:]), "header mancante")
        self.assertEqual(P.missing([]), "nessuna risposta")
        self.assertIsNone(P.missing([pk(0x37, 0xFF)]))
        self.assertEqual(P.missing([pk(0x43, 0xF0, 2, 1), pk(0x43, 0x26, 0x12, 0x03, 48, 0, 2)]), "1 pacchetti su 2")

    def test_big_missing(self):
        self.assertIsNone(P.big_missing(bytes.fromhex("bc270100bf4000")))
        self.assertEqual(P.big_missing(bytes.fromhex("bc270100bf40")), "6 byte su 7")
        self.assertEqual(P.big_missing(b""), "nessuna risposta")

    def test_orari_con_pacchetto_perso(self):
        for cmd, passo, dec in ((0x15, 5, P.decode_hr_log), (0x37, 30, P.decode_series)):
            pp = [pk(cmd, 0, 5, passo)] + [pk(cmd, i, *([10 * i] * 13)) for i in range(1, 4)]
            tutti = dict(dec(pp, self.G))
            for perso in (1, 2):
                parziali = dict(dec([p for p in pp if p[1] != perso], self.G))
                self.assertEqual(parziali, {t: v for t, v in tutti.items() if v != 10 * perso})
            self.assertEqual(dict(dec(pp + [pp[1]], self.G)), tutti)   # un duplicato non sposta gli orari

    def test_big_troncati_scartati(self):
        spo2 = bytes([0xBC, 0x2A]) + (98).to_bytes(2, "little") + bytes(2) + bytes([0] + [97] * 48)
        self.assertEqual(P.decode_spo2(spo2, self.G), [])
        sonno = bytes([0xBC, 0x27, 13, 0, 0, 0, 1, 0, 8, 100, 5, 134, 1, 2, 60])
        self.assertEqual(P.decode_sleep(sonno, self.G), [])


class TestBig(unittest.TestCase):
    def test_spo2(self):
        blocco = bytearray(49)
        blocco[0] = 0                     # oggi
        blocco[1 + 2 * 12] = 96           # ora 12 min
        blocco[2 + 2 * 12] = 98           # ora 12 max
        raw = bytes([0xBC, 0x2A]) + (49).to_bytes(2, "little") + b"\x00\x00" + bytes(blocco)
        r = P.decode_spo2(raw, dt.date(2026, 12, 3))
        self.assertEqual(r, [(dt.date(2026, 12, 3), 12, 96, 98)])


class TestSleep(unittest.TestCase):
    def test_sleep(self):
        # notte sintetica 23:00 -> 06:30: leggero 60, profondo 90, REM 30, sveglio 10, leggero 200 + 60
        fasi = bytes([2, 60, 3, 90, 4, 30, 5, 10, 2, 200, 2, 60])
        blocco = (23 * 60).to_bytes(2, "little") + (6 * 60 + 30).to_bytes(2, "little") + fasi
        corpo = bytes([1, 0, len(blocco)]) + blocco
        raw = bytes([0xBC, 0x27]) + len(corpo).to_bytes(2, "little") + b"\x00\x00" + corpo
        (n,) = P.decode_sleep(raw, dt.date(2026, 1, 2))
        self.assertEqual(n["inizio"], dt.datetime(2026, 1, 1, 23, 0))
        self.assertEqual(n["fine"], dt.datetime(2026, 1, 2, 6, 30))
        self.assertEqual(n["minuti"], 450)
        self.assertEqual((n["leggero"], n["profondo"], n["rem"], n["sveglio"]), (320, 90, 30, 10))
        self.assertEqual(n["fasi"][1]["inizio"], dt.datetime(2026, 1, 2, 0, 0))

    def test_sleep_vuoto(self):
        self.assertEqual(P.decode_sleep(bytes.fromhex("bc270100bf4000"), dt.date(2026, 1, 2)), [])


class TestLive(unittest.TestCase):
    def test_live_bp(self):
        pp = [pk(0x69, 2, 0, 0, 0, 0, 0x7E, 3), pk(0x69, 2, 0, 61, 113, 75)]
        self.assertEqual(P.decode_live(pp, P.LIVE_BP), {"bpm": 61, "sistolica": 113, "diastolica": 75})

    def test_live_none(self):
        self.assertIsNone(P.decode_live([pk(0x69, 1, 0, 0)], P.LIVE_HR))


if __name__ == "__main__":
    unittest.main()
