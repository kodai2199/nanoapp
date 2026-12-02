# Riferimento

Tutto ciò che un autore importa da `nanoapp_sdk`, poi l'oggetto `run`, gli aiuti per i test e il
comando dell'SDK. In un terminale, `help(nanoapp_sdk.experiment)` e simili mostrano di più, con
esempi che girano.

L'SDK usa solo la libreria standard. La sua versione è `nanoapp_sdk.__version__`.

## Ogni nome pubblico {#names}

`from nanoapp_sdk import ...` ti dà questi nomi. `kinds` è un modulo; vedi [Tipi](#kinds).

| Nome | Cos'è |
|---|---|
| `experiment(*, name, columns, plots=(), in_name=())` | Segna una funzione come esperimento e la restituisce invariata. Il primo argomento deve essere `run`; ogni altro è uno strumento (`gate: kinds.SourceMeter`, senza valore predefinito) o un parametro (`step: float = Param(0.5)`). `columns` associa ogni nome registrato alla sua unità e non deve essere vuoto. `plots` è un elenco di coppie `(x, y)` di colonne, oppure `Plot(...)`. `in_name` elenca i nomi dei parametri i cui valori vanno nel nome della cartella della misura. Un errore solleva `DeclarationError` quando il file è caricato. |
| `driver(*, name, channels, simulated=False)` | Segna una classe come driver di uno strumento e la restituisce invariata. La classe si basa su almeno un tipo e ha `connect(address)`; `identify()`, `disconnect()` e `discover()` sono facoltativi. `channels` è un elenco non vuoto di nomi diversi. `simulated=True` dice all'app che il driver fa solo finta. |
| `Param(default, *, unit=None, min=None, max=None, choices=None, label=None, help=None)` | Un campo del modulo dell'esperimento, scritto come valore predefinito di un argomento. Il tipo viene dall'annotazione: `float`, `int`, `bool` o `str`. `min` e `max` (entrambi inclusi) valgono solo per i numeri; `choices` è un elenco non vuoto a cui il valore deve appartenere. `label` e `help` sono un testo o una tabella per lingua. |
| `Column(unit, *, label=None)` | L'unità di una colonna e, se vuoi, la sua etichetta, per `@experiment(columns=...)`. Scrivere `"A"` al posto di `Column("A")` indica solo l'unità. |
| `Plot(x, y, *, log_x=False, log_y=False)` | Un grafico di una colonna in funzione di un'altra, quando una coppia non può portare le opzioni. Un asse logaritmico disegna il valore assoluto; la colonna su di esso deve contenere numeri. |
| `kinds` | Il modulo dei tipi: ciò che un esperimento può chiedere a uno strumento. |
| `Aborted` | Sollevata al punto di controllo successivo quando è stato premuto Ferma. È una `BaseException`, quindi `except Exception` non la cattura. `finally` gira comunque. Non la sollevi e non la catturi. |
| `LimitError` | Una richiesta supera un limite di sicurezza. Sollevata alla riga che l'ha chiesta, prima che qualcosa sia mandato allo strumento. |
| `DeclarationError` | Un `@experiment`, `@driver`, `Param` o `Column` è scritto male. Sollevata quando il file è caricato; il messaggio nomina il file, l'argomento e cosa scrivere al suo posto. È un `TypeError`. |
| `ParameterError` | Il valore di un parametro viene rifiutato prima che una misura parta. Il messaggio nomina il parametro. È un `ValueError`. |

Le regole di `@experiment`, in breve:

- `run` è il primo argomento.
- `*args` e `**kwargs` non sono ammessi.
- Tre colonne in un grafico vengono rifiutate: le mappe non si disegnano ancora.
- Il nome di colonna `elapsed` è riservato: lo aggiunge NanoApp, in secondi dall'inizio della
  misura, con le pause incluse. È l'unico nome riservato e un grafico non può usarlo.
- Un grafico può nominare solo colonne dichiarate.

## Tipi {#kinds}

`from nanoapp_sdk import kinds`. Un tipo è l'interfaccia tra un esperimento e un driver.

| Nome | Cos'è |
|---|---|
| `kinds.SourceMeter` | Un canale che imposta una tensione e legge tensione e corrente. L'esperimento chiama `set_voltage(volts)`, `measure_voltage()` e `measure_current()`; il driver scrive gli stessi tre con `channel` per primo. Limiti: `max_voltage`, `max_step`, `step_delay`. Alla fine di una misura il canale torna a 0 V. |
| `kinds.Raw` | Uno strumento intero a cui si parla con i suoi comandi: `write(command)` e `query(command)`. Si può legare qualunque driver che abbia questi due metodi. Non viene controllato nulla e non c'è uno stato sicuro; ogni chiamata è scritta nel log della misura. |
| `kinds.Kind` | La base di ogni tipo. Per farne uno nuovo, costruisci una classe sopra di essa con l'attributo `methods` e, se l'app deve conoscerli, `limits`, `limit_units`, `readings` e `setting`. Vedi `help(nanoapp_sdk.kinds.Kind)`. |
| `kinds.by_name(name)` | La classe del tipo di nome `name`. Solleva `LookupError` ed elenca i nomi noti quando non ce n'è nessuna. |

## L'oggetto run {#run-object}

Il primo argomento di un esperimento è `run`. Ogni chiamata qui sotto è un punto di controllo, un
posto dove agiscono Ferma e Pausa.

| Chiamata | Cosa fa |
|---|---|
| `run.emit(**values)` | Registra un punto. I nomi devono essere esattamente le colonne dichiarate: uno mancante o sconosciuto solleva `ValueError`. Un valore deve essere un numero, un testo, `True` o `False`, altrimenti `TypeError`. |
| `run.sweep(start, stop, step)` | Dà i valori da `start` a `stop`, estremi inclusi, come float. In entrambe le direzioni; il segno di `step` è ignorato e zero è rifiutato. I valori sono calcolati in decimale, quindi `sweep(0, 0.3, 0.1)` dà `0.0, 0.1, 0.2, 0.3`. Se i passi non cadono su `stop`, ci arriva un ultimo passo più corto. Riporta l'avanzamento al posto tuo. |
| `run.sleep(seconds)` | Aspetta. Ferma interrompe l'attesa in anticipo; Pausa ne ferma l'orologio. Un valore negativo è rifiutato. Non usare mai `time.sleep` in un esperimento. |
| `run.progress(done, total)` | Riporta l'avanzamento quando non usi `sweep`. |
| `run.log(message)` | Aggiunge una riga al log della misura. |
| `run.check()` | Un punto di controllo e nient'altro. |

Anche un argomento strumento ha i suoi punti di controllo: ogni chiamata ai suoi metodi, solo con
valori posizionali.

## Il modulo testing {#testing-module}

`from nanoapp_sdk import testing`. Non servono né l'app né uno strumento. Vedi [Collaudo](testing.md).

| Nome | Cos'è |
|---|---|
| `testing.run(experiment, *, params=None, roles=None, limits=None, stop_after=None)` | Fa girare un esperimento fino alla fine nel thread che lo chiama e restituisce un `Result`. `params` cambia i parametri per nome; `roles` lega `{"gate": (object, "a")}`; `limits` contiene `max_voltage`, `max_step` e `step_delay` per questa misura; `stop_after=N` preme Ferma dopo N punti. Un ruolo lasciato fuori riceve un source meter simulato, sul canale `a` e poi `b`; il diodo su `c` solo se lo leghi tu, e un terzo source meter viene rifiutato. Un parametro, un legame o un limite rifiutato solleva `ParameterError` prima che giri qualcosa. I driver sono usati come sono: `connect` non viene chiamato al posto tuo. |
| `testing.start(experiment, ...)` | Lo stesso, in un altro thread, e restituisce un oggetto di controllo con `pause(timeout=None)`, `resume()`, `stop()`, `wait(timeout=None)` e `points`. |
| `testing.Result` | Ciò che `run` restituisce: `state` (`"done"`, `"aborted"` o `"failed"`), `points`, `times`, `log`, `error` e `progress`. `error` è `None`, oppure dopo un fallimento un oggetto con `type` (il nome della classe dell'eccezione), `message`, `file` e `line` (la riga più interna fuori dall'SDK, di solito la tua) e `traceback` (il testo completo). |
| `testing.SimSourceMeter(seed=0, noise=1e-9)` | Un source meter a tre canali con due dispositivi simulati, indipendenti tra loro. I canali `a` e `b` sono un transistor: il gate su `a` perde `LEAK` = 1e-12 A per volt; il drain su `b` porta `GAIN` = 1.3e-7 A/V² per il quadrato della tensione di gate sopra `THRESHOLD` = 0.5 V, per `tanh(Vb / 0.5 V)`, e sotto la soglia nulla. Il canale `c` è un diodo verso massa: corrente `IS` · (exp(Vd / (`N` · `VT`)) − 1), con `IS` = 1e-14 A, `N` = 1, `VT` = 0,02585 V e una resistenza in serie `RS` = 50 Ω, così `Vd` + I · `RS` è la tensione che imposti. Dà circa −`IS` in inversa, si accende ripido da circa 0,5 V e arriva a un milliampere vicino a 0,7 V, e si piega in una retta di pendenza 1 / `RS` ad alta corrente. Ogni lettura di corrente ha un rumore gaussiano di 1 nA (`noise`). Stesso seme, stesso rumore; `noise=0` lo spegne. `voltages` e `history` dicono cosa gli è stato chiesto. Costruisci sopra di esso per fare un finto. |
| `testing.check_plugin(folder=None)` | Il test di una riga che ogni plugin porta: fallisce se `check` trova qualcosa. |

## Il comando dell'SDK {#command}

`python -m nanoapp_sdk <verbo>`, nella cartella del plugin (con `uv run` davanti quando l'SDK è
nell'ambiente del plugin). Quando non riesce a fare il suo lavoro (un'opzione sbagliata, un manifest
che non sa leggere, un parametro rifiutato) stampa una riga che comincia con `error:`, nessun
traceback, ed esce con 1.

| Verbo | Cosa fa |
|---|---|
| `sync` | Riscrive la parte generata di `pyproject.toml` a partire dal tuo codice. Stampa `pyproject.toml updated`, oppure `pyproject.toml is already up to date`. |
| `check` | Non cambia nulla. Stampa `the manifest matches the code` ed esce con 0, oppure elenca cosa differisce ed esce con 1. |
| `run [entry] [--set NAME=VALUE ...] [--role NAME=CHANNEL ...]` | Fa girare un esperimento sul source meter simulato dell'SDK e stampa la tabella dei punti. `entry` è `modulo:oggetto` o solo il nome dell'oggetto; si può omettere quando il plugin ha un solo esperimento. `--set` cambia un parametro e si può ripetere. `--role` lega un ruolo di source meter a un canale del source meter simulato (`a`, `b` o `c`) e si può ripetere; i ruoli lasciati fuori ricevono i canali `a` e poi `b`, e `c` solo se lo leghi con `--role`. Un ruolo o un canale sbagliato è una riga `error:` e uscita 1. Ctrl+C è Ferma. Esce con 0 se finisce, 1 se fallisce, 130 se viene fermato. |

`run` non usa mai un tuo driver. Per provare un esperimento con un driver, scrivi un test o un breve
script con `testing.run`.
