# Cosa salva l'app su Firebase

L'app Bionny usa Firebase (Auth con email e password, Firestore, Storage). Dopo ogni sincronizzazione con la fascia
fa tre passi: **1** legge dalla fascia, **2** salva nel database locale del telefono, **3** carica su Firebase. Se il
cloud non risponde, i dati restano in locale. La voce "ripristino dal server" dell'app ripristina il **profilo** e
l'**accoppiamento** dal cloud: e' diversa da "ripristina impostazioni di fabbrica" (reset della fascia).

Questo documento descrive solo la **struttura**, ricavata dal proprio account. Nessun valore personale e' incluso.
Lo script `tools/firebase_read.py` legge i dati del proprio account in sola lettura.

## Collezioni

| Percorso | Contenuto |
|---|---|
| `users/{uid}` | profilo (nessuna sottocollezione) |
| `health_snapshots/{uid}_{AAAA-MM-GG}` | uno snapshot per giorno con tutte le serie e i punteggi calcolati dall'app |
| `activities`, `activities_v1`, `pairing` | esistono e rispondono `200`, ma risultavano vuote per l'account provato |

Storage: nessun file sotto `users/{uid}/` per l'account provato.

## `users/{uid}`

`email`, `displayName`, `photoUrl`, `gender`, `birthYear`, `birthMonth`, `birthDay`, `heightCm`, `weightKg`,
`weightUpdatedAt`, `createdAt`, `lastSeen`. Sono dati personali: il peso, l'altezza e l'eta' servono all'app per i
calcoli di calorie e della stima del VO2 massimo.

## `health_snapshots/{uid}_{data}`

Serie (liste di oggetti, orari `HH:MM` locali):

| Campo | Contenuto |
|---|---|
| `heartRates` | `{time, value}` ogni 5 minuti (come il log FC della fascia) |
| `hrvs` | `{time, value}` HRV in ms (float), ogni 30 minuti |
| `stresses` | `{time, value}` stress, ogni 30 minuti |
| `bloodOxygen` | `{time, min, max}` orario dalla fascia, piu' misure manuali con `source: "measured"` e `value` |
| `bloodPressures` | `{time, sbp, dbp, tz}`: solo le misure manuali (misurazione in un tocco), `tz` = offset in minuti |
| `stepsHistory` | `{time, steps, calories, distance}` per ora (`calories` in kcal arrotondate, `distance` in metri) |
| `sleepSegments` | `{start, end, duration (min), type}` con date complete; `type = 2` osservato per un riposo da fermo |

Campi scalari e punteggi calcolati dall'app:

| Campo | Note osservate |
|---|---|
| `steps`, `energyKcal`, `rawBandEnergyKcal`, `exerciseMinutes` | totali del giorno |
| `rhrBpm` | coincide con il minimo FC del giorno |
| `lastHrBpm`, `hrvMs`, `spo2` | ultima FC, HRV e SpO2 del giorno |
| `stressScore` | coincide con la media dei campioni di stress |
| `sleepScore`, `sleepMinutes`, `sleepEfficiency`, `bedtime`, `wakeTime` | calcolati dall'app dai segmenti |
| `lightSleepMinutes`, `remSleepMinutes`, `awakeSleepMinutes`, `sleep_v2` | ripartizione del sonno |
| `recoveryNightRhr`, `recoveryNightHrv`, `recoveryValidNightsCount`, `recoveryMissingReason` | recupero: l'app mostra "calibrating" finche' non ha abbastanza notti |
| `strainScore`, `strainHrPoints`, `strainLoadPoints`, `strainStepPoints`, `strainElevatedHrMinutes`, `strainLevelKey`, `strainConclusionKey` | carico (strain) calcolato dall'app |
| `isReal`, `userId`, `date` | metadati |

Conclusioni utili:
- I punteggi (sleep, recovery, strain, stress) **sono dell'app**, non della fascia: dalla fascia si ottengono solo
  i dati grezzi (FC, HRV, stress, SpO2, passi, segmenti di sonno).
- Il cloud e' un buon riferimento per **validare la decodifica**: confrontando gli orari delle serie si e' scoperto lo
  sfasamento di mezz'ora su stress e HRV.
- Le regole di sicurezza di Firestore permettono di leggere i propri documenti. Non si leggono dati di altri utenti.
