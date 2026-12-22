"""Client BLE (bleak) per la fascia Bionny 4.0. Solo richieste di lettura e le poche scritture documentate."""
from __future__ import annotations

import asyncio
import datetime as dt

from bleak import BleakClient, BleakScanner

from . import protocol as P


async def scan(nome: str = "Bionny", secondi: float = 12):
    """Elenca i dispositivi BLE vicini il cui nome contiene `nome` (vuoto = tutti)."""
    trovati = await BleakScanner.discover(timeout=secondi, return_adv=True)
    out = []
    for dev, adv in trovati.values():
        n = dev.name or adv.local_name or ""
        if nome.lower() in n.lower():
            out.append((adv.rssi, dev.address, n, adv.manufacturer_data, list(adv.service_uuids)))
    return sorted(out, reverse=True)


async def trova(indirizzo: str | None = None, nome: str = "Bionny", timeout: float = 30):
    """Trova la fascia per indirizzo o per nome. La fascia si annuncia solo se non e' connessa al telefono."""
    if indirizzo:
        dev = await BleakScanner.find_device_by_address(indirizzo, timeout=timeout)
    else:
        dev = await BleakScanner.find_device_by_name(nome, timeout=timeout)
    if not dev:
        raise RuntimeError("Fascia non trovata: Bluetooth del telefono spento? fascia carica e vicina?")
    return dev


class Band:
    """Sessione con la fascia: `async with Band(dev) as b: await b.battery()`."""

    def __init__(self, dev):
        self._c = BleakClient(dev, timeout=20)
        self.rx: list[bytes] = []
        self.big = bytearray()
        self.avvisi: list[str] = []  # risposte incomplete (pacchetti persi)

    async def __aenter__(self):
        await self._c.connect()
        await self._c.start_notify(P.CMD_NOTIFY, lambda _c, d: self.rx.append(bytes(d)))
        await self._c.start_notify(P.BIG_NOTIFY, lambda _c, d: self.big.extend(bytes(d)))
        return self

    async def __aexit__(self, *exc):
        await self._c.disconnect()

    async def _chiedi(self, p: bytes, cmd: int, attesa: float = 3.0, nome: str = "") -> list[bytes]:
        """Invia p e raccoglie le risposte con byte 0 == cmd: si ferma appena sono complete, altrimenti
        (header assente o pacchetti persi) quando non arrivano altri pacchetti."""
        self.rx.clear()
        await self._c.write_gatt_char(P.CMD_WRITE, p, response=False)
        t, visti = 0.0, 0
        while t < attesa + 4:
            await asyncio.sleep(0.05)
            t += 0.05
            risposte = [r for r in self.rx if r[0] == cmd]
            if P.response_complete(risposte):
                break
            n = len(risposte)
            if n != visti:
                visti, t = n, max(0.0, attesa - 1.2)
            if n >= 1 and t >= attesa:
                break
        risposte = [r for r in self.rx if r[0] == cmd]
        manca = P.missing(risposte)
        if manca:
            self.avvisi.append(f"{nome or hex(cmd)} ({manca})")
        return risposte

    async def battery(self):
        r = await self._chiedi(P.pkt(P.CMD_BATTERY), P.CMD_BATTERY, 1.5, "batteria")
        return P.decode_battery(r[0]) if r else None

    async def set_time(self, now: dt.datetime | None = None):
        await self._chiedi(P.set_time(now or dt.datetime.now()), P.CMD_SET_TIME, 1.5, "impostazione ora")

    async def hr_log(self, giorno: dt.date):
        return P.decode_hr_log(await self._chiedi(P.req_hr_log(giorno), P.CMD_HR_LOG, nome=f"FC {giorno}"), giorno)

    async def steps(self, giorni_fa: int = 0):
        return P.decode_steps(await self._chiedi(P.req_steps(giorni_fa), P.CMD_STEPS, 2.5, f"passi {dt.date.today() - dt.timedelta(days=giorni_fa)}"))

    async def stress(self, giorni_fa: int = 0):
        g = dt.date.today() - dt.timedelta(days=giorni_fa)
        return P.decode_series(await self._chiedi(P.req_series(P.CMD_STRESS_LOG, giorni_fa), P.CMD_STRESS_LOG, 2.5,
                                                  f"stress {g}"), g)

    async def hrv(self, giorni_fa: int = 0):
        g = dt.date.today() - dt.timedelta(days=giorni_fa)
        return P.decode_series(await self._chiedi(P.req_series(P.CMD_HRV_LOG, giorni_fa), P.CMD_HRV_LOG, 2.5,
                                                  f"HRV {g}"), g)

    async def big_data(self, tipo: int, attesa: float = 4.0, nome: str = "") -> bytes:
        """Si ferma quando e' arrivata tutta la lunghezza dichiarata, al massimo dopo `attesa` secondi."""
        self.big.clear()
        await self._c.write_gatt_char(P.BIG_WRITE, P.req_big(tipo), response=False)
        t = 0.0
        while t < attesa and not P.big_complete(self.big):
            await asyncio.sleep(0.05)
            t += 0.05
        manca = P.big_missing(self.big)
        if manca:
            self.avvisi.append(f"{nome or hex(tipo)} ({manca})")
        return bytes(self.big)

    async def spo2(self):
        return P.decode_spo2(await self.big_data(P.BIG_SPO2, nome="SpO2"), dt.date.today())

    async def sleep(self):
        """Ultima notte registrata (la fascia restituisce solo il sonno principale, non i pisolini)."""
        return P.decode_sleep(await self.big_data(P.BIG_SLEEP, nome="sonno"), dt.date.today())

    async def live(self, kind: int = P.LIVE_HR, secondi: int = 40):
        """Misura in tempo reale. Fascia ferma e aderente; la pressione e' una stima non validata."""
        self.rx.clear()
        await self._c.write_gatt_char(P.CMD_WRITE, P.req_live_start(kind), response=False)
        await asyncio.sleep(secondi)
        await self._c.write_gatt_char(P.CMD_WRITE, P.req_live_stop(kind), response=False)
        await asyncio.sleep(1)
        return P.decode_live(list(self.rx), kind)

    async def gatt_dump(self, leggi: bool = False) -> list[dict]:
        """Servizi e caratteristiche (solo lettura)."""
        out = []
        for s in self._c.services:
            for ch in s.characteristics:
                voce = {"servizio": s.uuid, "caratteristica": ch.uuid, "proprieta": list(ch.properties)}
                if leggi and "read" in ch.properties:
                    try:
                        voce["valore_hex"] = bytes(await self._c.read_gatt_char(ch)).hex()
                    except Exception as e:  # noqa: BLE001
                        voce["errore"] = str(e)
                out.append(voce)
        return out
