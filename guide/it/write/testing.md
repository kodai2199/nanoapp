# Test

!!! abstract "In breve"
    Un esperimento si può far girare in un test senza l’app, senza Qt e senza strumenti: `testing.start` gli collega
    strumenti simulati e restituisce i punti raccolti. Le funzioni del modulo si provano invece con `testing.check`,
    `testing.layout` e `testing.confirm`. Il comando `python -m nanoapp_sdk sync | check | run`, infine, tiene il
    manifest allineato al codice e permette di provare un esperimento dal terminale.

## Eseguire un esperimento in un test {#pytest}

Ogni plugin creato da un esempio ha un test da cui partire: `test_iv_curve.py`, `test_pretend_meter.py` o
`test_peak_current.py`. `uv run pytest`, scritto nella cartella del plugin, esegue tutte le funzioni `test_` di
tutti i file `test_`. Questo è quello della curva IV:

```python
--8<-- "packages/nanoapp-core/src/nanoapp_core/examples/iv-curve/test_iv_curve.py"
```

La funzione di supporto `sweep` collega il ruolo `smu` al canale `c` del source meter simulato, dove c’è un diodo, e
quindi i test vedono la curva di un diodo; sul canale `a`, quello predefinito, si leggerebbe solo rumore.
`testing.start(...)` esegue l’esperimento in un altro thread e restituisce subito un oggetto di controllo; `.wait()` attende
la fine della misura e restituisce un `testing.Result`:

| Campo | Contenuto |
|---|---|
| `state` | `"done"`, `"stopped"` (è stato premuto Ferma) oppure `"failed"` (il codice ha sollevato un’eccezione). |
| `points` | Un dizionario per ogni punto, con le colonne come chiavi. |
| `log`, `progress`, `times` | Le righe scritte con `run.log`, l’ultima coppia `(done, total)` e, per ogni punto, i secondi trascorsi dall’inizio. |
| `error` | `None`; se la misura fallisce, contiene `type`, `message`, `file`, `line` (la riga più interna fuori dall’SDK, di solito nel codice del plugin) e `traceback`. |

??? note "Dettagli: gli altri campi di Result"
    `kept` elenca i canali lasciati accesi (si veda [Ruoli](roles.md)), `layout` contiene ciò che ha restituito la
    funzione di layout e `problems` quello che ha trovato `check`. `started` vale `False` quando `check` ha rifiutato
    la misura prima che venisse toccato alcuno strumento.

Gli argomenti di `testing.start` sono questi:

- `params={"points": 9}` cambia i parametri indicati per nome. Un valore che il modulo rifiuterebbe solleva
  `ParameterError` prima che la misura parta; `test_a_parameter_out_of_limits_is_refused` mostra come verificarlo.
- `roles={"smu": (meter, "c")}` collega un ruolo a una coppia formata dall’oggetto e dal nome del canale.
- `limits={...}` imposta `max_voltage`, `max_step` e `step_delay` per questa sola misura.
- `stop_after=5` preme Ferma subito dopo il quinto `run.emit`, e quel punto viene conservato. La misura si conclude
  al punto di controllo successivo con stato `"stopped"`, anche se il quinto `emit` era l’ultima cosa che doveva
  fare; se invece i punti sono meno di cinque, Ferma non viene mai premuto e lo stato è `"done"`. Lo usa
  `test_stop_leaves_the_output_at_zero`.
