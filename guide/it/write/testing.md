# Collaudo

!!! abstract "In breve"
    Un esperimento gira in un test senza app, senza Qt e senza strumenti: `testing.run` lega strumenti simulati
    e restituisce i punti. `testing.check`, `testing.layout` e `testing.confirm` provano le funzioni del
    modulo. `python -m nanoapp_sdk sync | check | run` tiene il manifest allineato e prova un esperimento da
    terminale.

## Far girare un esperimento in un test {#pytest}

`pytest` sta nel gruppo `dev` del `pyproject.toml` del [primo esperimento](first-experiment.md#folder).
Il file `test_iv_curve.py` va nella cartella del plugin; `pytest` esegue ogni funzione `test_` di ogni file
`test_`.

```python
--8<-- "plugins/iv-curve/test_iv_curve.py"
```

La funzione di aiuto `sweep` lega il ruolo `smu` al canale `c` del source meter simulato, un diodo, così i test
vedono la curva di un diodo; il canale `a`, predefinito, darebbe solo rumore. `testing.run` esegue l'esperimento
dall'inizio alla fine nel thread chiamante e restituisce un `testing.Result`:

| Campo | Contiene |
|---|---|
| `state` | `"done"`, `"aborted"` (è stato premuto Ferma) o `"failed"` (il codice ha sollevato un errore). |
| `points` | Un dizionario per punto, con le colonne come chiavi. |
| `log`, `progress`, `times` | Le righe di `run.log`, l'ultimo `(done, total)`, i secondi di ogni punto dall'inizio. |
| `error` | `None`, oppure dopo un fallimento `type`, `message`, `file`, `line` (la riga più interna fuori dall'SDK, di solito del plugin) e `traceback`. |

??? note "Dettagli: gli altri campi di Result"
    `held` elenca i canali finiti mantenuti (vedi [Ruoli](roles.md)); `layout` è ciò che ha restituito la funzione
    layout; `problems` ciò che ha trovato `check`; `started` è `False` quando `check` ha rifiutato la misura prima
    di toccare uno strumento.

Argomenti di `testing.run`:

- `params={"points": 9}` cambia i parametri per nome. Un valore che il modulo rifiuterebbe solleva
  `ParameterError` prima dell'avvio; `test_a_parameter_out_of_limits_is_refused` mostra come attenderselo.
- `roles={"smu": (meter, "c")}` lega un ruolo a una coppia oggetto e nome del canale.
- `limits={...}` imposta `max_voltage`, `max_step` e `step_delay` solo per questa misura.
- `stop_after=5` preme Ferma subito dopo il quinto `run.emit`; quel punto resta. La misura termina al punto di
  controllo successivo con stato `"aborted"`, anche se il quinto `emit` era l'ultima cosa. Con meno di cinque
  punti Ferma non viene premuto e lo stato è `"done"`. `test_stop_leaves_the_output_at_zero` lo usa.
- `at_end={"smu": "zero"}` stabilisce come la misura lascia un ruolo, `"zero"` o `"hold"`; per un elemento di una
  lista, `"sources[1]"`.

`testing.start` ha gli stessi argomenti, gira in un altro thread e restituisce un oggetto di controllo:
`pause()`, `resume()`, `stop()`, `wait()` e `points`.

## Finti: strumenti simulati {#fakes}

Un ruolo omesso da `roles` viene legato automaticamente, ma solo per alcuni tipi:

- I source meter condividono un nuovo `testing.SimSourceMeter()`: il primo riceve il canale `a` (il gate di un
  transistor), il successivo `b` (il drain). Il canale `c`, un diodo, solo se richiesto. Un terzo source meter
  viene rifiutato.
- Un argomento `Raw` riceve lo stesso strumento simulato; `query("*IDN?")` risponde `NanoApp,SimSourceMeter`,
  ogni altro comando solleva `ValueError`.
- Ogni altro tipo viene rifiutato con un `ParameterError`: va legato con `roles=`.

Un ruolo a lista vuole una lista di coppie: `roles={"sources": [(meter, "a"), (meter, "b")]}`. Un driver scritto
dall'autore si usa così com'è; `connect` non viene chiamato, quindi va chiamato prima della misura
(`meter.connect("ADDR")`).

Per provare un guasto si costruisce un finto sopra `SimSourceMeter`. In
`test_a_reading_over_the_limit_ends_the_sweep` il suo `measure_current` risponde sempre 1 A, così la prima lettura
supera il limite. `meter.history` elenca ogni `(canale, volt)` richiesto dall'esperimento. Vedi
[Un driver](driver.md#fake).

??? note "Dettagli: SimSourceMeter"
    `SimSourceMeter(seed=0, noise=1e-9)`: lo stesso seed dà lo stesso rumore, `noise=0` lo spegne.
    `meter.voltages` contiene la tensione attuale di ogni canale. Il transistor è `meter.FET`, sostituibile per
    un singolo strumento.

## Il tempo nei test {#time}

I test girano in tempo reale: `run.sleep` e `step_delay` aspettano davvero, e l'SDK non può accelerare
l'orologio. Conviene passare valori brevi con `params`, per esempio `params={"settle": 0, "points": 5}`, e
tralasciare `step_delay` se il test non lo riguarda. Il `settle` della curva IV è 0,02 s, quindi la sua funzione
di aiuto passa `settle=0`.

`elapsed`, la colonna che NanoApp aggiunge nell'app, non compare in `result.points`: nei test non va verificata.

## Provare le funzioni del modulo {#form}

Tre funzioni chiamano senza misura le funzioni del [modulo](form.md) e del [layout](layout.md):

| Chiamata | Restituisce |
|---|---|
| `testing.check(experiment, params=..., roles=...)` | I problemi trovati dal `check`, come `[{"field", "message"}]`; vuoto quando il modulo è accettabile. |
| `testing.layout(experiment, params=..., roles=...)` | Il `Layout` che il `layout` dà per questi valori, oppure `None`. |
| `testing.confirm(experiment, params=..., roles=...)` | Le righe del `confirm`; vuoto se manca. |

I ruoli si legano come in `run`, con le impostazioni di un canale come terzo elemento:
`(driver, "a", {"use": "inner"})`. Quando una funzione restituisce qualcosa di inutilizzabile, `testing.FormError`
nomina la funzione, il file e la riga.

## Verificare il manifest in CI {#check}

L'app legge il manifest, che `sync` genera dal codice. Se divergono, il modulo mostra ciò che il codice non fa
più. Due controlli lo scoprono:

- Il test `testing.check_plugin()`, presente in ogni plugin. Fallisce quando la parte generata manca o è
  superata, e indica di eseguire `python -m nanoapp_sdk sync`.
- `uv run python -m nanoapp_sdk check`: non cambia nulla, stampa `the manifest matches the code` ed esce con 0,
  oppure elenca le differenze ed esce con 1.

In CI si eseguono questi comandi nella cartella del plugin, su ogni Python dichiarato in `requires-python` (l'SDK
gira dalla 3.11 in poi):

```sh
uv sync --locked
uv run python -m nanoapp_sdk check
uv run pytest
```

`--locked` fallisce quando `uv.lock` è superato, come farebbe l'app preparando il plugin.

## Il comando dell'SDK {#command}

`python -m nanoapp_sdk <verbo>`, nella cartella del plugin (con `uv run` davanti quando l'SDK è nell'ambiente del
plugin). Un problema insuperabile stampa una riga che comincia con `error:`, senza traceback, ed esce con 1.

| Verbo | Fa |
|---|---|
| `sync` | Riscrive la parte generata di `pyproject.toml`; stampa `pyproject.toml updated` oppure `pyproject.toml is already up to date`. |
| `check` | Non cambia nulla; esce con 0 se il manifest corrisponde, con 1 e le differenze altrimenti. |
| `run [entry]` | Esegue un esperimento sul source meter simulato e stampa la tabella dei punti. |

`entry` è `modulo:oggetto` o il solo nome dell'oggetto; si omette quando il plugin ha un solo esperimento.
Opzioni di `run`:

- `--set NOME=VALORE` cambia un parametro; si ripete.
- `--role NOME=CANALE` lega un ruolo di source meter al canale `a`, `b` o `c`. Un ruolo a lista vuole un
  `--role` per canale oppure un elenco separato da virgole: `--role sources=a,b`. In questo modo si legano solo
  i ruoli di source meter; i ruoli omessi seguono le regole dei [finti](#fakes). Un ruolo o un canale sbagliato dà
  una riga `error:`.
- `--runs CARTELLA ...` esegue un'analisi su misure salvate (ogni cartella contiene `run.json` e `points.csv`).
  `--field CARTELLA NOME=VALORE` assegna il campo del campione (`remember="sample"`) di una di quelle cartelle;
  si ripete.

Ctrl+C equivale a Ferma. Codice di uscita 0 a misura finita, 1 in caso di fallimento, 130 se fermata. `run` non
usa mai un driver dell'autore: per provarne uno si chiama `testing.run` da un test o da uno script. Analisi:
[Scrivere un'analisi](analysis.md#test).
