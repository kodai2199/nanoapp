# Riferimento rapido

!!! abstract "In breve"
    Una mappa sintetica di quello che serve a chi scrive un plugin: i nomi da importare da `nanoapp_sdk`, l’oggetto
    `run`, le funzioni per i test e il comando dell’SDK, ognuno con il rimando alla pagina che lo spiega. Firme e
    docstring complete si trovano nel [riferimento delle API](api.md), generato automaticamente.

L’SDK usa soltanto la libreria standard, e il suo numero di versione si legge in `nanoapp_sdk.__version__`.

## I nomi pubblici {#names}

Con `from nanoapp_sdk import ...` si importano i nomi della tabella; `kinds` e `device` sono moduli. Anche `testing`
si importa allo stesso modo, ma è un modulo e non fa parte di questo elenco.

| Nome | Che cos’è |
|---|---|
| `experiment(*, name, columns=None, plots=(), in_name=(), check=None, layout=None, confirm=None, plan=None, drawing=None, analyses=())` | Il decoratore di un esperimento, scritto come funzione o come classe `class X(Experiment)`, che lo restituisce così com’è. Il primo argomento è `run`, seguito dagli strumenti (`gate: kinds.SourceMeter`) e dai parametri (`step: float = Param(0.5)`). Si indica `columns` oppure `layout`, mai entrambi. `plan=` è una funzione del modulo che restituisce i livelli a cui è portato ogni strumento, `{"gate": [0, 0.5, 1]}`, oppure `{"levels": {...}, "seconds": 90}` per aggiungere la durata: la pagina li disegna prima della misura. `drawing=` disegna un piccolo schema accanto ai campi che non stanno sotto alcuna intestazione ([Un piccolo disegno](form.md#drawings)). In una classe le funzioni del modulo sono metodi, non argomenti. Un errore nella dichiarazione solleva `DeclarationError` già al caricamento. Si veda [Il primo esperimento](first-experiment.md) e [Esperimenti come classi](classes.md). |
| `analysis(*, name, columns=None, plots=(), in_name=(), check=None, layout=None)` | Il decoratore di un’analisi, scritta come funzione o come classe `class X(Analysis)`, cioè di un esperimento che riceve in ingresso misure concluse: uno dei suoi argomenti è `Inputs(...)` oppure `Input(...)`. Si veda [Scrivere un’analisi](analysis.md). |
| `driver(*, name, channels, simulated=False, switches=None)` | Il decoratore della classe di un driver di strumento. `switches={nome: Switch(...)}` aggiunge opzioni sì/no (al massimo 4) alla scheda di ogni canale. Si veda [Scrivere un driver](driver.md) e [Interruttori](driver.md#switches). |
| `Param(default, *, unit, min, max, choices, choice_labels, label, help, heading, when, remember, suffixes, max_kb)` (con `slider` e `step` dopo `max`) | Un campo del modulo, usato come valore predefinito di un argomento o come valore di un attributo di classe. Il tipo lo stabilisce l’annotazione: `float`, `int`, `bool` (un interruttore), `str`, `File`, oppure `list[str]`, `list[int]`, `list[float]` (una scelta multipla, con `choices`). `slider=True` o `"log"` aggiunge un cursore, `step=` le frecce. Si veda [Il modulo](form.md). |
| `Heading(text, members=None, folded=False, drawing=None, from_file=None)` | Un’intestazione: si passa a `Param(heading=...)` oppure, in una classe, elenca in `members` i propri parametri. `drawing=fn` mette un piccolo disegno accanto ai suoi campi. `from_file=("file", fn)` riempie gli altri campi dal file scelto ([Riempire i campi dal file](form.md#from-file)). Si veda [Intestazioni, in due modi](classes.md#headings). |
| `Line(*members)` | Tra i `members` di un’intestazione: campi che restano su una sola riga. |
| `Experiment`, `Analysis` | Le classi base di un esperimento o di un’analisi scritti come classe: `measure(self, run)` o `analyse(self, run, ...)`, con le funzioni del modulo come metodi. Si veda [Esperimenti come classi](classes.md). |
| `Params(mapping)` | In una classe: un parametro per ogni voce di un dizionario di `Param`, nel suo ordine; la chiave è il nome. Si veda [Campi creati con un ciclo](classes.md#loop). |
| `Settings` | La base delle impostazioni di un ruolo e di un blocco di campi: `Blocco.under(heading, prefix=None)` mette i suoi campi in una classe, sotto un’intestazione. Si veda [Un blocco di campi](classes.md#block). |
| `Path(levels, dashed=False)`, `drawn(heading)` | Una linea di un piccolo disegno, e il decoratore che fa di un metodo della classe il disegno accanto a un’intestazione. Si veda [Un piccolo disegno](form.md#drawings). |
| `File` | Il valore di un parametro di tipo file, con `name`, `data`, `text`, `size` e `sha256`. Si veda [Un file come parametro](form.md#files). |
| `Role(*, each, at_end, label, help)`, `Roles(*, min=0, max, each, at_end, label, help)` | Le opzioni di un argomento strumento oppure di un elenco di canali. `Settings` è la classe dei campi che un ruolo ha per ciascun canale. Si veda [Ruoli](roles.md). |
| `Column(unit, *, label=None)` | Unità ed etichetta di una colonna, da usare in `columns=`. Una semplice stringa come `"A"` equivale a `Column("A")`. |
| `Plot(x, y, *, log_x, log_y, by, directions, leg, y2, last, title, x_title, y_title, y2_title, x_range, y_range, y2_range, style, colors, lines, start)`, `Map(x, y, z, *, xs, ys, scale, label, leg)`, `Ref(*, x, y, label)` | Un grafico tra colonne, una linea di riferimento su di esso e una mappa di un valore in funzione di due colonne. Ogni opzione è spiegata in [I grafici](plots.md). Una funzione `layout` restituisce un `Layout(columns, plots=())` ([Colonne e grafici dai parametri](layout.md)). |
| `FromFile(choices=None, value=None, shown=True)` | Ciò che un `from_file` dice di un campo: le scelte, il valore che il file suggerisce, se il campo è visibile. Si veda [Riempire i campi dal file](form.md#from-file). |
| `Switch(label, help=None, default=False)` | Un’opzione sì/no del canale di un driver, letta come `self.switches[canale][nome]`. Si veda [Interruttori](driver.md#switches). |
| `Inputs(min=1, max=None, **columns)` | Le misure lette da un’analisi, con le unità delle colonne di cui ha bisogno. Si veda [Le colonne in ingresso](analysis.md#columns). |
| `Input(**columns)` | L’unica misura letta da un’analisi: l’argomento riceve quella misura, un `InputRun`, non una lista. Due misure date vengono rifiutate. |
| `device` | Campi già pronti, ricordati per campione: `channel_length()`, `channel_width()`, `oxide_capacitance()`. |
| `kinds` | Quello che un esperimento può chiedere a uno strumento, descritto in [Tipi](#kinds). |
| `Aborted` | Viene sollevata al primo punto di controllo dopo Ferma. Essendo una `BaseException`, i blocchi `finally` vengono eseguiti, ma `except Exception` non la intercetta. Non va mai sollevata né intercettata. |
| `OutputOff` | Sollevata da un driver, `raise OutputOff(canale)`, quando un’uscita si è spenta: la misura fallisce nominando il ruolo e tutti i canali vengono portati a zero. Si veda [Interruttori](driver.md#switches). |
| `LimitError`, `ParameterError`, `DeclarationError` | Nell’ordine: una richiesta che supera un limite di sicurezza, un valore di parametro rifiutato, una dichiarazione sbagliata (è un `TypeError`) e un layout sbagliato; questi ultimi due vengono sollevati quando si carica il file. |
| `InputRun` | Ciò che un’analisi riceve per ogni misura in ingresso; non lo si costruisce mai. Vedi [Leggere una misura](analysis.md#input-run). |

`Segment`, l’oggetto che restituisce `InputRun.segments`, non è esportato: si trova in `nanoapp_sdk.declare.analysis` e
non c’è mai bisogno di costruirlo.

Il nome di colonna `elapsed` è riservato: NanoApp aggiunge da sé questa colonna, con i secondi trascorsi dall’inizio
della misura, pause comprese.

## Tipi {#kinds}

I tipi si importano con `from nanoapp_sdk import kinds`. Un tipo fa da interfaccia tra un esperimento e un driver.

| Nome | Che cos’è |
|---|---|
| `kinds.SourceMeter` | Un canale che imposta una tensione e misura tensione e corrente: `set_voltage(volts)`, `measure_voltage()`, `measure_current()`. I suoi limiti sono `max_voltage`, `max_step`, `step_delay`, `current_limit` e, facoltativo, `max_edge`. `jump(volts)` è un solo comando entro `max_edge`, mai un cammino; `check_level(volts)` rifiuta un livello che il canale non può dare ([Salti diretti](pacing.md#edges)). A fine misura il canale torna a 0 V. |
| `kinds.Raw` | Un intero strumento, pilotato con i suoi comandi: `write(command)` e `query(command)`. Non c’è alcun controllo né uno stato sicuro, e ogni chiamata finisce nel registro della misura. |
| `kinds.TemperatureController` | Un canale che imposta una temperatura e la rilegge: `set_temperature(kelvin)`, `read_temperature()`, `read_setpoint()`. Limiti: `max_temperature` (K), `max_rate` (K/min). A fine misura il controllore resta dov’è. |
| `kinds.Kind` | La base da cui costruire un tipo nuovo. Si veda [Dichiarare un tipo nuovo](driver.md#own-kind). `Kind.walker(link)` restituisce `walk(start, target, send)`: i passi propri dell’impostazione, entro i limiti del collegamento e con un punto di controllo a ogni passo, per un driver che deve spostare l’impostazione nel mezzo di una chiamata; è il tipo a consegnarla al driver. |
| `kinds.from_data(data)`, `kinds.by_name(name)` | Il primo ricostruisce un tipo dai dati di `Kind.describe()`, il secondo cerca un tipo per nome (se non lo trova, il `LookupError` elenca quelli noti). Li usano l’app e il worker. |

## L’oggetto run {#run-object}

È il primo argomento di ogni esperimento. Ogni sua chiamata è un punto di controllo, cioè un punto in cui Ferma e
Pausa hanno effetto; lo stesso vale per ogni chiamata a un metodo di uno strumento fatta con soli argomenti
posizionali.

| Chiamata | Che cosa fa |
|---|---|
| `run.emit(**values)` | Registra un punto. I nomi devono coincidere esattamente con le colonne dichiarate (altrimenti `ValueError`) e ogni valore dev’essere un numero, un testo o un bool (altrimenti `TypeError`). |
| `run.sweep(start, stop, step)` | Restituisce come float i valori da `start` a `stop`, estremi compresi, sia in salita sia in discesa; un passo nullo viene rifiutato. Il calcolo è fatto in decimale, per cui `sweep(0, 0.3, 0.1)` termina a `0.3`, e se l’ultimo passo è più corto arriva comunque a `stop`. Aggiorna anche l’avanzamento. |
| `run.sleep(seconds)` | Attende; Ferma interrompe l’attesa, mentre Pausa ne sospende il conteggio. `time.sleep` non va mai usato. |
| `run.progress(done, total)` | Comunica l’avanzamento quando non si usa `sweep`. |
| `run.log(message)` | Aggiunge una riga al registro della misura. |
| `run.check()` | Un punto di controllo, senza fare altro. |

## Test {#testing-module}

Il modulo si importa con `from nanoapp_sdk import testing` e non richiede né l’app né strumenti; ogni voce è
spiegata in [Test](testing.md).

| Nome | Che cos’è |
|---|---|
| `testing.start(experiment, *, params, roles, limits, stop_after, at_end, runs)` | Esegue la misura in un altro thread e restituisce un oggetto con `wait(timeout=None)`, che dà il `Result` (`None` se non è finita in tempo), `pause()`, `resume()`, `stop()` e `points`. A un’analisi si passano le misure in ingresso con `runs=[...]`. |
| `testing.Result` | Ha i campi `state`, `points`, `times`, `log`, `error`, `progress`, `kept`, `layout`, `problems`, `started`. |
| `testing.SimSourceMeter(seed=0, noise=1e-9)` | Un source meter simulato a tre canali: un transistor su `a` (gate) e `b` (drain), un diodo su `c`. È la base da cui partire per costruire uno strumento finto. |
| `testing.SimCryostat(seed=0, noise=0.01, time_constant=5.0)` | Un controllore di temperatura simulato a un canale: `sample` parte da 300 K e segue il valore impostato con un ritardo di `time_constant` secondi. Si passa in `roles=`, oppure ci si basa su di esso per fare un finto. |
| `testing.check`, `testing.layout`, `testing.confirm`, `testing.plan` | Chiamano le funzioni del modulo senza avviare una misura; se una di queste restituisce qualcosa di inutilizzabile, viene sollevato `testing.FormError`. |
| `testing.check_plugin(folder=None)` | Il test di una riga che ogni plugin contiene: fallisce se il manifest non è aggiornato. |

## Il comando dell’SDK {#command}

Il comando `python -m nanoapp_sdk sync | check | run` si lancia nella cartella del plugin. `sync` riscrive la parte
generata di `pyproject.toml`, `check` segnala le differenze (ed esce con 1), mentre `run [entry]` esegue un
esperimento sul source meter simulato (con le opzioni `--set`, `--role`, `--runs`, `--field`). Dettagli e codici di
uscita sono in [Test](testing.md#command).
