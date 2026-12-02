# Collaudo

Un esperimento si può provare senza l'app, senza Qt e senza uno strumento. Lo chiami da un test, su
un source meter simulato, e guardi i punti che ha dato. Un test dura un secondo e gira sul tuo
portatile, a casa, in treno.

## pytest sul tuo portatile {#pytest}

`pytest` è già nel tuo ambiente: è il gruppo `dev` del `pyproject.toml` del
[tuo primo esperimento](first-experiment.md#folder). Metti un file di nome `test_iv_curve.py` nella
cartella del plugin. `pytest` raccoglie i file il cui nome comincia con `test_` e fa girare ogni
funzione al loro interno il cui nome comincia con `test_`.

```python
--8<-- "plugins/iv-curve/test_iv_curve.py"
```

La funzione di aiuto `sweep` lega il ruolo `smu` al canale `c` del source meter simulato, un diodo,
quindi i test vedono la curva di un diodo; il canale `a`, quello predefinito, darebbe solo rumore.
L'unica cosa nuova è `testing.run`. Fa girare il tuo esperimento dall'inizio alla fine, nel thread
che lo chiama, e restituisce un risultato:

- `state` è `"done"`, `"aborted"` (qualcuno ha premuto Ferma) o `"failed"` (il tuo codice ha
  sollevato un errore).
- `points` è una lista con un dizionario per punto, con le colonne come chiavi.
- `log` è la lista delle righe scritte con `run.log`, `progress` l'ultimo `(done, total)`, `times`
  i secondi di ogni punto dall'inizio della misura.
- `error` è `None` a meno che lo stato sia `"failed"`. Dopo un fallimento ha cinque campi: `type`,
  il nome della classe dell'eccezione; `message`; `file` e `line`, la riga più interna del
  traceback che non fa parte dell'SDK, quindi di solito la tua; e `traceback`, il testo completo. Il
  risultato è l'oggetto che `testing.run` restituisce; la sua classe è `testing.Result`.

Cosa gli puoi dare:

- `params={"points": 9}` cambia i parametri per nome. Un valore che il modulo rifiuterebbe solleva
  `ParameterError` prima che la misura parta: il test `test_a_parameter_out_of_limits_is_refused`
  mostra come aspettarselo.
- `roles={"smu": (meter, "c")}` lega uno strumento a un ruolo: una coppia di un oggetto e un nome
  di canale. Se lo lasci fuori, un ruolo di source meter riceve un nuovo `testing.SimSourceMeter()`,
  canale per canale nell'ordine degli argomenti.
- `limits={...}` imposta limiti di sicurezza solo per questa misura: `max_voltage`, `max_step` e
  `step_delay`.
- `stop_after=5` preme Ferma subito dopo che il quinto `run.emit` ha registrato il suo punto. Quel punto resta.
  L'esperimento finisce al punto di controllo successivo, cioè alla chiamata successiva a `run` o a
  uno strumento, e lo stato è `"aborted"`. Lo è anche quando quel quinto `emit` era l'ultima cosa
  che l'esperimento faceva. Se l'esperimento registra meno di cinque punti, Ferma non viene mai
  premuto e lo stato è `"done"`. `test_stop_leaves_the_output_at_zero` lo usa per
  controllare che un esperimento fermato lasci il canale a 0 V.

I test girano in tempo reale. Sotto `testing.run`, `run.sleep` aspetta davvero, e così `step_delay`
se lo metti in `limits`. L'SDK non ha modo di accelerare l'orologio. Quindi tieni piccole le attese
nei test: passa valori brevi con `params`, per esempio `params={"settle": 0, "points": 5}` o una
`duration` di pochi decimi di secondo, e lascia fuori `step_delay` a meno che il test non riguardi
proprio lui. Il `settle` della curva IV è 0,02 s, quindi la funzione di aiuto dei suoi test passa `settle=0`:
tutto il file dura una frazione di secondo.

In `test_a_reading_over_the_limit_ends_the_sweep` il test si fa un finto suo: una classe costruita
sopra `testing.SimSourceMeter` il cui `measure_current` risponde sempre 1 A, così la prima lettura è
oltre il limite dell'esperimento. Vedi [Un driver](driver.md#fake).

L'ultimo test del file, `test_the_manifest_matches_the_code`, chiama `testing.check_plugin()`. Ogni
plugin porta questo test. Fallisce quando `pyproject.toml` non corrisponde più al tuo codice, per
esempio dopo che hai cambiato un limite e non hai eseguito `sync`. Vedi sotto.

Fai girare i test, nella cartella del plugin:

```sh
uv run pytest
```

```text
.........                                                                [100%]
9 passed in 0.15s
```

Per fermare e mettere in pausa un esperimento da un test, `testing.start` lo fa girare in un altro
thread e ti dà un oggetto di controllo: `handle.pause()`, `handle.resume()`, `handle.stop()`,
`handle.wait()` e `handle.points`. Vedi [il riferimento](reference.md#testing-module).

## check in CI {#check}

Il manifest è generato dal tuo codice, e l'app legge il manifest. Se differiscono, l'app mostra un
modulo che non corrisponde a ciò che fa il codice. Due cose lo scoprono:

- Il test `testing.check_plugin()`, come sopra. Prima di `sync` fallisce, dice che la parte generata
  manca e ti dice di eseguire `python -m nanoapp_sdk sync`.

- Il comando `uv run python -m nanoapp_sdk check`. Non cambia nulla. Stampa
  `the manifest matches the code` ed esce con 0, oppure elenca cosa differisce ed esce con 1.

CI è una macchina che fa girare i tuoi test a ogni modifica, per esempio GitHub Actions. Falle
eseguire questi tre comandi nella cartella del plugin, e falla fallire se uno di loro fallisce:

```sh
uv sync --locked
uv run python -m nanoapp_sdk check
uv run pytest
```

`--locked` fa fallire `uv sync` quando `uv.lock` è vecchio, che è la stessa cosa di cui si
lamenterebbe l'app quando prepara il plugin. Esegui i comandi con ogni Python che prometti in
`requires-python`: l'SDK funziona con la 3.11 e successive, e un plugin che dice `>=3.11` va
provato con la 3.11.
