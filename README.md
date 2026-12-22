# bionny-4.0

Strumenti **non ufficiali** per leggere i dati della fascia fitness **Bionny 4.0** (modello `H59B`) direttamente
via Bluetooth Low Energy, senza passare dal telefono né dal cloud, e per documentare il protocollo.

> **Avvertenze**
> - Progetto indipendente, non affiliato né approvato dal produttore. Scopo: interoperabilità e uso personale sui
>   propri dati.
> - **Non è un dispositivo medico** e questo software non fa diagnosi. La pressione che la fascia restituisce è una
>   *stima non validata* (lo dichiara anche il produttore).
> - Il protocollo è stato ricavato da una sola fascia (firmware `H59B_1.00.00_260402`): altre versioni potrebbero
>   differire. Usalo a tuo rischio.
> - Nel repository **non ci sono dati personali, chiavi o credenziali**.

## Cosa fa

- Trova la fascia, elenca i servizi GATT (sola lettura).
- Scarica e decodifica: **batteria, frequenza cardiaca (5 min), HRV e stress (30 min), SpO2 (orario), passi (slot da
  15 min), sonno (fasi leggero, profondo, REM)** e salva tutto in un file SQLite locale.
- Misure in tempo reale: **frequenza cardiaca** e **pressione (stima)**.
- Documenta il protocollo con tutti i codici comando verificati (`docs/PROTOCOL.md`).
- Strumento opzionale per leggere i **propri** dati dal cloud dell'app (Firebase) e usarli come riferimento per
  validare la decodifica (`tools/firebase_read.py`, `docs/FIREBASE.md`).
- Metodo di analisi dell'app, per chi vuole estendere il lavoro (`docs/APK_ANALYSIS.md`).

## Requisiti

- Python 3.10 o superiore.
- Un adattatore Bluetooth LE sul PC (testato su Linux con BlueZ; `bleak` funziona anche su macOS e Windows, non
  testati qui).
- La fascia **non connessa al telefono** (spegni il Bluetooth del telefono) e carica.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Uso rapido

Cercare la fascia (si annuncia come `Bionny 4.0`, solo se non è connessa ad altro):

```bash
.venv/bin/python -m bionny scan
```

Elencare i servizi (sola lettura, aggiungi `--leggi` per leggere anche i valori leggibili):

```bash
.venv/bin/python -m bionny gatt --leggi
```

Scaricare gli ultimi giorni e salvarli in `bionny.db`:

```bash
.venv/bin/python -m bionny sync --giorni 2
```

Misura in tempo reale (fascia ferma e ben aderente al polso, ~40 secondi):

```bash
.venv/bin/python -m bionny live fc
.venv/bin/python -m bionny live pressione --db bionny.db
```

Tutti i comandi accettano `--indirizzo AA:BB:CC:DD:EE:FF` se preferisci non cercare per nome. Il comando `sync` imposta
l'ora della fascia (necessaria per interpretare gli slot) e non cancella nulla dalla fascia.

Se qualche pacchetto va perso, `sync` stampa `ATTENZIONE, dati incompleti` con la misura e il giorno: basta ripeterlo. I
campioni ricevuti restano all'ora giusta; SpO2 e sonno incompleti vengono scartati.

### Cosa trovi nel database

| Tabella | Colonne | Note |
|---|---|---|
| `hr` | `ts`, `bpm` | un campione ogni 5 minuti, ora locale |
| `hrv` | `ts`, `ms` | ogni 30 minuti |
| `stress` | `ts`, `valore` | ogni 30 minuti, scala 0-100 |
| `steps` | `data`, `slot`, `passi`, `cal_raw`, `distanza_m` | slot da 15 min (`slot*15` = minuti dalla mezzanotte); `cal_raw/100` = kcal |
| `spo2` | `data`, `ora`, `min_pct`, `max_pct` | una riga per ora con misura |
| `live` | `ts`, `tipo`, `bpm`, `sistolica`, `diastolica` | misure a richiesta (pressione = stima) |
| `battery` | `ts`, `pct`, `in_carica` | |
| `sleep` | `data`, `inizio`, `fine`, `minuti`, `leggero`, `profondo`, `rem`, `sveglio` | una riga per notte (`data` = giorno del risveglio) |
| `sleep_stages` | `inizio`, `fase`, `codice`, `minuti` | le singole fasi della notte |

## Come funziona, in breve

