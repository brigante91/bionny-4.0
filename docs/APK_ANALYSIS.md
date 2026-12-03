# Come e' stata analizzata l'app (metodo)

Analisi **statica**, sull'app di cui si possiede una copia legittima. L'APK non e' incluso nel repository e non va
ridistribuito. Nessun codice decompilato e' riportato qui: solo fatti sul protocollo e metodo.

## 1. Cosa e' l'app

- `com.bionny.app`, app **Flutter** (logica in Dart compilato, `libapp.so`). BLE tramite plugin Android nativo che
  incapsula lo **SDK "QC"** (famiglia QRing/Colmi) con parti Realtek (aggiornamento firmware).
- Cloud: **Firebase** (Auth, Firestore, Storage, Realtime Database).
- Nessun server proprietario oltre a Firebase.

## 2. Strumenti usati

| Passo | Strumento | Cosa si ottiene |
|---|---|---|
| Aprire il pacchetto | `unzip` (un `.xapk` e' uno zip di APK) | `base`, `config.arm64_v8a`, risorse |
| Identificare il framework | cartelle `assets/flutter_assets`, `lib/arm64-v8a/libapp.so` | e' Flutter |
| Risorse e configurazione | `apktool d` | `AndroidManifest.xml`, `res/values/strings.xml`, smali |
| Costanti dello SDK | smali di `com.realsil.sdk.bbpro.params.Mmi` | valori numerici dei codici comando |
| Stringhe del Dart | `strings libapp.so` | nomi di file, classi, collezioni, messaggi di log |
| Struttura del Dart | [blutter](https://github.com/worawit/blutter) | classi, funzioni e assembly con i nomi |
| Plugin nativo | decompilatore Java (es. jadx) su `classes.dex` | nomi dei metodi del plugin e delle richieste BLE |

Blutter ricostruisce il runtime Dart della versione esatta (qui 3.11.1) e produce `asm/`, `pp.txt` e `objs.txt`.
Richiede `cmake`, `ninja`, un compilatore C++ recente (gcc >= 13 o clang >= 16), `libicu` e `capstone`.

```bash
git clone https://github.com/worawit/blutter && cd blutter
python3 -m venv .venv && .venv/bin/pip install pyelftools requests
.venv/bin/python blutter.py /percorso/lib/arm64-v8a out
```

## 3. Come ricavare la configurazione Firebase (per `tools/firebase_read.py`)

I valori `project_id`, `google_api_key` e `google_app_id` sono nell'APK, in `res/values/strings.xml` dopo
`apktool d`. Sono identificatori **pubblici** (l'app li invia a Google a ogni avvio) e non sono riportati in questo
repository: ricavali dal tuo APK e mettili in `firebase.json` (vedi `firebase.example.json`).

## 4. Ricavare i nomi delle collezioni Firestore

Dal dump di blutter: cercare le stringhe costanti e vedere dove sono caricate.

```bash
grep -a 'String: "health_snapshots"' out/pp.txt
grep -rl 'health_snapshots' out/asm | head
```

In `firebase_database_service.dart` il documento e' composto da `uid`, `_` e la data `AAAA-MM-GG`.

## 5. Ricavare i codici dei comandi

1. I nomi dei metodi del plugin (`getHeartRate`, `getSleepData`, `getBloodPressure`, `startOneKeyMeasure`, ...)
   dicono quali funzioni esistono.
2. Le impostazioni delle misure automatiche usano costanti `Mmi.*` dello SDK: leggere il valore in smali (es.
   `AU_MMI_DEV_MIC_VOL_DOWN = 0x16`) restituisce il codice comando reale (`0x16` = log FC).
3. Le richieste di lettura con "giorni fa" sono dentro lo SDK compilato: i codici si trovano per tentativi sulla
   fascia (richieste di sola lettura) e confrontando le risposte con i valori mostrati dall'app.
4. Per la verita' di riferimento: leggere i propri dati dal cloud con `tools/firebase_read.py` e confrontarli con la
   decodifica locale (orari, valori, arrotondamenti).

## 6. Alternative per catturare il traffico

Su Android: attivare "Registro HCI Bluetooth" nelle opzioni sviluppatore, fare una sincronizzazione completa, recuperare
`btsnoop_hci.log` e aprirlo in Wireshark con il filtro `btatt`. E' la strada piu' affidabile per i comandi che non si
riescono a ricavare dal codice.

## 7. Limiti e avvertenze

- Il Dart e' compilato AOT: le formule dei punteggi (sleep, recovery, strain) non sono leggibili con `strings`; con
  blutter sono leggibili solo come assembly.
- Non inviare alla fascia comandi di scrittura sconosciuti: reset di fabbrica e riavvio esistono. Sulle prove si sono
  usati solo comandi di lettura e le poche scritture documentate in `PROTOCOL.md`.
- Questo progetto non e' affiliato al produttore ed e' fornito a scopo di interoperabilita' e uso personale.
