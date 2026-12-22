"""Riga di comando: python -m bionny {scan,gatt,sync,live}"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
from pathlib import Path

from . import client, storage
from . import protocol as P


async def _scan(a):
    righe = await client.scan(a.nome, a.secondi)
    for rssi, addr, nome, mf, uuids in righe:
        print(f"{addr}  rssi={rssi:>4}  nome={nome or '-'}  mfr={list(mf)}  servizi={uuids[:2]}")
    if not righe:
        print("Nessun dispositivo: fascia accesa, vicina e NON connessa al telefono?")


async def _gatt(a):
    dev = await client.trova(a.indirizzo, a.nome)
    async with client.Band(dev) as b:
        voci = await b.gatt_dump(a.leggi)
    print(json.dumps(voci, indent=1))


async def _sync(a):
    dev = await client.trova(a.indirizzo, a.nome)
    oggi = dt.date.today()
    dati = {"hr": [], "stress": [], "hrv": [], "steps": [], "spo2": []}
    async with client.Band(dev) as b:
        bat = await b.battery()
        await b.set_time()  # l'orologio della fascia deve essere giusto: gli slot dipendono dalla data
        for k in range(a.giorni):
            g = oggi - dt.timedelta(days=k)
            dati["hr"] += await b.hr_log(g)
            dati["steps"] += await b.steps(k)
            dati["stress"] += await b.stress(k)
            dati["hrv"] += await b.hrv(k)
        dati["spo2"] = await b.spo2()
        dati["sleep"] = await b.sleep()
    print(f"Batteria: {bat[0]}%" if bat else "Batteria: n/d")
    print({k: len(v) for k, v in dati.items()})
    for n in dati["sleep"]:
        print(f"Sonno {n['inizio']:%d/%m %H:%M} -> {n['fine']:%H:%M}: {n['minuti']} min "
              f"(leggero {n['leggero']}, profondo {n['profondo']}, REM {n['rem']}, sveglio {n['sveglio']})")
    for x in b.avvisi:
        print(f"ATTENZIONE, dati incompleti: {x}")
    if a.dry_run:
        print("Anteprima: nessuna scrittura (--dry-run).")
        return
    con = storage.apri(a.db)
    with con:
        storage.salva_serie(con, "hr", dati["hr"])
        storage.salva_serie(con, "stress", dati["stress"])
        storage.salva_serie(con, "hrv", dati["hrv"])
        storage.salva_passi(con, dati["steps"])
        storage.salva_spo2(con, dati["spo2"])
        storage.salva_sonno(con, dati["sleep"])
        if bat:
            con.execute("INSERT OR REPLACE INTO battery VALUES (?,?,?)",
                        (dt.datetime.now().isoformat(sep=" ", timespec="seconds"), bat[0], int(bat[1])))
    print(f"Scritto in {a.db}")


async def _live(a):
    dev = await client.trova(a.indirizzo, a.nome)
    kind = P.LIVE_BP if a.tipo == "pressione" else P.LIVE_HR
    async with client.Band(dev) as b:
        r = await b.live(kind, a.secondi)
    if not r:
        raise SystemExit("Nessuna misura valida: fascia ferma e aderente? prova --secondi 45")
    print(r, "(pressione = stima non validata)" if "sistolica" in r else "")
    if a.db:
        con = storage.apri(a.db)
        with con:
            con.execute("INSERT OR REPLACE INTO live VALUES (?,?,?,?,?)",
                        (dt.datetime.now().isoformat(sep=" ", timespec="seconds"), a.tipo, r["bpm"],
                         r.get("sistolica"), r.get("diastolica")))


def main():
    p = argparse.ArgumentParser(prog="bionny", description=__doc__)
    s = p.add_subparsers(dest="cmd", required=True)

    def comune(x):
        x.add_argument("--indirizzo", help="indirizzo BLE; se omesso cerca per nome")
        x.add_argument("--nome", default="Bionny")

    a = s.add_parser("scan", help="cerca la fascia")
    a.add_argument("--nome", default="Bionny")
    a.add_argument("--secondi", type=float, default=12)
    a.set_defaults(f=_scan)
    g = s.add_parser("gatt", help="elenca servizi e caratteristiche (sola lettura)")
    comune(g)
    g.add_argument("--leggi", action="store_true", help="legge anche le caratteristiche leggibili")
    g.set_defaults(f=_gatt)
    y = s.add_parser("sync", help="scarica i dati memorizzati e li salva in SQLite")
    comune(y)
    y.add_argument("--giorni", type=int, default=2)
    y.add_argument("--db", default="bionny.db")
    y.add_argument("--dry-run", action="store_true")
    y.set_defaults(f=_sync)
    l = s.add_parser("live", help="misura in tempo reale (FC o pressione stimata)")
    comune(l)
    l.add_argument("tipo", choices=["fc", "pressione"])
    l.add_argument("--secondi", type=int, default=40)
    l.add_argument("--db", default=None)
    l.set_defaults(f=_live)

    x = p.parse_args()
    asyncio.run(x.f(x))


if __name__ == "__main__":
    main()
