# Riferimento

Tutto ciò che un autore importa da `nanoapp_sdk`, poi l'oggetto `run`, gli aiuti per i test e il
comando dell'SDK. In un terminale, `help(nanoapp_sdk.experiment)` e simili mostrano di più, con
esempi che girano.

L'SDK usa solo la libreria standard. La sua versione è `nanoapp_sdk.__version__`.

## Ogni nome pubblico {#names}

`from nanoapp_sdk import ...` ti dà questi nomi. `kinds` è un modulo; vedi [Tipi](#kinds).

| Nome | Cos'è |
|---|---|
| `experiment(*, name, columns=None, plots=(), in_name=(), check=None, layout=None, confirm=None, analyses=())` | Segna una funzione come esperimento e la restituisce com'è. Il primo argomento deve essere `run`; ogni altro è uno strumento (`gate: kinds.SourceMeter`, senza valore predefinito; facoltativo con `| None = None`; un elenco con `list[X] = Roles(...)`) o un parametro (`step: float = Param(0.5)`). Dai `columns`, una mappa dal nome registrato all'unità, oppure `layout`, mai tutti e due. `plots` elenca coppie `(x, y)` di colonne, oppure `Plot(...)` e `Map(...)`. `check`, `layout` e `confirm` sono funzioni del modulo: vedi [Il modulo](form.md) e [Colonne e grafici dai parametri](layout.md). `in_name` elenca i parametri che vanno nel nome della cartella della misura. Un errore solleva `DeclarationError` quando il file viene caricato. `analyses` elenca i nomi delle analisi che l'esperimento suggerisce: l'app le offre per prime sotto **Suggerite**{.ui} per le sue misure. |
| `driver(*, name, channels, simulated=False)` | Segna una classe come driver di uno strumento e la restituisce com'è. La classe è costruita su almeno un tipo e ha `connect(address)`; `identify()`, `disconnect()` e `discover()` sono facoltativi. `channels` è un elenco non vuoto di nomi (ogni canale fa tutti i tipi della classe) oppure una mappa dal nome di ogni canale ai tipi che fa. `simulated=True` dice all'app che il driver finge soltanto. Vedi [Un driver](driver.md#channel-kinds). |
| `Param(default, *, unit=None, min=None, max=None, choices=None, choice_labels=None, label=None, help=None, group=None, when=None, remember=None, suffixes=None, max_kb=None)` | Un campo del modulo dell'esperimento, scritto come valore predefinito di un argomento. Il tipo viene dall'annotazione: `float`, `int`, `bool`, `str` o `File`. `min` e `max` (inclusi) valgono solo per i numeri; `choices` è un elenco non vuoto a cui il valore deve appartenere, e `choice_labels` associa a una scelta il testo che il modulo mostra. `label` e `help` sono un testo o una tabella per lingua. `group` mette il campo sotto un titolo, `when=(altro, valore)` lo mostra solo quando `altro` ha quel valore ([Il modulo](form.md)). `suffixes` e `max_kb` sono per un `File`. `remember="sample"` (un campo di analisi) conserva il valore per ogni utente e campione e lo riempie la volta dopo; vedi [Scrivere un'analisi](analysis.md#sample). |
| `Column(unit, *, label=None)` | L'unità di una colonna e, se vuoi, la sua etichetta, per `@experiment(columns=...)`. Scrivere `"A"` al posto di `Column("A")` indica solo l'unità. |
| `File` | Il valore di un parametro file: `name`, `data` (i byte), `text` (UTF-8), `size` e `sha256`. Si scrive `voltages: File = Param(suffixes=(".csv",), max_kb=512)`. Vedi [Un file come parametro](form.md#files). |
| `Group(text, folded=False)` | Un titolo per `Param(group=...)`, che parte chiuso con `folded=True`. Vedi [Gruppi](form.md#groups). |
| `Settings` | Una classe di campi `Param` che un ruolo porta con sé, un insieme per ogni canale scelto. Passala come `each=` di `Role` o `Roles`; leggila come `source.settings.start`. Vedi [Impostazioni per ogni canale](roles.md#settings). |
| `Role(*, each=None, at_end=None, label=None, help=None)` | Le opzioni di un argomento strumento, scritte come suo valore predefinito: `gate: kinds.SourceMeter = Role(at_end=("hold", "zero"))`. Vedi [Ruoli e relative impostazioni](roles.md). |
| `Roles(min=0, max=None, each=None, at_end=None, label=None, help=None)` | Lo stesso per un elenco di canali, con il minimo e il massimo che la misura può scegliere. La funzione riceve un elenco, nell'ordine di scelta. Vedi [Un elenco di canali](roles.md#lists). |
| `RoleSpec` | Ciò che `@experiment` legge di un argomento strumento: `name`, `kind`, `shape` (`"one"`, `"optional"` o `"list"`), `min`, `max`, `settings`, `at_end`. Non lo scrivi; i test possono leggerlo da `experiment.__nanoapp__.roles`. |
| `Layout(columns, plots=())` | Ciò che restituisce una funzione `layout(form)`. `check()` applica le regole del decoratore. Vedi [Una funzione layout](layout.md#layout). |
| `LayoutError` | Un layout che nomina una colonna sconosciuta o rompe le regole di un grafico. È un `DeclarationError`; la misura viene rifiutata prima di partire. |
| `Plot(x, y, *, log_x=False, log_y=False, by=None, directions=False)` | Un grafico di una colonna in funzione di un'altra. `y` può essere un elenco di colonne: più curve in un grafico, con una legenda. `by=colonna` disegna una curva di `y` per ogni valore di quella colonna, fino a 24, poi **Altri**. Un asse logaritmico disegna il valore assoluto; una colonna su di esso deve contenere numeri. Vedi [Più curve](layout.md#curves) e [Famiglie](layout.md#families). `directions=True` disegna la curva tagliata dove `x` inverte il verso: andata a tratto pieno, ritorno tratteggiato, ogni ciclo in una sfumatura. Vedi [Scrivere un'analisi](analysis.md#rows). |
| `Map(x, y, z, *, xs=None, ys=None, scale="linear", label=None)` | Una mappa: il valore `z` come cella colorata in ogni `(x, y)`. Una cella resta vuota finché non arriva il suo punto, in qualsiasi ordine. `scale` è `"linear"`, `"log"` o `"symmetric"`. Vedi [Una mappa](layout.md#maps). |
| `analysis(*, name, columns=None, plots=(), in_name=(), check=None, layout=None)` | Segna una funzione come analisi e la restituisce invariata: un esperimento i cui ingressi sono misure finite. Il primo argomento deve essere `run`; esattamente un altro ha un valore predefinito `Runs(...)`; gli altri sono `Param`. Un argomento strumento viene rifiutato. Il risultato di un'esecuzione è una misura. Con più campioni la funzione viene chiamata una volta per ogni insieme di misure in ingresso i cui campi `remember="sample"` hanno gli stessi valori, con quei valori come argomenti, e righe, grafici e registro di tutte le chiamate vanno nell'unico risultato; con un solo campione viene chiamata una volta, e un insieme fuori da `Runs(min, max)` fa fallire l'analisi prima di ogni chiamata, nominando il campione. (Nel protocollo tra app e worker, ogni ingresso di `start` porta `"fields"`, i valori dei suoi campi del campione.) Vedi [Scrivere un'analisi](analysis.md). |
| `Runs(min=1, max=None, **columns)` | Le misure che un'analisi legge. Ogni parola chiave è il nome di una colonna e il suo valore l'unità che deve misurare (`"V"`, `""` per nessuna), oppure `(unità, None)` per una colonna facoltativa. `min` e `max` limitano il numero di misure. Vedi [Le colonne in ingresso](analysis.md#columns). |
| `InputRun` | Una misura in ingresso, come la riceve l'analisi; non la costruisci tu. `r["vg"]` (numeri, unità SI), `r.has(nome)`, `r.name`, `r.id`, `r.sample`, `r.parameters`, `r.units`, `r.value(grandezza)` (l'unico valore di una grandezza: colonna costante, altrimenti parametro, altrimenti `None`), `len(r)` e `r.segments(colonna)`. Vedi [Una misura](analysis.md#input-run). |
| `Segment` | Un verso di sweep di una misura, da `r.segments(colonna)`: `direction` (`"forward"` o `"backward"`), `cycle` (da 1), `seg[colonna]`, `has(colonna)`, `start`, `stop` (escluso) e `len(seg)`. Vedi [Sweep di andata e ritorno](analysis.md#segments). |
| `device` | Modulo di campi pronti ricordati per campione: `device.channel_length()`, `device.channel_width()` (metri) e `device.oxide_capacitance()` (F/m²). Ognuno è un `Param` facoltativo; l'argomento deve avere lo stesso nome del campo. |
| `kinds` | Il modulo dei tipi: ciò che un esperimento può chiedere a uno strumento. |
| `Aborted` | Sollevata al punto di controllo successivo quando è stato premuto Ferma. È una `BaseException`, quindi `except Exception` non la cattura. `finally` gira comunque. Non la sollevi e non la catturi. |
| `LimitError` | Una richiesta supera un limite di sicurezza. Sollevata alla riga che l'ha chiesta, prima che qualcosa sia mandato allo strumento. |
| `DeclarationError` | Un `@experiment`, `@driver`, `Param` o `Column` è scritto male. Sollevata quando il file è caricato; il messaggio nomina il file, l'argomento e cosa scrivere al suo posto. È un `TypeError`. |
| `ParameterError` | Il valore di un parametro viene rifiutato prima che una misura parta. Il messaggio nomina il parametro. È un `ValueError`. |

Le regole di `@experiment`, in breve:

- `run` è il primo argomento.
- `*args` e `**kwargs` non sono ammessi.
- Tre colonne in un grafico vengono rifiutate: scrivi `Map(x, y, z)` per una mappa.
- Un ruolo è un canale, `X | None = None` (facoltativo) o `list[X] = Roles(...)`; `Role(...)` e `Roles(...)` ne portano le opzioni.
- Dai `columns` oppure `layout`, non tutti e due; con `layout` lascia fuori `plots` e mettili nel `Layout`.
- Un `Group` deve essere d'accordo su `folded` in ogni campo che lo nomina; un `when` deve nominare un altro campo dello stesso modulo.
- Il nome di colonna `elapsed` è riservato: lo aggiunge NanoApp, in secondi dall'inizio della
  misura, con le pause incluse. È l'unico nome riservato e un grafico non può usarlo.
- Un grafico può nominare solo colonne dichiarate.

## Tipi {#kinds}

`from nanoapp_sdk import kinds`. Un tipo è l'interfaccia tra un esperimento e un driver.

| Nome | Cos'è |
|---|---|
| `kinds.SourceMeter` | Un canale che imposta una tensione e legge tensione e corrente. L'esperimento chiama `set_voltage(volts)`, `measure_voltage()` e `measure_current()`; il driver scrive gli stessi tre con `channel` per primo. Limiti: `max_voltage`, `max_step`, `step_delay`. Alla fine di una misura il canale torna a 0 V. |
| `kinds.Raw` | Uno strumento intero a cui si parla con i suoi comandi: `write(command)` e `query(command)`. Si può legare qualunque driver che abbia questi due metodi. Non viene controllato nulla e non c'è uno stato sicuro; ogni chiamata è scritta nel log della misura. |
| `kinds.Kind` | La base di ogni tipo. Per farne uno nuovo, costruisci una classe sopra di essa con `methods` e, se l'app deve conoscerli, `label`, `field_labels`, `limits`, `limit_units`, `readings`, `setting`, `level`, `bound`, `zero`, `safe` e `at_end`. Vedi [Un tipo tutto tuo](driver.md#own-kind) e `help(nanoapp_sdk.kinds.Kind)`. |
| `kinds.from_data(data)` | Costruisce una classe di tipo dai dati semplici che dà `Kind.describe()`, oppure solleva `ValueError`. L'app e il worker la usano per ricostruire un tipo dichiarato da un altro plugin; di rado la chiami tu. |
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
| `testing.run(experiment, *, params=None, roles=None, limits=None, stop_after=None, at_end=None, runs=None)` | Fa girare un esperimento fino alla fine nel thread che lo chiama e restituisce un `Result`. `params` cambia i parametri per nome; `roles` lega `{"gate": (object, "a")}`; `limits` contiene `max_voltage`, `max_step` e `step_delay` per questa misura; `stop_after=N` preme Ferma dopo N punti. Un ruolo lasciato fuori riceve un source meter simulato, sul canale `a` e poi `b`; il diodo su `c` solo se lo leghi tu, e un terzo source meter viene rifiutato. Un parametro, un legame o un limite rifiutato solleva `ParameterError` prima che giri qualcosa. I driver sono usati come sono: `connect` non viene chiamato al posto tuo. | `at_end` lega un ruolo (o una voce di un elenco, `"sources[1]"`) a `"zero"` o `"hold"`: come la misura lo lascia. Prima gira `check`: i suoi problemi fanno fallire la misura prima che si tocchi uno strumento. Per un `@analysis`, `runs=[...]` dà le misure in ingresso: dizionari con `columns` (e `name`, `parameters`, `sample`) o risultati di prove precedenti; `params` cambia i suoi parametri. Vedi [Scrivere un'analisi](analysis.md#test).
| `testing.start(experiment, ...)` | Lo stesso, in un altro thread, e restituisce un oggetto di controllo con `pause(timeout=None)`, `resume()`, `stop()`, `wait(timeout=None)` e `points`. |
| `testing.Result` | Ciò che `run` restituisce: `state` (`"done"`, `"aborted"` o `"failed"`), `points`, `times`, `log`, `error`, `progress`, `held` (i canali finiti mantenuti), `layout` (ciò che ha restituito il layout), `problems` (ciò che ha trovato `check`) e `started` (False quando `check` ha rifiutato la misura). `error` è `None`, oppure dopo un fallimento un oggetto con `type` (il nome della classe dell'eccezione), `message`, `file` e `line` (la riga più interna fuori dall'SDK, di solito la tua) e `traceback` (il testo completo). |
| `testing.SimSourceMeter(seed=0, noise=1e-9)` | Un source meter a tre canali con due dispositivi simulati, indipendenti tra loro. I canali `a` e `b` sono un transistor con valori noti, `meter.FET`, un `nanoapp_sdk._simfet.FetModel()` che `meter.FET = FetModel(...)` sostituisce per un solo strumento; `a` è il suo gate e `b` il suo drain. Sopra la soglia la corrente di drain segue una legge quadratica, `k` · (VG − Vth)² / 2 con `k` = `mobility` · `cox` · W / L, scalata per 2 · VDS / Vov − (VDS / Vov)² finché VDS è sotto il sovrapilotaggio Vov = VG − Vth; sotto la soglia è un esponenziale, `ss` volt per decade, raccordato alla legge quadratica dove hanno lo stesso valore e la stessa pendenza; sotto entrambe c'è un fondo `i_off`. La soglia dipende dal verso dello sweep del gate (isteresi): `vth_forward` mentre VG sale, `vth_backward` mentre scende. `polarity=-1` specchia tutto in un tipo p. Il gate perde `gate_leak` per volt. Valori predefiniti: `vth_forward` 2,5 V, `vth_backward` 4 V, `ss` 0,45 V/decade, `mobility` 0,8 cm²/Vs, `length` 10 µm, `width` 1000 µm, `cox` 11,5 nF/cm², `i_off` 1e-11 A, `gate_leak` 1e-11 A/V. Il canale `c` è un diodo verso massa: corrente `IS` · (exp(Vd / (`N` · `VT`)) − 1), con `IS` = 1e-14 A, `N` = 1, `VT` = 0,02585 V e una resistenza in serie `RS` = 50 Ω, così `Vd` + I · `RS` è la tensione che imposti. Dà circa −`IS` in inversa, si accende ripido da circa 0,5 V e arriva a un milliampere vicino a 0,7 V, e si piega in una retta di pendenza 1 / `RS` ad alta corrente. Ogni lettura ha un rumore: le correnti del transistor uno relativo, `FET.noise` = 1 %, quella del diodo uno gaussiano assoluto di `noise` (1 nA); stesso seme, stesso rumore, e `noise=0` li spegne entrambi. `voltages` e `history` dicono cosa gli è stato chiesto. Costruisci sopra di esso per fare un finto. |
| `testing.check(experiment, *, params=None, roles=None)` | I problemi che trova il `check` dell'esperimento, come `[{"field", "message"}]`; vuoto quando il modulo è accettabile. I ruoli si legano come per `run`, con le impostazioni come terzo elemento: `(driver, channel, {"use": "inner"})`. Vedi [Un controllo tuo](form.md#check). |
| `testing.layout(experiment, *, params=None, roles=None)` | Il `Layout` che il `layout` dell'esperimento dà per questi valori, oppure `None`. Vedi [Una funzione layout](layout.md#layout). |
| `testing.confirm(experiment, *, params=None, roles=None)` | Le righe del `confirm` dell'esperimento: testi o tabelle per lingua; vuoto senza `confirm`. Vedi [Prima di questa misura](form.md#confirm). |
| `testing.FormError` | Sollevato quando il tuo `check`, `layout` o `confirm` restituisce qualcosa di inutilizzabile. Il messaggio nomina la funzione, il suo file e la riga. |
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
| `run [entry] [--set NAME=VALUE ...] [--role NAME=CHANNEL ...] [--runs FOLDER ...]` | Fa girare un esperimento sul source meter simulato dell'SDK e stampa la tabella dei punti. `entry` è `modulo:oggetto` o solo il nome dell'oggetto; si può omettere quando il plugin ha un solo esperimento. `--set` cambia un parametro e si può ripetere. `--role` lega un ruolo di source meter a un canale del source meter simulato (`a`, `b` o `c`) e si può ripetere; i ruoli lasciati fuori ricevono i canali `a` e poi `b`, e `c` solo se lo leghi con `--role`. Un ruolo o un canale sbagliato è una riga `error:` e uscita 1. Ctrl+C è Ferma. Esce con 0 se finisce, 1 se fallisce, 130 se viene fermato. `--runs CARTELLA ...` fa girare invece un'analisi su misure salvate (ogni cartella contiene `run.json` e `points.csv`); `entry` è allora un'analisi. |

`run` non usa mai un tuo driver. Per provare un esperimento con un driver, scrivi un test o un breve
script con `testing.run`.
