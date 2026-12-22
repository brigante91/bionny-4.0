# Protocollo BLE della Bionny 4.0 (modello H59B)

Tutto quanto segue e' stato ricavato osservando una fascia reale e confrontando i risultati con quello che mostra
l'app e con i dati che l'app salva su Firebase. Lo stato di ogni comando e' indicato: **verificato** (risposta
decodificata e confrontata con l'app), **letto** (risposta ottenuta ma non confrontata), **non supportato**,
**non provato**.

## 1. Identificazione

| Elemento | Valore |
|---|---|
| Nome annunciato | `Bionny 4.0` |
| Modello (Device Information 0x2A27) | `H59B_V1.0` |
| Firmware (0x2A26) | `H59B_1.00.00_260402` |
| Chip | Realtek (l'app include lo SDK Realtek per gli aggiornamenti firmware) |
| Dati del produttore nell'annuncio | company id `0x1234`, servizio `0xFEE7` e `0xFE00` |

La fascia **si annuncia solo se non e' connessa a un altro dispositivo**: spegni il Bluetooth del telefono (non basta
chiudere l'app) prima di cercarla. Una sola connessione alla volta: mentre il PC e' connesso, l'app non sincronizza.

## 2. Servizi GATT

| Servizio | Caratteristica | Proprieta' | Uso |
|---|---|---|---|
| `6e40fff0-b5a3-f393-e0a9-e50e24dcca9e` | `6e400002-...` | write, write-without-response | **comandi** (16 byte) |
| | `6e400003-...` | notify | **risposte** ai comandi |
| `de5bf728-d711-4e47-af26-65e3012a5dc7` | `de5bf72a-...` | write | richieste **big data** |
| | `de5bf729-...` | notify | risposte big data |
| `0000fee7-...` (Tencent) | `fea1`, `fea2`, `fec9` | read/write/indicate | non usato per i dati |
| `0000180a-...` Device Information | `2a23`, `2a25`, `2a26`, `2a27` | read | modello, firmware |

Nessun pairing o bonding e' richiesto per scrivere sulle caratteristiche. Il protocollo e' lo stesso delle smart ring
Colmi R02 / QRing (SDK "QC"): esistono progetti open source per quella famiglia.

## 3. Formato dei pacchetti (canale comandi)

- Richiesta e risposta sono sempre **16 byte**.
- Byte 0 = codice comando. Byte 15 = **somma dei byte 0..14 modulo 256**.
- Una risposta di errore ("comando non supportato") ha il codice con il bit alto acceso e il byte 1 = `0xEE`:
  comando `0x74` -> risposta `F4 EE ...`; `0x0F` -> `8F EE`; `0x13` -> `93 EE`.
- Le date sono in **BCD** (`26 12 03` = 03/12/2026). Gli orari degli slot sono in **ora locale** della fascia, per
  questo va sincronizzata l'ora.
- Risposte lunghe = piu' pacchetti, con il numero di sequenza nel byte 1 (0 = header).
- Fine della risposta: il byte 2 dell'header dice quanti pacchetti arrivano. Per `15`, `37` e `39` il totale comprende
  l'header; per `43` (header `43 F0 <n>`) conta solo i pacchetti dati. Il byte 1 = `FF` indica nessun dato.

## 4. Comandi del canale comandi

### 4.1 Base

| Comando | Richiesta | Risposta | Stato |
|---|---|---|---|
| Batteria | `03` | `03 <percentuale> <in_carica 0/1>` | verificato |
| Imposta ora | `01 AA MM GG hh mm ss 01` (BCD) | `01 00 ...` | verificato |
| Riepilogo giornaliero | `48` | `48 00 00 <passi LE>...` (layout completo non decodificato) | letto |

### 4.2 Passi per slot da 15 minuti (`0x43`)

Richiesta: `43 <giorni fa> 0F 00 5F 01`. Risposta:
- `43 F0 ...` header;
- uno o piu' pacchetti dati: `43 AA MM GG idx pkt tot cal(2 LE) passi(2 LE) distanza(2 LE)`, data in BCD;
- `43 FF` se nessun dato per il giorno.

`idx * 15 minuti` = ora **locale** di inizio dello slot (idx 48 = 12:00). `distanza` e' in metri. `cal` va divisa per 100
per ottenere kcal (157 -> 1,57, che l'app arrotonda a 2). **Verificato** contro i dati dell'app.

### 4.3 Storico frequenza cardiaca (`0x15`)

Richiesta: `15 <timestamp Unix LE, 4 byte>` dove il timestamp e' la **mezzanotte UTC** del giorno richiesto (non la
mezzanotte locale: con quella la fascia risponde `15 FF` = nessun dato).

Risposta:
- seq 0: `15 00 <n pacchetti> <intervallo in minuti = 5>` (header);
- seq 1: `15 01 <timestamp 4 byte> <9 valori>` (byte 6..14);
- seq >= 2: `15 NN <13 valori>` (byte 2..14).

Il valore dello slot `i` vale `bpm`; **0 = nessun campione**; lo slot `i` corrisponde all'ora locale
`i * intervallo` dalla mezzanotte locale. **Verificato** (12:40 = 63 bpm = valore mostrato dall'app).
Il giorno intero sono 288 slot da 5 minuti.

### 4.4 Stress (`0x37`) e HRV (`0x39`) storici

Richiesta: `37 <giorni fa>` / `39 <giorni fa>`. Risposta:
- seq 0: `<cmd> 00 <n pacchetti> <intervallo = 30>`;
- seq 1: **12 valori** (byte 3..14; il byte 2 non e' un valore);
- seq >= 2: **13 valori** (byte 2..14).

Valore 0 = nessun campione. Slot `i` = ora locale `i * 30 min`. HRV in millisecondi, stress in scala 0-100.
**Verificato** confrontando con il cloud dell'app (errore iniziale: contare 13 valori anche nel primo pacchetto
sposta tutto di mezz'ora).

### 4.5 Impostazioni delle misure automatiche

Lettura: `<cmd> 01`. Scrittura: `<cmd> 02 <abilita> [parametri]`.

| Misura | Comando | Scrittura | Note |
|---|---|---|---|
| Log FC | `16` | `16 02 01 05` (ogni 5 min) | lettura: `16 01 <en> <intervallo>` |
| SpO2 | `2C` | `2C 02 01` | |
| Stress | `36` | `36 02 01` | |
| HRV | `38` | `38 02 01` | |
| Pressione | `0C` | `0C 02 01 00 00 17 3B 3C` | abilitata, finestra 00:00-23:59, ogni 60 min; lettura: `0C 01 01 00 00 17 3B 3C` |
| Temperatura | `74` | - | **non supportata** (`F4 EE`); il sensore sembra assente su questo modello |

Sul dispositivo testato erano gia' tutte attive di fabbrica, tranne la temperatura.

### 4.6 Misura in tempo reale (`0x69` / `0x6A`)

- Avvio: `69 <tipo> 01`; stop: `6A <tipo> 00 00`. Tipi: `1` = frequenza cardiaca, `2` = pressione (stima).
- Per circa 13-25 secondi arrivano pacchetti `69 <tipo> 00 ...` con il segnale grezzo nei byte 6-7 (LE).
- Poi il **byte 3 = FC (bpm)**; per `tipo=2` anche **byte 4 = sistolica** e **byte 5 = diastolica**. I valori si
  stabilizzano in circa 30 secondi. Il pacchetto di stop riporta l'ultima FC nel byte 2.
- La pressione e' una **stima non validata** (lo dice anche la FAQ del produttore): non usarla a fini medici.
- Servono fascia ferma e ben aderente al polso. Il tipo SpO2 non e' stato provato.

### 4.7 Comandi presenti nell'app, non provati qui

| Comando | Funzione (da analisi dell'app) |
|---|---|
| `77 01 <sport>` / `77 04 <sport>` | avvio / stop modalita' allenamento |
| `7F ...` | promemoria sedentarieta' |
| `06 ...` | non disturbare |
| `61 ...`, notifiche | avvisi chiamate/messaggi |
| `08` | riavvio |
| comando di reset di fabbrica | **da non eseguire** |

### 4.8 Pacchetti inviati senza una richiesta corrispondente

Osservati in una cattura del traffico Bluetooth durante due sincronizzazioni. Arrivano su `6e400003`, con il solito
formato da 16 byte e checksum valido: chi legge le risposte deve filtrarli in base al byte 0.

| Pacchetto | Significato | Stato |
|---|---|---|
| `73 12 <passi 3 byte> <calorie 3 byte> <distanza 3 byte> ...` | totali del giorno in tempo reale | decodificato, non confrontato con l'app |
| `73 01 00 ...` | ignoto (visto una sola volta) | non decodificato |
| `2F F4 00 ...` | arriva insieme alla risposta a "imposta ora" (`01`); `F4` = 244 potrebbe essere la dimensione massima dei pacchetti | ipotesi |

In `73 12` i tre valori sono **big-endian**, al contrario dei passi per slot (`0x43`). La distanza e' in metri. Le calorie
sono in scala 10 volte piu' fine rispetto a `0x43`: vanno divise per 1000 per ottenere kcal. Passi e distanza cadono tra i
totali di `0x43` letti prima e dopo, e cosi' le calorie una volta riportate alla stessa scala.

Esempio sintetico: `73 12 00 03 E8 00 88 B8 00 02 BC 00 00 00 00 6E` = 1000 passi, 35 kcal, 700 m.

## 5. Canale big data

Richiesta (scrivere su `de5bf72a`): `BC <tipo> 01 00 FF 00 FF`. Risposta (notify su `de5bf729`, anche spezzata in piu'
notifiche, da concatenare): `BC <tipo> <lunghezza LE 2 byte> <crc 2 byte> <corpo>`.

### 5.1 SpO2 (`tipo = 0x2A`)

Il corpo e' una sequenza di blocchi da **49 byte**: `[giorni fa]` + 24 coppie `(min, max)`, una per ora locale.
Coppia `(0, 0)` = nessuna misura. **Verificato** (ora 12: 97/97 = valore mostrato dall'app).

### 5.2 Sonno (`tipo = 0x27`)

Richiesta `BC 27 01 00 FF 00 FF`. **Verificato**: una notte reale decodificata coincide segmento per segmento (orari,
fasi, minuti) con i `sleepSegments` salvati dall'app su Firebase.

Corpo:

| Offset | Contenuto |
|---|---|
| 0 | numero di giorni presenti |
| per ogni giorno: | |
| +0 | giorni fa (0 = notte terminata oggi) |
| +1 | lunghezza `L` del blocco che segue |
| +2..3 | inizio del sonno, minuti dalla mezzanotte locale (LE); se maggiore della fine, e' del giorno prima |
| +4..5 | fine del sonno (risveglio), minuti dalla mezzanotte locale (LE) |
| +6.. | `(L - 4) / 2` coppie `(fase, minuti)`, consecutive a partire dall'inizio |

Fasi: `2` = leggero, `3` = profondo, `4` = REM (verificati con i totali dell'app), `5` = sveglio (presunto, non ancora
osservato). La somma dei minuti coincide con la durata fine - inizio.

Esempio sintetico: `01 00 0C 64 05 86 01 02 3C 03 5A 04 1E 05 0A` = 1 giorno, oggi, inizio 1380 (23:00 del giorno
prima), fine 390 (06:30), poi leggero 60, profondo 90, REM 30, sveglio 10 (manca il resto per brevita').

Note:
- Senza sonno registrato la risposta e' `BC 27 01 00 BF 40 00` (corpo `00`). Con payload `00` o `01` al posto di `FF`
  il corpo e' `02`.
- La fascia restituisce **solo la notte principale**: i brevi riposi diurni che l'app mostra non compaiono (l'app
  li ricava altrove o li calcola).
- La fascia **non cancella** il sonno dopo la sincronizzazione dell'app: rileggendolo dopo, la notte e' ancora presente.
- Il punteggio del sonno (`sleepScore`) e l'efficienza sono calcolati dall'app.
- Lo SDK contiene anche un protocollo del sonno "vecchio" (comando `0x44 <giorni fa> 0F 00 5F 01`, stesso schema dei
  passi), scelto in base al flag `newSleepProtocol` della fascia: su questo modello risponde `C4 EE` (non supportato).

## 6. Cose che non abbiamo trovato

- **Storico pressione automatico**: lo SDK dell'app costruisce la richiesta come `14 <timestamp 4 byte> 00 32`
  (6 byte di payload, letto dallo smali). Provata con mezzanotte UTC e locale: **nessuna risposta**, nemmeno un errore.
  I comandi `0x0D`, `0x0E`, `0x0F`, `0x13` non restituiscono un elenco di misure. Nel cloud dell'app compaiono solo
  le misure fatte a mano.
- **Temperatura cutanea**: lo SDK prevede `3C` come interrogazione di supporto ("read_temperature_support") e poi due
  richieste ("interval" e "file"). `3C` risponde `3C 00 40 00 20 ...` (nessun errore, significato dei byte non
  decodificato); il comando `0x17` risponde errore (`97 EE`); la richiesta big data `BC 25 01 00 .. <payload>` risponde
  con corpo `02` (payload 0, 1, 2) o `00` (payload `FF`): nessun dato. Il comando `0x74` (impostazione automatica) e'
  non supportato. Conclusione provvisoria: nessuna serie di temperatura registrata.
- Il comando `0x0D` risponde con un pacchetto che sembra contenere dati di profilo: non e' documentato qui.

## 7. Note pratiche

- Cercare la fascia con `BleakScanner.find_device_by_address` o per nome prima di connettersi: se il BlueZ ha perso la
  cache, `BleakClient(indirizzo)` da solo fallisce con "device not found".
- Dopo la connessione l'MTU predefinita e' 23: i comandi da 16 byte ci stanno, le risposte big data arrivano
  frammentate.
- Imposta l'ora della fascia prima di leggere gli storici.
- La fascia **non cancella i dati dopo la lettura**: non e' stato osservato che l'app svuoti passi o log FC. Per le
  altre serie non e' verificato.
