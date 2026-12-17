# Esperimenti come classi

!!! abstract "In breve"
    - `@experiment` su una classe, scritta `class X(Experiment)`, dichiara esattamente ciò che dichiara la forma a funzione: stesso manifest, stesso modulo, stessa misura. Si sceglie quella che si legge meglio.
    - Una funzione va bene per pochi parametri. Una classe va bene per molti: parametri e strumenti sono attributi, nell’ordine in cui il modulo li mostra, le intestazioni sono oggetti e `check`, `layout`, `plan` e `confirm` sono metodi.
    - `Heading(testo, [membri])` mette dei parametri sotto un’intestazione in un secondo momento; `Line(a, b)` tiene dei campi su una sola riga; `Params({...})` crea parametri con un ciclo; `Settings.under(intestazione)` inserisce un blocco di campi che può servire a due esperimenti.

## Una dichiarazione, due forme {#which}

Finora ogni esperimento era una funzione: prima `run`, poi un argomento per ogni strumento e per ogni parametro. L’app,
il modulo, i controlli, la registrazione della misura e la coda non sanno quale forma abbia usato un plugin, perché
entrambe producono la stessa dichiarazione. La scelta dipende dalla lunghezza:

- **Funzione:** pochi parametri, una schermata di codice. Non serve altro oltre a [Il primo esperimento](first-experiment.md).
- **Classe:** una dozzina di parametri o più, diverse intestazioni, campi che dipendono l’uno dall’altro, funzioni del modulo
  che condividono funzioni di appoggio. Gli argomenti diventano attributi, perciò l’ordine del modulo è l’ordine del corpo
  della classe.

Lo stesso esperimento come classe:


```python
from nanoapp_sdk import Experiment, Param, Role, experiment, kinds, testing


@experiment(name="Offset", columns={"x": "V"})
class Offset(Experiment):
    gate: kinds.SourceMeter = Role()
    level: float = Param(0.5, unit="V")

    def measure(self, run):
        self.gate.set_voltage(self.level)
        run.emit(x=self.gate.measure_voltage())


print(testing.start(Offset, params={"level": 0.25}).wait().points)
```


- Un parametro si scrive `nome: tipo = Param(...)`, come l’argomento; uno strumento `nome: kinds.X = Role()` (oppure
  `Roles(...)`, si veda [Ruoli](roles.md)). Un’annotazione senza `= Param(...)` o `= Role()` viene rifiutata al
  caricamento.
- `measure(self, run)` è il corpo. `run` resta il secondo argomento e si chiama sempre `run`: è lo stesso oggetto che si
  riceve in una funzione.
- In `measure`, `self.level` è il valore e `self.gate` lo strumento vero. I valori sono di sola lettura.
- Le funzioni del modulo sono metodi con gli stessi nomi: `check(self)`, `layout(self)`, `plan(self)` e `confirm(self)`.
  Al loro interno `self` è il modulo, come lo era l’argomento, e `self.field("level")` indica un campo. Una funzione si
  scrive nella classe oppure si passa a `@experiment(...)`, non in entrambi i modi: la seconda viene rifiutata.
- Una sottoclasse parte dagli attributi della classe base, nel loro ordine, e un attributo riscritto resta al suo posto.

Un errore solleva `DeclarationError` quando il file viene caricato, con il file, la riga e come correggere, come per una
funzione.

## Intestazioni, in due modi {#headings}

Un’intestazione è un oggetto. I due modi che seguono funzionano entrambi, nella stessa classe e anche insieme.

```python
from nanoapp_sdk import Experiment, Heading, Param, experiment

reference = Heading({"en": "Reference", "it": "Riferimento"})


@experiment(name="Two ways", columns={"x": "Hz"})
class TwoWays(Experiment):
    frequency: float = Param(137.0, unit="Hz", heading=reference)  # 1: sul parametro
    harmonic: int = Param(1, min=1, heading=reference)
    slope: int = Param(12, choices=(6, 12, 18, 24))
    time_constant: float = Param(0.1, unit="s")
    detection = Heading("Detection", [slope, time_constant])  # 2: un elenco, dopo

    def measure(self, run):
        run.emit(x=self.frequency)
```

- Con `heading=` è il parametro a dire a quale intestazione appartiene. Con un elenco è l’intestazione a dire che cosa
  contiene, e i parametri non devono fare nulla. L’elenco conviene quando l’intestazione è il punto (il lock-in qui
  sotto), `heading=` quando un parametro nasce altrove, in un ciclo o in un blocco.
- L’intestazione compare nel modulo dove si trova il suo primo parametro.
- Un parametro sotto due intestazioni, o un elenco che contiene qualcosa che non è un parametro della classe, vengono
  rifiutati al caricamento.
- Una funzione accetta lo stesso oggetto `Heading` con `heading=`, ma non ha l’elenco.

**`Line(a, b, c)`** si scrive tra i membri di un’intestazione e tiene quei campi su una sola riga, comunque sia disposta
la scheda; senza, i campi riempiono le righe nell’ordine dichiarato. Dopo di essi comincia una riga nuova. Un campo non
può stare in due righe, e una `Line` fuori dai membri di un’intestazione viene rifiutata.

