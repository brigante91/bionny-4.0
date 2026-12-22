"""Protocollo BLE della fascia Bionny 4.0 (modello H59B): costruzione e decodifica dei pacchetti.

Modulo puro: nessuna dipendenza da Bluetooth, testabile offline.
Dettagli e stato di verifica di ogni comando: docs/PROTOCOL.md
"""
from __future__ import annotations

import datetime as dt
import struct

# ---------- UUID GATT ----------
CMD_WRITE = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"   # scrittura comandi (16 byte)
CMD_NOTIFY = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"  # risposte dei comandi
BIG_WRITE = "de5bf72a-d711-4e47-af26-65e3012a5dc7"   # canale "big data" (richieste)
BIG_NOTIFY = "de5bf729-d711-4e47-af26-65e3012a5dc7"  # canale "big data" (risposte)

# ---------- codici comando ----------
CMD_SET_TIME = 0x01
CMD_BATTERY = 0x03
CMD_BP_SETTINGS = 0x0C        # pressione automatica
CMD_HR_LOG = 0x15             # storico FC
CMD_HR_SETTINGS = 0x16        # log FC automatico
CMD_SPO2_SETTINGS = 0x2C
CMD_STRESS_SETTINGS = 0x36
CMD_STRESS_LOG = 0x37
CMD_HRV_SETTINGS = 0x38
CMD_HRV_LOG = 0x39
CMD_STEPS = 0x43              # passi per slot da 15 minuti
CMD_SUMMARY = 0x48            # riepilogo giornaliero
CMD_LIVE_START = 0x69
CMD_LIVE_STOP = 0x6A
BIG_MAGIC = 0xBC
BIG_SLEEP = 0x27
BIG_SPO2 = 0x2A

LIVE_HR = 1
LIVE_BP = 2


def checksum(b15: bytes) -> int:
    return sum(b15) & 0xFF


def pkt(cmd: int, *data: int) -> bytes:
    """Pacchetto da 16 byte: byte 0 = comando, byte 15 = somma dei primi 15 byte modulo 256."""
    if len(data) > 14:
        raise ValueError("massimo 14 byte di dati")
    b = bytearray(16)
    b[0] = cmd
    for i, x in enumerate(data):
        b[1 + i] = x
    b[15] = checksum(bytes(b[:15]))
    return bytes(b)


def checksum_ok(p: bytes) -> bool:
    return len(p) == 16 and p[15] == checksum(p[:15])


