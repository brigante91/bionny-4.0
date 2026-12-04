"""Archivio SQLite locale per i dati scaricati dalla fascia (stesso schema della sync di esempio)."""
from __future__ import annotations

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS hr      (ts TEXT PRIMARY KEY, bpm INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS stress  (ts TEXT PRIMARY KEY, valore INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS hrv     (ts TEXT PRIMARY KEY, ms INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS steps   (data TEXT NOT NULL, slot INTEGER NOT NULL, passi INTEGER, cal_raw INTEGER,
                                    distanza_m INTEGER, PRIMARY KEY (data, slot));
CREATE TABLE IF NOT EXISTS spo2    (data TEXT NOT NULL, ora INTEGER NOT NULL, min_pct INTEGER, max_pct INTEGER,
                                    PRIMARY KEY (data, ora));
CREATE TABLE IF NOT EXISTS live    (ts TEXT PRIMARY KEY, tipo TEXT, bpm INTEGER, sistolica INTEGER, diastolica INTEGER);
CREATE TABLE IF NOT EXISTS battery (ts TEXT PRIMARY KEY, pct INTEGER, in_carica INTEGER);
CREATE TABLE IF NOT EXISTS sleep   (data TEXT PRIMARY KEY, inizio TEXT, fine TEXT, minuti INTEGER, leggero INTEGER,
                                    profondo INTEGER, rem INTEGER, sveglio INTEGER);
CREATE TABLE IF NOT EXISTS sleep_stages (inizio TEXT PRIMARY KEY, fase TEXT, codice INTEGER, minuti INTEGER);
"""


def apri(percorso: str) -> sqlite3.Connection:
    con = sqlite3.connect(percorso)
    con.executescript(SCHEMA)
    return con


def salva_serie(con, tabella: str, righe) -> None:
    """Per hr/stress/hrv: righe = [(datetime, valore)]."""
    con.executemany(f"INSERT OR REPLACE INTO {tabella} VALUES (?,?)",
                    [(t.isoformat(sep=" ", timespec="minutes"), v) for t, v in righe])


def salva_passi(con, righe) -> None:
    con.executemany("INSERT OR REPLACE INTO steps VALUES (?,?,?,?,?)",
                    [(r["data"].isoformat(), r["slot"], r["passi"], r["cal_raw"], r["distanza_m"]) for r in righe])


def salva_spo2(con, righe) -> None:
    con.executemany("INSERT OR REPLACE INTO spo2 VALUES (?,?,?,?)",
                    [(g.isoformat(), h, a, b) for g, h, a, b in righe])


def salva_sonno(con, notti) -> None:
    f = lambda t: t.isoformat(sep=" ", timespec="minutes")  # noqa: E731
    con.executemany("INSERT OR REPLACE INTO sleep VALUES (?,?,?,?,?,?,?,?)",
                    [(n["data"].isoformat(), f(n["inizio"]), f(n["fine"]), n["minuti"], n["leggero"],
                      n["profondo"], n["rem"], n["sveglio"]) for n in notti])
    con.executemany("INSERT OR REPLACE INTO sleep_stages VALUES (?,?,?,?)",
                    [(f(x["inizio"]), x["fase"], x["codice"], x["minuti"]) for n in notti for x in n["fasi"]])
