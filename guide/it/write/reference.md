# Riferimento

!!! abstract "In breve"
    Una mappa breve di ciò che l'autore di un plugin importa da `nanoapp_sdk`, dell'oggetto `run`, delle
    funzioni di collaudo e del comando dell'SDK, ciascuno con il rimando alla pagina che lo spiega. Ogni firma e
    ogni docstring sta nel [riferimento API](api.md) generato.

L'SDK usa solo la libreria standard. La sua versione è `nanoapp_sdk.__version__`.

## I nomi pubblici {#names}

`from nanoapp_sdk import ...` dà questi nomi. `kinds` e `device` sono moduli; `testing` si importa allo stesso
modo ma è un modulo, non un nome di questo elenco.

| Nome | Cos'è |
|---|---|
| `experiment(*, name, columns=None, plots=(), in_name=(), check=None, layout=None, confirm=None, analyses=())` | Decoratore di un esperimento; restituisce la funzione invariata. Prima viene `run`, poi gli strumenti (`gate: kinds.SourceMeter`) e i parametri (`step: float = Param(0.5)`). Si dà `columns` oppure `layout`, non entrambi. Un errore solleva `DeclarationError` al caricamento. Vedi [Il primo esperimento](first-experiment.md). |
| `analysis(*, name, columns=None, plots=(), in_name=(), check=None, layout=None)` | Decoratore di un'analisi: un esperimento i cui ingressi sono misure concluse, con un argomento `Runs(...)`. Vedi [Scrivere un'analisi](analysis.md). |
| `driver(*, name, channels, simulated=False)` | Decoratore della classe di un driver. Vedi [Un driver](driver.md). |
| `Param(default, *, unit, min, max, choices, choice_labels, label, help, group, when, remember, suffixes, max_kb)` | Un campo del modulo, valore predefinito di un argomento; il tipo viene dall'annotazione: `float`, `int`, `bool`, `str` o `File`. Vedi [Il modulo](form.md). |
| `Group(text, folded=False)` | Intestazione per `Param(group=...)`. |
| `File` | Il valore di un parametro file: `name`, `data`, `text`, `size`, `sha256`. Vedi [Un file come parametro](form.md#files). |
| `Role(*, each, at_end, label, help)`, `Roles(*, min=0, max, each, at_end, label, help)` | Opzioni di un argomento strumento, o di una lista di canali. `Settings` è la classe dei campi che un ruolo porta per ogni canale. Vedi [Ruoli](roles.md). |
| `Column(unit, *, label=None)` | Unità ed etichetta di una colonna per `columns=`. Un semplice `"A"` vale `Column("A")`. |
| `Plot(x, y, *, log_x, log_y, by, directions)`, `Map(x, y, z, *, xs, ys, scale, label)` | Un grafico di colonne, una mappa di un valore su due colonne. `Layout(columns, plots=())` è ciò che restituisce una funzione `layout`. Vedi [Layout](layout.md). |
| `Runs(min=1, max=None, **columns)` | Le misure lette da un'analisi e le unità delle colonne richieste. Vedi [Le colonne in ingresso](analysis.md#columns). |
| `device` | Campi pronti ricordati per campione: `channel_length()`, `channel_width()`, `oxide_capacitance()`. |
| `kinds` | Ciò che un esperimento può chiedere a uno strumento; vedi [Tipi](#kinds). |
| `Aborted` | Sollevata al punto di controllo successivo a Ferma. È una `BaseException`: `finally` gira, `except Exception` non la cattura. Non va mai sollevata né catturata. |
| `LimitError`, `ParameterError`, `DeclarationError`, `LayoutError` | Una richiesta oltre un limite di sicurezza; un valore di parametro rifiutato; una dichiarazione (un `TypeError`) o un layout errati, sollevati al caricamento del file. |
| `RoleSpec` | Ciò che `@experiment` legge di un argomento strumento; i test possono leggerlo da `experiment.__nanoapp__.roles`. |

`InputRun` e `Segment`, gli oggetti che riceve un'analisi, non sono esportati: stanno in `nanoapp_sdk.analysis` e
non si costruiscono. Vedi [Una misura](analysis.md#input-run).

Il nome di colonna `elapsed` è riservato: lo aggiunge NanoApp, in secondi dall'inizio della misura, pause
comprese.

## Tipi {#kinds}

`from nanoapp_sdk import kinds`. Un tipo è l'interfaccia tra un esperimento e un driver.

| Nome | Cos'è |
|---|---|
| `kinds.SourceMeter` | Un canale che imposta una tensione e legge tensione e corrente: `set_voltage(volts)`, `measure_voltage()`, `measure_current()`. Limiti: `max_voltage`, `max_step`, `step_delay`. A fine misura il canale torna a 0 V. |
| `kinds.Raw` | Uno strumento intero pilotato con i suoi comandi: `write(command)` e `query(command)`. Non si controlla nulla e non c'è uno stato sicuro; ogni chiamata va nel registro della misura. |
| `kinds.Kind` | La base per costruire un tipo proprio. Vedi [Un tipo proprio](driver.md#own-kind). |
| `kinds.from_data(data)`, `kinds.by_name(name)` | Ricostruiscono un tipo dai dati di `Kind.describe()`; cercano un tipo per nome (`LookupError` elenca quelli noti). Li usano l'app e il worker. |

## L'oggetto run {#run-object}

Il primo argomento di un esperimento. Ogni chiamata è un punto di controllo, dove agiscono Ferma e Pausa; lo è
anche ogni chiamata, con soli valori posizionali, ai metodi di uno strumento.

| Chiamata | Cosa fa |
|---|---|
| `run.emit(**values)` | Registra un punto. I nomi devono essere esattamente le colonne dichiarate (altrimenti `ValueError`); un valore è un numero, un testo o un bool (altrimenti `TypeError`). |
| `run.sweep(start, stop, step)` | I valori da `start` a `stop`, estremi inclusi, come float, in entrambe le direzioni; un passo nullo è rifiutato. Calcolati in decimale, quindi `sweep(0, 0.3, 0.1)` termina a `0.3`; un ultimo passo più corto arriva a `stop`. Riporta l'avanzamento. |
| `run.sleep(seconds)` | Aspetta; Ferma lo interrompe, Pausa ne ferma l'orologio. Mai `time.sleep`. |
| `run.progress(done, total)` | Riporta l'avanzamento quando non si usa `sweep`. |
| `run.log(message)` | Aggiunge una riga al registro della misura. |
| `run.check()` | Un punto di controllo e nient'altro. |

## Collaudo {#testing-module}

`from nanoapp_sdk import testing`. Non servono né l'app né strumenti; [Collaudo](testing.md) spiega ogni voce.

| Nome | Cos'è |
|---|---|
| `testing.run(experiment, *, params, roles, limits, stop_after, at_end, runs)` | Esegue fino alla fine nel thread chiamante e restituisce un `Result`. `runs=[...]` dà a un'analisi le misure in ingresso. |
| `testing.start(experiment, ...)` | Lo stesso in un altro thread; restituisce un oggetto con `pause()`, `resume()`, `stop()`, `wait()`, `points`. |
| `testing.Result` | `state`, `points`, `times`, `log`, `error`, `progress`, `held`, `layout`, `problems`, `started`. |
| `testing.SimSourceMeter(seed=0, noise=1e-9)` | Un source meter simulato a tre canali: un transistor su `a` (gate) e `b` (drain), un diodo su `c`. Si estende per costruire un finto. |
| `testing.check`, `testing.layout`, `testing.confirm` | Chiamano le funzioni del modulo senza una misura; `testing.FormError` quando una restituisce qualcosa di inutilizzabile. |
| `testing.check_plugin(folder=None)` | Il test di una riga presente in ogni plugin: fallisce quando il manifest è superato. |

## Il comando dell'SDK {#command}

`python -m nanoapp_sdk sync | check | run`, nella cartella del plugin. `sync` riscrive la parte generata di
`pyproject.toml`, `check` segnala le differenze (uscita 1), `run [entry]` esegue un esperimento sul source meter
simulato (`--set`, `--role`, `--runs`, `--field`). Dettagli e codici di uscita: [Collaudo](testing.md#command).