```python
from nanoapp_sdk import Experiment, Heading, Line, Param, experiment


@experiment(name="Gate sweep", columns={"vg": "V"})
class GateSweep(Experiment):
    start: float = Param(-20.0, unit="V")
    stop: float = Param(20.0, unit="V")
    step: float = Param(0.1, unit="V", min=0.001)
    sweep = Heading("Gate sweep", [Line(start, stop, step)])

    def measure(self, run):
        for vg in run.sweep(self.start, self.stop, self.step):
            run.emit(vg=vg)
```

`python -m nanoapp_sdk check` stampa un avviso, senza fallire, per un’intestazione con più di 8 campi (il messaggio è
"split «Reference» into smaller headings") e per un’etichetta usata due volte sotto la stessa intestazione (a ogni campo va data
un’etichetta che si capisca da sola). Come le intestazioni vengono disposte nel modulo è spiegato in
[Il modulo](form.md#layout).

## Campi creati con un ciclo {#loop}

`Params({...})` come attributo di classe mette nel modulo ogni voce di un dizionario, nell’ordine del dizionario, e la
chiave è il nome del parametro. Il dizionario si costruisce con una comprehension, oppure con una funzione di appoggio
quando serve un ciclo.

```python
from nanoapp_sdk import Experiment, Heading, Param, Params, experiment

readings = Heading({"en": "Read", "it": "Leggi"})


@experiment(name="Many inputs", columns={"n": ""})
class ManyInputs(Experiment):
    inputs = Params(
        {
            f"in{i}": Param(False, label={"en": f"Input {i}", "it": f"Ingresso {i}"}, heading=readings)
            for i in range(1, 5)
        }
    )

    def measure(self, run):
        run.emit(n=sum(self.inputs.values()))  # self.in1 ... self.in4, e anche self.inputs["in3"]
```

Ogni chiave deve essere un nome Python che nessun altro parametro usa; un conflitto viene rifiutato al caricamento, con
i due punti in cui compare. Il ciclo viene eseguito quando il file è letto e il suo risultato finisce nel manifest, perciò
deve dare ogni volta lo stesso risultato: niente file, orologio, ambiente o numeri casuali. `check` ricostruisce la
dichiarazione e segnala se il manifest è diverso.

Un’intestazione usata dentro la comprehension deve venire da fuori del corpo della classe (qui `readings`): una
comprehension nel corpo di una classe non vede i nomi della classe stessa.

## Un blocco di campi {#block}

Anche una classe `Settings`, la stessa che usano [le impostazioni di un ruolo](roles.md), può mettere i suoi campi in un
esperimento: `Reference.under(intestazione)` li mette sotto un’unica intestazione e `self.reference.frequency` li legge.

```python
from nanoapp_sdk import Experiment, Param, Settings, experiment


class Reference(Settings):
    frequency: float = Param(137.0, unit="Hz", min=0.001)
    harmonic: int = Param(1, min=1)


@experiment(name="Two references", columns={"f": "Hz"})
class TwoReferences(Experiment):
    reference = Reference.under("Reference")
    second = Reference.under("Second reference", prefix="b")

    def measure(self, run):
        run.emit(f=self.reference.frequency + self.second.frequency)
```

I campi mantengono il proprio nome (`frequency`), che deve essere unico nell’esperimento. Un blocco usato due volte riceve
`prefix="b"`, che chiama i campi `b_frequency` e `b_harmonic` nel manifest e in `params=`; nel codice restano
`self.second.frequency`. `when=` tra i campi di un blocco funziona come nelle impostazioni di un ruolo. Al posto del testo
si può passare un oggetto intestazione, per far partire il blocco chiuso.

## Un esempio completo: il lock-in {#lockin}

`plugins/lock-in/lock_in/form.py` è un solo esperimento con una trentina di parametri, sette ruoli e quattro funzioni del
modulo. Le sue impostazioni sono classi con ereditarietà, una per ogni tipo di sorgente, e le `Settings` di una sorgente
dicono come viene usata:

```python
from nanoapp_sdk import Experiment, Heading, Line, Param, Role, Settings, experiment, kinds

SWEPT = ("use", ["inner", "outer"])


class Source(Settings):
    use: str = Param("fixed", choices=("fixed", "inner", "outer"))
    value: float = Param(0.0, unit="V", when=("use", "fixed"))
    start: float = Param(0.0, unit="V", when=SWEPT)
    stop: float = Param(1.0, unit="V", when=SWEPT)
    points: int = Param(11, min=2, max=100_000, when=SWEPT)


class SineSource(Source):
    value: float = Param(0.1, unit="V", min=0.004, max=5.0, when=("use", "fixed"))
```

`SineSource` riscrive un solo campo e lascia gli altri al loro posto. L’esperimento ha prima i ruoli, poi i parametri, poi
le intestazioni che li raccolgono, infine le funzioni del modulo:

```python
def problems(form):
    ...  # quella vera è in lock_in/checks.py


@experiment(name="Lock-in measurement", columns={"x": "V"})
class LockinMeasurement(Experiment):
    sine: kinds.SourceMeter | None = Role(each=SineSource)

    sequence: str = Param("single", choices=("single", "sweep", "map"))
    wait: float = Param(1.0, unit="s", min=0.0, step=0.1)
    input: str = Param("A-B", choices=("A", "A-B", "I 1M", "I 100M"))
    time_constant: float = Param(0.1, unit="s", choices=(0.01, 0.1, 1.0))
    slope: int = Param(12, unit="dB/oct", choices=(6, 12, 18, 24))
    frequency_use: str = Param("fixed", choices=("fixed", "inner", "outer"))
    frequency: float = Param(137.0, unit="Hz", when=("frequency_use", "fixed"))
    freq_start: float = Param(10.0, unit="Hz", when=("frequency_use", ["inner", "outer"]))
    freq_stop: float = Param(1000.0, unit="Hz", when=("frequency_use", ["inner", "outer"]))
    freq_points: int = Param(21, min=2, when=("frequency_use", ["inner", "outer"]))
    harmonic: int = Param(1, min=1, max=19999)

    steps = Heading("Sequence", [sequence, wait])
    detection = Heading("Detection", [input, time_constant, slope])
    reference = Heading(
        "Reference",
        [frequency_use, frequency, Line(freq_start, freq_stop, freq_points), harmonic],
    )

    def check(self):
        return problems(self)

    def measure(self, run):
        run.emit(x=self.sine.measure_voltage() if self.sine else 0.0)
```

- **Reference** e **Detection** sono due intestazioni e non una, perché ciascuna resti sotto gli otto campi che `check`
  consente. I tre campi che compaiono solo quando la frequenza varia stanno su una riga.
- Ogni funzione del modulo è una riga che passa `self` a una funzione di un altro file. La classe resta una
  dichiarazione e la logica si prova senza di essa.
- Le etichette, i testi nelle due lingue e gli aiuti più lunghi qui sono omessi; il file vero li contiene.

## Un esempio completo: fet-sweeps {#fet-sweeps}

`plugins/fet-sweeps/fet_sweeps.py` dichiara i suoi tre esperimenti come classi. La curva di trasferimento mostra un
disegno, una `Line` e un `plan`:

```python
from nanoapp_sdk import Experiment, Heading, Line, Param, Path, Role, experiment, kinds


def sweep_drawing(form):
    return [Path([form.vg_start, form.vg_stop]), Path([form.vg_stop, form.vg_start], dashed=True)]


@experiment(name="Transfer curve", columns={"vg": "V", "ids": "A"}, in_name=("vds",))
class TransferCurve(Experiment):
    gate: kinds.SourceMeter = Role()
    drain: kinds.SourceMeter = Role()
    vds: float = Param(0.1, unit="V", min=-40, max=40, label="Drain voltage V_ds")
    settle: float = Param(0.02, unit="s", min=0, label="Settling time")
    sweep_back: bool = Param(False)
    cycles: int = Param(1, min=1, max=50, when=("sweep_back", True))
    vg_start: float = Param(-20, unit="V", label="Gate from")
    vg_stop: float = Param(20, unit="V", label="Gate to")
    step: float = Param(0.1, unit="V", min=0.001, label="Gate step")

    drain_heading = Heading("Drain", [vds])
    timing = Heading("Timing", [settle])
    direction = Heading("Direction", [sweep_back, cycles], drawing=sweep_drawing)
    gate_sweep = Heading("Gate sweep", [Line(vg_start, vg_stop, step)])

    def plan(self):
        return {"gate": [self.vg_start, self.vg_stop]}

    def measure(self, run):
        for vg in run.sweep(self.vg_start, self.vg_stop, self.step):
            self.gate.set_voltage(vg)
            run.emit(vg=vg, ids=self.drain.measure_current())
```

Le intestazioni sono nell’ordine che riempie meglio la scheda: **Drain**, **Direction** e **Timing** sono corte e quindi
stanno in coppia; **Gate sweep**, con tre campi su una riga, occupa tutta la riga e va per ultima. La `sweep_drawing` del
file vero dirada i livelli fino al limite del disegno; si veda [Un piccolo disegno](form.md#drawings).

## Le analisi come classi {#analyses}

Un’analisi ha la stessa forma a classe. La base è `Analysis`, non ci sono strumenti e il corpo è
`analyse(self, run, source=Input(...))`: ciò che l’analisi legge resta un argomento, con `Input` (una misura) o `Inputs`
(un elenco) come valore predefinito, e non viene messo su `self`.

```python
from nanoapp_sdk import Analysis, Input, analysis, testing


@analysis(name="Peak", columns={"peak": "A"})
class Peak(Analysis):
    def analyse(self, run, source=Input(ids="A")):
        run.emit(peak=max(source["ids"]))


print(testing.start(Peak, runs=[{"columns": {"ids": [1.0, 3.0]}}]).wait().points)
```

Parametri, intestazioni, `check` e `layout` funzionano come per un esperimento; si veda [Scrivere
un’analisi](analysis.md).