La fascia usa il protocollo delle smart ring **Colmi/QRing** (SDK "QC"): pacchetti da **16 byte** su una
caratteristica di scrittura e una di notifica (`6e400002` / `6e400003`), byte 0 = comando, byte 15 = somma dei primi 15
byte modulo 256. SpO2 e sonno passano da un secondo canale ("big data", `de5bf72a` / `de5bf729`).

Tre dettagli che fanno la differenza (scoperti per confronto con i dati dell'app):

1. Lo storico FC (`0x15`) si richiede con il timestamp della **mezzanotte UTC** del giorno, non quella locale.
2. Stress e HRV (`0x37`, `0x39`): il **primo pacchetto contiene 12 valori**, non 13, altrimenti gli orari slittano di
   mezz'ora.
3. Gli slot sono sempre in **ora locale** della fascia: l'ora va sincronizzata prima di leggere.

### Codici comando verificati

| Cosa | Richiesta | Risposta (sintesi) |
|---|---|---|
| Batteria | `03` | `03 <%> <in_carica>` |
| Imposta ora | `01 AA MM GG hh mm ss 01` (BCD) | `01 00 ...` |
| Passi per slot | `43 <giorni fa> 0F 00 5F 01` | `43 AA MM GG idx n tot cal(2) passi(2) dist(2)`; `43 FF` = nessun dato |
| Log FC | `15 <mezzanotte UTC, 4 byte LE>` | header `15 00 n 05`, poi 9 + 13 valori per pacchetto |
| Stress | `37 <giorni fa>` | header `37 00 n 1E`, poi 12 + 13 valori |
| HRV | `39 <giorni fa>` | idem |
| SpO2 orario (big data) | `BC 2A 01 00 FF 00 FF` | `BC 2A len crc` + blocchi da 49 byte |
| Sonno (big data) | `BC 27 01 00 FF 00 FF` | inizio/fine in minuti + coppie (fase, minuti): 2 leggero, 3 profondo, 4 REM |
| Misura live | `69 <1=FC, 2=pressione> 01`, stop `6A <tipo> 00 00` | byte 3 = FC, byte 4/5 = pressione |
| Impostazioni auto | `16`, `2C`, `36`, `38`, `0C` con `<cmd> 01` (lettura) o `<cmd> 02 01 ...` (scrittura) | vedi `docs/PROTOCOL.md` |
| Non supportato | es. `74` (temperatura) | `F4 EE ...` (codice con bit alto + `EE`) |

La tabella completa, con i layout bit per bit e quello che **non** abbiamo trovato (storico pressione, temperatura),
è in [`docs/PROTOCOL.md`](docs/PROTOCOL.md).

## Struttura del repository

```
bionny/            libreria: protocol.py (puro, testabile), client.py (BLE), storage.py (SQLite), cli.py
tools/             firebase_read.py: lettura (solo propri dati) del cloud dell'app, per confronto
docs/              PROTOCOL.md, FIREBASE.md, APK_ANALYSIS.md
tests/             test offline con pacchetti sintetici
firebase.example.json   modello di configurazione (nessuna chiave inclusa)
```

Test (non servono Bluetooth né la fascia):

```bash
python3 -m unittest discover -s tests -v
```

## Firebase (opzionale)

L'app salva su Firebase uno snapshot giornaliero con le serie e i punteggi che calcola (sleep, strain, recovery).
Leggerli è utile come **riferimento** per capire cosa sia corretto nella decodifica. Serve solo il tuo account
(email e password): lo script chiede la password a terminale, non la salva e non scrive nulla sul cloud. La
configurazione Firebase (`project_id`, `api_key`, `app_id`) non è nel repository: si ricava dal proprio APK, come
spiegato in [`docs/APK_ANALYSIS.md`](docs/APK_ANALYSIS.md). La struttura dei dati è in
[`docs/FIREBASE.md`](docs/FIREBASE.md).

```bash
cp firebase.example.json firebase.json    # compila i tre valori
python3 tools/firebase_read.py --config firebase.json --giorni 14
```

I file prodotti (`out/`, `*.db`, `firebase.json`) contengono dati personali e sono già in `.gitignore`.

## Cosa manca

- Codice della fase **sveglio** nel sonno (presunto `5`, non ancora osservato) e i brevi riposi diurni, che la fascia
  non restituisce.
- Storico automatico della **pressione**, se esiste.
- Temperatura cutanea: il sensore non sembra presente su questo modello.
- Formule di sleep score, recovery e strain dell'app (Dart compilato).
- Contributi, correzioni e test su altre fascette/firmware sono benvenuti.

## Licenza

MIT. Vedi [`LICENSE`](LICENSE).
