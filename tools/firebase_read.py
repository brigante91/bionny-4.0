#!/usr/bin/env python3
"""Legge i PROPRI dati dell'account Bionny salvati su Firebase (sola lettura, solo libreria standard).

Serve a confrontare i dati e i calcoli dell'app con quelli decodificati direttamente dalla fascia.
Usalo solo con il tuo account. Non scrive nulla su Firebase e non legge dati di altri utenti.

  python3 tools/firebase_read.py --config firebase.json [--giorni 14] [--out out]

Chiede email e password con getpass (non vengono mostrate ne' salvate; il token resta in memoria).
firebase.json: copia firebase.example.json e compila i tre valori estraendoli dal TUO APK
(vedi docs/APK_ANALYSIS.md). Nel repository non e' inclusa nessuna chiave.
"""
import argparse
import datetime as dt
import getpass
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


def http(url, dati=None, token=None, schema="Bearer"):
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = f"{schema} {token}"
    corpo = json.dumps(dati).encode() if dati is not None else None
    req = urllib.request.Request(url, data=corpo, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read())
        except Exception:  # noqa: BLE001
            return e.code, {"error": str(e)}


def valore(v):
    """Valore Firestore REST -> Python."""
    (tipo, x), = v.items()
    if tipo == "mapValue":
        return {k: valore(y) for k, y in x.get("fields", {}).items()}
    if tipo == "arrayValue":
        return [valore(y) for y in x.get("values", [])]
    if tipo == "integerValue":
        return int(x)
    if tipo == "doubleValue":
        return float(x)
    if tipo == "nullValue":
        return None
    return x


def doc(d):
    return {k: valore(v) for k, v in d.get("fields", {}).items()}


def struttura(x):
    """Solo nomi dei campi e tipi, senza valori."""
    if isinstance(x, dict):
        return {k: struttura(v) for k, v in x.items()}
    if isinstance(x, list):
        return [struttura(x[0])] if x else []
    return type(x).__name__


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--config", default="firebase.json")
    p.add_argument("--giorni", type=int, default=14)
    p.add_argument("--out", default="out")
    a = p.parse_args()
    cfg = json.loads(Path(a.config).read_text())
    fs = f"https://firestore.googleapis.com/v1/projects/{cfg['project_id']}/databases/(default)/documents"

    email = input("Email: ").strip()
    pw = getpass.getpass("Password (non mostrata, non salvata): ")
    s, r = http(f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={cfg['api_key']}",
                {"email": email, "password": pw, "returnSecureToken": True})
    del pw
    if s != 200:
        raise SystemExit(f"Login fallito: {r.get('error', {}).get('message', s)}")
    token, uid = r["idToken"], r["localId"]

    esito = {"profilo": None, "health_snapshots": {}}
    s, r = http(f"{fs}/users/{uid}", token=token)
    if s == 200:
        esito["profilo"] = doc(r)
    for k in range(a.giorni):
        g = (dt.date.today() - dt.timedelta(days=k)).isoformat()
        s, r = http(f"{fs}/health_snapshots/{uid}_{g}", token=token)
        if s == 200:
            esito["health_snapshots"][g] = doc(r)
    token = None

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    f = out / f"firebase_{dt.datetime.now():%Y%m%d-%H%M}.json"
    f.write_text(json.dumps(esito, indent=1, ensure_ascii=False))
    f.chmod(0o600)
    print(f"Giorni trovati: {len(esito['health_snapshots'])} su {a.giorni}")
    esempio = next(iter(esito["health_snapshots"].values()), {})
    print(json.dumps(struttura(esempio), indent=1)[:4000])
    print(f"Salvato: {f}  (contiene dati personali: non committarlo)")


if __name__ == "__main__":
    sys.exit(main())