def bcd(n: int) -> int:
    return ((n // 10) << 4) | (n % 10)


def unbcd(b: int) -> int:
    return (b >> 4) * 10 + (b & 0x0F)


def is_error(p: bytes) -> bool:
    """Risposta di comando non supportato: codice col bit alto acceso e byte 1 = 0xEE (es. 0x74 -> F4 EE)."""
    return len(p) >= 2 and (p[0] & 0x80) != 0 and p[1] == 0xEE


# ---------- richieste ----------
def set_time(now: dt.datetime) -> bytes:
    return pkt(CMD_SET_TIME, bcd(now.year - 2000), bcd(now.month), bcd(now.day),
               bcd(now.hour), bcd(now.minute), bcd(now.second), 1)


def utc_midnight(giorno: dt.date) -> int:
    """Timestamp Unix della mezzanotte UTC del giorno. Il log FC vuole QUESTO, non la mezzanotte locale."""
    return int(dt.datetime(giorno.year, giorno.month, giorno.day, tzinfo=dt.timezone.utc).timestamp())


def req_hr_log(giorno: dt.date) -> bytes:
    return pkt(CMD_HR_LOG, *struct.pack("<I", utc_midnight(giorno)))


def req_steps(giorni_fa: int) -> bytes:
    return pkt(CMD_STEPS, giorni_fa, 0x0F, 0x00, 0x5F, 0x01)


def req_series(cmd: int, giorni_fa: int) -> bytes:
    """Stress (CMD_STRESS_LOG) o HRV (CMD_HRV_LOG)."""
    return pkt(cmd, giorni_fa)


def req_big(tipo: int) -> bytes:
    return bytes([BIG_MAGIC, tipo, 0x01, 0x00, 0xFF, 0x00, 0xFF])


def req_live_start(kind: int) -> bytes:
    return pkt(CMD_LIVE_START, kind, 1)


def req_live_stop(kind: int) -> bytes:
    return pkt(CMD_LIVE_STOP, kind, 0, 0)


# ---------- fine della risposta ----------
def response_complete(pacchetti: list[bytes]) -> bool:
    """True se sono arrivati tutti i pacchetti annunciati dall'header (byte 2).
    FC, stress e HRV: totale header compreso; passi: soli pacchetti dati; byte 1 = 0xFF: nessun dato."""
    if not pacchetti:
        return False
    p = pacchetti[0]
    if p[0] in (CMD_SET_TIME, CMD_BATTERY) or p[1] == 0xFF:
        return True
    if p[0] == CMD_STEPS:
        return p[1] == 0xF0 and len({x[5] for x in pacchetti[1:]}) >= p[2]
    if p[0] in (CMD_HR_LOG, CMD_STRESS_LOG, CMD_HRV_LOG):
        return p[1] == 0 and p[2] > 0 and len({x[1] for x in pacchetti}) >= p[2]
    return False


def big_complete(raw: bytes) -> bool:
    """True se e' arrivato tutto il corpo dichiarato dall'intestazione big data (BC tipo len(2) crc(2))."""
    return len(raw) >= 6 and len(raw) >= 6 + int.from_bytes(raw[2:4], "little")


def missing(pacchetti: list[bytes]) -> str | None:
    """None se la risposta e' completa, altrimenti una descrizione di cio' che manca."""
    if response_complete(pacchetti):
        return None
    if not pacchetti:
        return "nessuna risposta"
    p = pacchetti[0]
    passi = p[0] == CMD_STEPS
    if p[1] != (0xF0 if passi else 0):
        return "header mancante"
    ricevuti = len({x[5] for x in pacchetti[1:]}) if passi else len({x[1] for x in pacchetti})
    return f"{ricevuti} pacchetti su {p[2]}"


def big_missing(raw: bytes) -> str | None:
    """Come `missing`, per il canale big data."""
    if big_complete(raw):
        return None
    if not raw:
        return "nessuna risposta"
    return f"{len(raw)} byte" + (f" su {6 + int.from_bytes(raw[2:4], 'little')}" if len(raw) >= 6 else "")


# ---------- decodifica ----------
def _valori_per_slot(pacchetti: list[bytes], primo: int) -> list[int]:
    """Valori in ordine di slot: il pacchetto 1 ne contiene `primo`, i successivi 13.
    Un pacchetto perso vale zeri (= nessun campione), cosi' i valori seguenti restano all'ora giusta."""
    per_seq = {p[1]: p for p in pacchetti if p[1] not in (0, 0xFF)}
    valori: list[int] = []
    for seq in range(1, max(per_seq, default=0) + 1):
        n = primo if seq == 1 else 13
        valori += list(per_seq[seq][15 - n:15]) if seq in per_seq else [0] * n
    return valori


def decode_battery(p: bytes) -> tuple[int, bool]:
    """Risposta a CMD_BATTERY: (percentuale, in_carica)."""
    return p[1], bool(p[2])


def _slot_time(giorno: dt.date, indice: int, minuti: int) -> dt.datetime:
    return dt.datetime(giorno.year, giorno.month, giorno.day) + dt.timedelta(minutes=indice * minuti)


def decode_hr_log(pacchetti: list[bytes], giorno: dt.date) -> list[tuple[dt.datetime, int]]:
    """Log FC. Header (seq 0): n pacchetti e intervallo in minuti. Seq 1: timestamp (4 byte) + 9 valori.
    Seq >= 2: 13 valori. Valore 0 = nessun campione. Lo slot i vale l'ora LOCALE i*intervallo dalla mezzanotte."""
    if not pacchetti or pacchetti[0][1] == 0xFF:
        return []
    intervallo = next((p[3] for p in pacchetti if p[1] == 0), 5) or 5
    valori = _valori_per_slot(pacchetti, 9)
    return [(_slot_time(giorno, i, intervallo), v)
            for i, v in enumerate(valori[: 24 * 60 // intervallo]) if v]


def decode_series(pacchetti: list[bytes], giorno: dt.date) -> list[tuple[dt.datetime, int]]:
    """Stress e HRV. Header: n pacchetti e intervallo (30 min). Seq 1: 12 valori (byte 3..14);
    seq >= 2: 13 valori (byte 2..14). Confermato confrontando con i dati del cloud dell'app."""
    if not pacchetti or pacchetti[0][1] == 0xFF:
        return []
    intervallo = next((p[3] for p in pacchetti if p[1] == 0), 30) or 30
    valori = _valori_per_slot(pacchetti, 12)
    return [(_slot_time(giorno, i, intervallo), v)
            for i, v in enumerate(valori[: 24 * 60 // intervallo]) if v]


def decode_steps(pacchetti: list[bytes]) -> list[dict]:
    """Passi per slot da 15 minuti. Pacchetto dati: 43 AA MM GG idx n_pkt tot cal(2) passi(2) dist(2),
    data in BCD. idx*15 minuti = ora locale di inizio slot. cal_raw sembra in centesimi di kcal."""
    righe = []
    for p in pacchetti:
        if p[1] in (0xF0, 0xFF):
            continue
        try:
            d = dt.date(2000 + unbcd(p[1]), unbcd(p[2]), unbcd(p[3]))
        except ValueError:
            continue
        cal, passi, dist = struct.unpack("<HHH", p[7:13])
        righe.append({"data": d, "slot": p[4], "ora": _slot_time(d, p[4], 15),
                      "passi": passi, "cal_raw": cal, "distanza_m": dist})
    return righe


def decode_spo2(raw: bytes, oggi: dt.date) -> list[tuple[dt.date, int, int, int]]:
    """Big data SpO2: BC 2A len(2) crc(2) + blocchi da 49 byte: [giorni fa] + 24 coppie (min, max) per ora.
    Restituisce (data, ora, min, max) solo per le ore con misura."""
    if len(raw) < 6 or raw[0] != BIG_MAGIC or raw[1] != BIG_SPO2 or not big_complete(raw):
        return []
    n = int.from_bytes(raw[2:4], "little")
    corpo = raw[6:6 + n]
    righe = []
    for k in range(0, len(corpo) - 48, 49):
        blocco = corpo[k:k + 49]
        giorno = oggi - dt.timedelta(days=blocco[0])
        for h in range(24):
            mn, mx = blocco[1 + 2 * h], blocco[2 + 2 * h]
            if mn or mx:
                righe.append((giorno, h, mn, mx))
    return righe


SLEEP_STAGES = {2: "leggero", 3: "profondo", 4: "rem", 5: "sveglio"}  # 2/3/4 verificati; 5 presunto


def decode_sleep(raw: bytes, oggi: dt.date) -> list[dict]:
    """Big data sonno: BC 27 len(2) crc(2) + corpo.
    Corpo: [n giorni], poi per giorno: giorni_fa, lunghezza, inizio (2 LE, minuti dalla mezzanotte),
    fine (2 LE), coppie (fase, minuti). Se inizio > fine la notte e' iniziata il giorno prima."""
    if len(raw) < 7 or raw[0] != BIG_MAGIC or raw[1] != BIG_SLEEP or not big_complete(raw):
        return []
    corpo = raw[6:6 + int.from_bytes(raw[2:4], "little")]
    notti, i = [], 1
    for _ in range(corpo[0] if corpo else 0):
        if i + 6 > len(corpo):
            break
        giorni_fa, lung = corpo[i], corpo[i + 1]
        blocco = corpo[i + 2:i + 2 + lung]
        i += 2 + lung
        ini = int.from_bytes(blocco[0:2], "little")
        fin = int.from_bytes(blocco[2:4], "little")
        sveglia = oggi - dt.timedelta(days=giorni_fa)
        base = dt.datetime.combine(sveglia, dt.time())
        t_ini = base + dt.timedelta(minutes=ini) - (dt.timedelta(days=1) if ini > fin else dt.timedelta())
        fasi, t = [], t_ini
        for k in range(4, len(blocco) - 1, 2):
            fase, minuti = blocco[k], blocco[k + 1]
            fasi.append({"inizio": t, "fase": SLEEP_STAGES.get(fase, str(fase)), "codice": fase, "minuti": minuti})
            t += dt.timedelta(minutes=minuti)
        totali = {n: sum(f["minuti"] for f in fasi if f["codice"] == c) for c, n in SLEEP_STAGES.items()}
        notti.append({"data": sveglia, "inizio": t_ini, "fine": base + dt.timedelta(minutes=fin),
                      "minuti": sum(f["minuti"] for f in fasi), **totali, "fasi": fasi})
    return notti


def decode_live(pacchetti: list[bytes], kind: int) -> dict | None:
    """Misura live (CMD_LIVE_START). Nei primi ~13-25 s arrivano solo campioni grezzi; poi il byte 3 e'
    la FC (bpm) e, per kind=LIVE_BP, i byte 4 e 5 sono sistolica e diastolica (STIMA non validata)."""
    valide = [p for p in pacchetti if p[0] == CMD_LIVE_START and p[1] == kind and p[3] > 0]
    if not valide:
        return None
    u = valide[-1]
    out = {"bpm": u[3]}
    if kind == LIVE_BP and u[4] and u[5]:
        out.update(sistolica=u[4], diastolica=u[5])
    return out