- `runs=[...]` passa a un’analisi le misure che legge (si veda [Scrivere un’analisi](analysis.md#test)).
- `at_end={"smu": "zero"}` stabilisce in che stato la misura lascia un ruolo, `"zero"` o `"keep"`; per un singolo
  elemento di un elenco si scrive `"sources[1]"`.

L’oggetto restituito ha anche `pause()`, `resume()`, `stop()` e `points`, i punti raccolti finora. `wait(timeout=5)`
restituisce `None` se la misura non è finita entro quel numero di secondi. Una richiesta che il modulo rifiuterebbe
solleva `ParameterError` da `testing.start`, prima che il thread parta.

## Strumenti finti {#fakes}

I ruoli che non compaiono in `roles` vengono collegati automaticamente, ma questo è possibile solo per alcuni tipi:

- I source meter si dividono un unico `testing.SimSourceMeter()` creato apposta: al primo tocca il canale `a` (il
  gate di un transistor), al secondo il `b` (il suo drain). Il canale `c`, con il diodo, si ottiene solo chiedendolo
  esplicitamente, e un terzo source meter viene rifiutato.
- Un argomento `Raw` riceve lo stesso strumento simulato: a `query("*IDN?")` risponde `NanoApp,SimSourceMeter`,
  mentre qualunque altro comando solleva `ValueError`.
- Gli altri tipi vengono rifiutati con un `ParameterError` e vanno collegati a mano con `roles=`.

A un ruolo con un elenco di canali si passa una lista di coppie: `roles={"sources": [(meter, "a"), (meter, "b")]}`.
Un driver scritto apposta viene usato così com’è; `connect` però non viene chiamato, quindi va chiamato prima della
misura (`meter.connect("ADDR")`).

Per vedere come si comporta l’esperimento davanti a un guasto si costruisce uno strumento finto a partire da
`SimSourceMeter`. In `test_a_reading_is_recorded_as_the_meter_gave_it` il suo `measure_current` risponde sempre 1 A, e
così ogni punto contiene quel valore. `meter.history` elenca tutte le coppie `(canale, volt)` richieste
dall’esperimento. Altri dettagli in [Un driver](driver.md#fake).

??? note "Dettagli: SimSourceMeter"
    In `SimSourceMeter(seed=0, noise=1e-9)` lo stesso seed produce lo stesso rumore, e con `noise=0` il rumore
    sparisce. `meter.voltages` riporta la tensione attuale di ogni canale. Il transistor è `meter.FET`, che si può
    sostituire per un singolo strumento.

## Il tempo nei test {#time}

I test girano in tempo reale: `run.sleep` e `step_delay` aspettano davvero, e l’SDK non ha modo di accelerare
l’orologio. Conviene quindi passare valori brevi con `params`, come `params={"settle": 0, "points": 5}`, e non
toccare `step_delay`, a meno che il test non riguardi proprio quello. Nella curva di uscita di
[Ferma, Pausa e tempo](pacing.md#sweep) `settle` vale 0,02 s, e un test che la esegue passa quindi `settle=0`.

`elapsed`, la colonna che NanoApp aggiunge nell’app, non compare in `result.points`, quindi nei test non va
verificata.

## Provare le funzioni del modulo {#form}

Tre funzioni di supporto chiamano le funzioni del [modulo](form.md) e del [layout](layout.md) senza avviare una
misura:

| Chiamata | Restituisce |
|---|---|
| `testing.check(experiment, params=..., roles=..., switches=...)` | I problemi trovati dalla funzione `check` del plugin, nella forma `[{"field", "message"}]`; un elenco vuoto se il modulo è accettabile. |
| `testing.layout(experiment, params=..., roles=..., switches=...)` | Il `Layout` che la funzione `layout` produce per quei parametri, oppure `None`. |
| `testing.confirm(experiment, params=..., roles=..., switches=...)` | Le righe prodotte dalla funzione `confirm`; un elenco vuoto se la funzione non c’è. |

I ruoli si collegano come per `testing.start`, con in più, come terzo elemento, le impostazioni del canale:
`(driver, "a", {"use": "inner"})`. Se una di queste funzioni restituisce qualcosa di inutilizzabile,
`testing.FormError` indica quale, in che file e a che riga.

## Controllare il manifest in CI {#check}

`sync` genera il manifest in `pyproject.toml` dal codice. L’app ne crea uno proprio per i plugin dell’autore, ma un
plugin condiviso con Git, `nanoapp run` e i test leggono quello nella cartella. Due controlli dicono se è aggiornato:

- il test `testing.check_plugin()`, presente in ogni plugin, che fallisce se la parte generata manca o non è
  aggiornata e suggerisce di eseguire `python -m nanoapp_sdk sync`;
- `uv run python -m nanoapp_sdk check`, che non modifica nulla: stampa `the manifest matches the code` ed esce con 0,
  oppure elenca le differenze ed esce con 1.

In CI questi comandi vanno eseguiti nella cartella del plugin, con ogni versione di Python ammessa da
`requires-python` (l’SDK funziona dalla 3.11 in poi):

```sh
uv sync --locked
uv run python -m nanoapp_sdk check
uv run pytest
```

Con `--locked` il comando fallisce se `uv.lock` non è aggiornato: va salvato nel repository aggiornato.

## Il comando dell’SDK {#command}

Il comando è `python -m nanoapp_sdk <verbo>` e si lancia nella cartella del plugin, preceduto da `uv run` quando
l’SDK è installato nell’ambiente del plugin. Se incontra un problema che non può superare, stampa una sola riga che
comincia con `error:`, senza traceback, ed esce con 1.

| Verbo | Che cosa fa |
|---|---|
| `sync` | Riscrive la parte generata di `pyproject.toml` e stampa `pyproject.toml updated` oppure `pyproject.toml is already up to date`. |
| `check` | Non modifica nulla; esce con 0 se il manifest corrisponde al codice, altrimenti con 1, elencando le differenze. |
| `run [entry]` | Esegue un esperimento sul source meter simulato e stampa la tabella dei punti. |

`entry` ha la forma `modulo:oggetto`, oppure è il solo nome dell’oggetto, e si può omettere se il plugin ha un solo
esperimento. `run` accetta queste opzioni:

- `--set NOME=VALORE` cambia un parametro e si può ripetere.
- `--role NOME=CANALE` collega un ruolo di tipo source meter al canale `a`, `b` o `c`. Per un ruolo con un elenco di
  canali si dà un `--role` per ogni canale oppure un elenco separato da virgole, come `--role sources=a,b`. In questo
  modo si collegano solo i ruoli di tipo source meter; quelli non indicati seguono le regole degli
  [strumenti finti](#fakes). Un ruolo o un canale sbagliato produce una sola riga `error:`.
- `--runs CARTELLA ...` esegue un’analisi su misure salvate (ogni cartella contiene `run.json` e `points.csv`), e
  `--field CARTELLA NOME=VALORE`, ripetibile, assegna il campo del campione (`remember="sample"`) per una di quelle
  cartelle.

Ctrl+C equivale a Ferma. Il codice di uscita è 0 se la misura arriva in fondo, 1 se fallisce e 130 se viene fermata.
Questo comando non usa mai il proprio
driver: per eseguire su di esso si usa `nanoapp run` con un file degli strumenti ([Scrivere un driver](driver.md#start)),
oppure si chiama `testing.start` da un test. Per le analisi si veda [Scrivere un’analisi](analysis.md#test).

## Da dove viene l’SDK {#sdk-checkout}

Un plugin nuovo dice in `pyproject.toml` dove `uv` prende l’SDK. La riga la scrive l’app. Con NanoApp installata è
il file dell’SDK della stessa versione:

```toml
[tool.uv.sources]
nanoapp-sdk = { url = "https://github.com/kodai2199/nanoapp/releases/download/<release tag>/nanoapp_sdk-<version>-py3-none-any.whl" }
```

Non serve `git`, non cambia da sé e funziona anche sul computer di un collega.

Una NanoApp più nuova può richiedere un SDK più nuovo. In tal caso la riga del plugin lo dice e mostra le due righe
da mettere: l’intervallo in `dependencies` e la riga sotto `[tool.uv.sources]`. Si incollano, si salva e si preme
**Prepara di nuovo**{.ui}.

Una NanoApp eseguita da una copia del suo repository scrive invece l’SDK di quella copia, come percorso. Una riga
così funziona solo su quel computer:

```toml
nanoapp-sdk = { path = "/home/ada/nanoapp/packages/nanoapp-sdk", editable = true }
```

I plugin ufficiali del repository prendono l’SDK da un percorso relativo, perché vi stanno accanto. Quella riga non
va copiata.
