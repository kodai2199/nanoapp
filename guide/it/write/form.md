# Il modulo

!!! abstract "In breve"
    Il modulo viene costruito a partire dalle dichiarazioni `Param`, senza scrivere codice per la finestra. Con `heading`
    i campi si raccolgono sotto un titolo, con `when` un campo compare solo quando serve, `choice_labels` dà un nome
    alle scelte e un parametro `File` accetta un file. Una lista di scelte è una scelta multipla, `step=` dà le frecce, `slider=` un cursore, un `bool` un
    interruttore e `Heading(drawing=...)` un piccolo disegno accanto a un’intestazione. Ci sono poi due funzioni facoltative: `check` controlla i campi
    l’uno rispetto all’altro, mentre `confirm` riassume la misura prima che parta. Le firme sono nel [riferimento delle
    API](api.md).

## Mettere i campi sotto un titolo {#headings}

Se si assegna un `heading` a ogni `Param`, il modulo raccoglie i campi sotto un titolo, nell’ordine in cui sono scritti.
Il lock-in sweep, ad esempio, ha un titolo **Reference** e un titolo **Timing**:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:declaration"
```

`heading="Reference"` è un semplice titolo, scritto come testo oppure come un testo per lingua. Un titolo indicato come
testo è aperto all’inizio; `Heading(testo, folded=True)` invece lo fa partire chiuso, cioè come un titolo con
**Mostra altro**{.ui}, che diventa **Mostra meno**{.ui} una volta aperto. È la scelta giusta per le impostazioni che la
maggior parte degli utenti non tocca.

```python
--8<-- "packages/nanoapp-sdk/tests/test_heading_folded.py:folded"
```

Tutti i campi che indicano lo stesso titolo devono avere lo stesso `folded`, altrimenti il file viene rifiutato al
caricamento. `Heading` si può usare anche per le impostazioni di un ruolo e per un `File`.

## Mostrare un campo solo quando serve {#when}

Con `when=(altro, valore)` un campo compare solo finché un altro campo ha quel valore; con `when=(altro, [a, b])`
compare quando l’altro campo ha uno qualsiasi di quei valori. Le impostazioni di una sorgente ne fanno uso:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:settings"
```

Per una sorgente fissa compare "Valore", per un asse "Inizio", "Fine" e "Punti". `altro` deve essere un campo dello
stesso modulo o della stessa classe `Settings`.

Un campo nascosto non viene controllato, non finisce nella registrazione della misura e non viene proposto per una
serie, quindi un valore sbagliato al suo interno non può impedire la misura. Per un parametro nascosto la funzione
riceve `None`; un’impostazione nascosta, invece, non ha proprio l’attributo corrispondente, perciò va letta solo sotto
la stessa condizione.

## Dare un nome alle scelte {#choice-labels}

Un parametro `str`, `int` o `float` con `choices` presenta le scelte in un elenco, ciascuna indicata con il suo valore.
Con `choice_labels` si può dare ad alcune di esse un nome più leggibile, come testo o come un testo per lingua (in
questo caso `"en"` è obbligatorio). Le chiavi sono le scelte stesse; quelle omesse continuano a comparire con il loro
valore.

```python
Param(
    "fixed",
    choices=("fixed", "inner", "outer"),
    choice_labels={
        "fixed": {"en": "Fixed", "it": "Fisso"},
        "inner": {"en": "Inner axis", "it": "Asse interno"},
    },
)
```

L’etichetta cambia solo ciò che si vede: la funzione riceve, e la misura registra, la scelta vera e propria.
`choice_labels` richiede `choices`, e ogni chiave deve essere una delle scelte. Funziona anche per le impostazioni di un
ruolo; per dare un nome a una lettura, a un limite o a un’impostazione di un tipo si veda invece come si dichiara
[un tipo proprio](driver.md#own-kind).

## Scegliere più voci {#multi}

Un parametro annotato `list[str]`, `list[int]` o `list[float]` che ha `choices` è una scelta multipla: una casella per
ogni voce, nell’ordine di `choices`, che vanno a capo secondo la larghezza del campo. `default` elenca ciò che è spuntato
all’inizio, e può non elencare nulla.

```python
from nanoapp_sdk import Experiment, Param, experiment, testing


@experiment(name="Readout", columns={"n": ""})
class Readout(Experiment):
    quantities: list[str] = Param(
        ("X", "Y", "R", "phase"),
        choices=("X", "Y", "R", "phase"),
        choice_labels={"phase": "θ"},
        min=1,
    )

    def measure(self, run):
        run.emit(n=len(self.quantities))


print(testing.start(Readout, params={"quantities": ["R", "X"]}).wait().points)
```

- Il valore è un elenco nell’ordine di `choices`, qualunque sia l’ordine in cui le caselle sono state spuntate; la
  registrazione della misura e la coda conservano quell’elenco.
- `min` e `max` contano le caselle spuntate. Il campo dice "Tick at least one" oppure "Tick at most 2", e finché è così
  la misura non può partire.
- Un `when=` di un altro campo può nominare la scelta multipla: quel campo compare finché almeno uno dei valori indicati
  è spuntato.
- Una serie non può far variare una scelta multipla, perciò la finestra della serie non la propone.

## Numeri: frecce e cursore {#numbers}

`step=` su un `float` o un `int` dà al campo due piccole frecce. `slider=True` aggiunge un cursore accanto al campo e
richiede sia `min` sia `max`; `slider="log"` lo distribuisce per decadi e richiede `min` maggiore di 0.

```python
from nanoapp_sdk import Experiment, Param, experiment


@experiment(name="Tone", columns={"v": "V"})
class Tone(Experiment):
    amplitude: float = Param(0.004, unit="V", min=0.004, max=5.0, slider=True)
    frequency: float = Param(137.0, unit="Hz", min=0.001, max=102_000.0, slider="log")
    points: int = Param(21, min=2, max=10_001)  # senza step=: niente frecce
    wait: float = Param(1.0, unit="s", min=0.0, step=0.1)  # frecce, 0,1 s a ogni pressione

    def measure(self, run):
        run.emit(v=self.amplitude)
```

- Premere una freccia, <kbd>↑</kbd> o <kbd>↓</kbd> nel campo, oppure usare la rotellina del mouse sul campo selezionato,
  aggiunge o toglie un `step`, fermandosi a `min` e `max`; tenendo premuta una freccia l’azione si ripete. Lo step di un
  `int` è un numero intero.
- Il valore non viene riportato a multipli dello step: 0,13 più uno step di 0,1 dà 0,23. Il risultato è arrotondato ai
  decimali dello step, così 0,1 più 0,2 mostra 0,3. Un valore scritto a mano resta libero.
- Il campo resta accanto al cursore e i due mostrano sempre lo stesso valore: trascinare il cursore scrive nel campo, e
  scrivere nel campo sposta il cursore quando il valore è valido. In un modulo stretto il cursore va sotto il campo. Con
  `step=` il cursore si muove di uno step; senza, un `int` si muove di 1 e un `float` liberamente.
- `slider` e `step` funzionano anche nelle impostazioni di un ruolo.

## Un interruttore, o due pulsanti {#switch}

Un `bool` è un interruttore, con la sua etichetta accanto, in ogni pagina dell’app. Due pulsanti con un nome non sono un
`bool`: si dichiara una scelta tra due voci, che viene disegnata come pulsanti, come ogni scelta di al massimo quattro voci
brevi.

```python
from nanoapp_sdk import Param

sweep_back = Param(False, label="Sweep back")  # un interruttore
direction = Param(
    "up",
    choices=("up", "both"),
    choice_labels={"up": "Forward only", "both": "Forward and back"},
)  # due pulsanti: il valore è una delle due voci
```

Un interruttore e il campo che `when=(interruttore, True)` mostra stanno sulla stessa riga, così il posto del campo resta
vuoto finché l’interruttore è spento e nulla attorno si sposta.

## Usare un file come parametro {#files}

Il parametro si annota con `File`, indicando i suffissi accettati e la dimensione massima in kilobyte. Un `File` non ha
valore predefinito.

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulse-check/pulse_check.py:declaration"
```

I `suffixes` si scrivono in minuscolo e iniziano con un punto. Se non viene indicato, `max_kb` vale 512, e in ogni caso
non può superare 10240 (10 MB); un file più grande viene rifiutato.

Nel modulo compaiono **Scegli…**{.ui} e il nome del file, che viene letto nel momento in cui lo si sceglie. Se in
seguito il file cambia sul disco, il modulo lo segnala ("è cambiato sul disco") e propone **Rileggi**{.ui}; finché non
lo si preme non cambia nulla, così la misura usa esattamente i byte che il controllo ha esaminato. La misura conserva una
copia del file nella sottocartella `inputs/` della propria cartella, e la registrazione ne riporta l’hash. La funzione
non apre nulla sul disco.

La funzione riceve un oggetto `File`:

| Attributo | Contenuto |
|---|---|
| `file.name` | Il solo nome del file. |
| `file.text` | Il contenuto come testo UTF-8, senza il BOM (byte order mark). Se il contenuto non è UTF-8 si ottiene `ParameterError`. |
| `file.data`, `file.size`, `file.sha256` | I byte, quanti sono e il loro hash. |

L’SDK non interpreta né il CSV né altri formati: leggere le righe è compito del normale codice del plugin. L’esperimento
Pulse check ha una breve funzione apposta, che usa anche nel proprio controllo.

## Riempire i campi dal file {#from-file}

Quando si sceglie un file, alcuni campi dipendono da ciò che contiene: un CSV ha colonne tra cui scegliere, un
separatore, un’intestazione. All’intestazione che contiene il file si dà `from_file=("file", fn)`, dove `"file"` è il
nome del parametro `File` sotto quell’intestazione:

```python
--8<-- "plugins/pulses/pulses/form.py:from_file_heading"
```

`fn(form, new)` restituisce `{campo: FromFile(...)}` per gli altri campi dell’intestazione. `new` è `True` quando il
file è stato appena scelto e `False` quando l’utente ha cambiato un campo e il file viene letto di nuovo. Il plugin degli
impulsi legge la tabella e risponde così:

```python
--8<-- "plugins/pulses/pulses/form.py:from_file"
```

`FromFile` ha tre parti, tutte facoltative:

- `choices`: i valori che il campo offre (`None` lascia il campo com’è).
- `value`: il valore che il file suggerisce. Si applica solo quando `new` è `True`, così una modifica dell’utente non
  viene mai sovrascritta; altrimenti si dà `None`.
- `shown`: con `False` il campo sparisce, ad esempio il separatore, che per un file Excel non significa nulla.

La funzione gira nel worker come `check`, mentre l’utente scrive: deve essere rapida e non toccare il disco, perché il
`File` contiene già i byte. Se si danno sia `choices` sia `value`, il valore deve essere fra le scelte. Se la funzione solleva un errore, questo diventa un problema sul campo del file. Un’analisi rifiuta `from_file`: non ha un modulo suo. Un’intestazione ha un solo `from_file`, e il file deve essere un parametro `File` sotto
quell’intestazione; ogni altra forma viene rifiutata al caricamento. I campi nominati restano dichiarati con il loro
`Param`: un campo `str` che qui riceve `choices` ha comunque un valore predefinito suo.

### Una nota sotto un campo {#notes}

Entrambe le funzioni possono anche mettere una breve riga di testo sotto un qualsiasi campo del modulo, compreso il campo
del file: si restituisce `Noted(risultato, notes)` al posto di `risultato`. `notes` è `{nome del campo: testo}`, e un
testo è una stringa oppure `{"en": ..., "it": ...}`; l’app mostra quello nella sua lingua. Il plugin degli impulsi dice
alla persona come ha letto il file, come nell’esempio qui sopra. `check` fa lo stesso: `return Noted(problemi,
{"gate": "Limite 5 V"})`, con `None` al posto dei problemi se non ne trova.

- Una nota serve a ciò che la persona dovrebbe sapere, non a un errore: un errore resta fra i problemi del controllo.
- Ogni risposta sostituisce la precedente: un campo senza nota nella risposta non ne mostra nessuna e non occupa spazio.
- Un nome che non è un campo del modulo viene rifiutato come errore del plugin.

## Controllare i campi tra loro {#check}

`min`, `max` e `choices` controllano un campo alla volta. Per controllare più campi insieme, o il contenuto di un file,
si dà all’esperimento una funzione `check`. Questa riceve il modulo (tutti i parametri, i ruoli scelti e le relative
impostazioni) e restituisce i problemi trovati, ognuno associato a un campo:

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulse-check/pulse_check.py:check"
```

- La funzione restituisce un dizionario che associa un messaggio a ciascun campo, oppure `None` (o un dizionario vuoto)
  se è tutto in ordine. Un messaggio è un testo o un testo per lingua.
- `form.field("voltages")` indica un parametro, `pick.field()` il canale di un ruolo e `pick.field("use")` una delle sue
  impostazioni.

Il lock-in sweep controlla le sorgenti l’una rispetto all’altra, e la sua funzione comincia così:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:check-axes"
```

Il resto ripete lo stesso controllo per l’asse esterno, verifica l’armonica rispetto alla frequenza e si chiude con
`return problems`.

I problemi compaiono sul campo interessato, come succede per un numero fuori intervallo, e **Avvia**{.ui} resta
disattivato finché non vengono risolti. Anche quando la funzione solleva un’eccezione **Avvia**{.ui} resta disattivato,
e il modulo mostra l’errore.

Il controllo gira nel worker del plugin, in background mentre l’utente scrive, e quindi deve essere rapido. Quando la
misura parte viene eseguito di nuovo con gli stessi parametri, perciò una misura che il controllo rifiuta non può partire.
Per provarlo senza l’app c’è `testing.check`, descritto nella pagina sui [test](testing.md).

## Riassumere prima della misura {#confirm}

Per mostrare un riepilogo prima della misura si dà all’esperimento una funzione `confirm`, che restituisce un elenco di
righe (livelli applicati, punti, durata, uscite che verranno accese):

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulse-check/pulse_check.py:summary"
```

In questo caso **Avvia**{.ui} apre la finestra **Prima di questa misura**{.ui} con il riepilogo e i pulsanti
**Avvia**{.ui} e **Annulla**{.ui}. Per confermare si usa <kbd>Ctrl ↵</kbd>, mentre <kbd>Invio</kbd> da solo non basta.
Ogni riga è un testo o un testo per lingua. La funzione riceve lo stesso modulo di `check`, che a quel punto è già stato
superato, e il riepilogo resta nella registrazione della misura. Un esperimento senza `confirm` parte subito.

Ogni canale scelto (`form.gate`) porta anche dei dati sul suo strumento, in sola lettura e noti senza collegarsi
(li vedono `check`, `plan` e `confirm`): `limits` (i limiti del canale, `{}` se non ce ne sono), `model` (il nome
dichiarato dal driver) e `switches`, `{chiave: {"label": {"en": ..., "it": ...}, "on": True o False}}`: gli
interruttori che il driver dichiara per il canale, come impostati nella pagina Strumenti. L’indirizzo del canale non
compare mai. In un test gli interruttori si danno con
`testing.confirm(esperimento, roles=..., switches={"gate": {"output_check": True}})`.

??? note "Il riepilogo nella coda e nelle serie"
    Per una misura aggiunta alla coda il riepilogo compare al momento dell’aggiunta. Una serie mostra un unico
    riepilogo per tutte le sue misure, e in seguito la coda non si ferma più per chiederlo.

Entrambe le funzioni si collegano nel decoratore, come fa la dichiarazione di Pulse check vista sopra con `check=check` e
`confirm=summary`.

Avanti: [colonne e grafici dai parametri](layout.md).

## Anteprima di ciò che farà la misura {#plan}

Una funzione facoltativa `plan` su `@experiment` dice alla pagina che cosa imposterà la misura, così la scheda di impostazione può
disegnare **Cosa farà** sotto i campi: ogni livello, in ordine, con il numero di punti e il tempo. Riceve il modulo, come `check` e
`confirm`, e restituisce i livelli impostati per ogni collegamento, nell’ordine in cui la misura li imposta:

```python
@experiment(
    name="Up",
    columns={"x": "V"},
    plan=lambda form: {"out": [0, form.top]},
)
def up(run, out: kinds.SourceMeter, top: float = Param(1.0)):
    ...
```

Per aggiungere il tempo che la misura dovrebbe richiedere e i punti che misura si restituisce invece
`{"levels": {...}, "seconds": 90.0, "points": 861}` (`points` vale per impostazione predefinita la lista più lunga). Con `"rows": 200`, i punti di una ripetizione, la pagina scrive «ripetizione 2 di 3 · riga 41 di 200» sotto il grafico mentre la misura procede (con una sola ripetizione, solo «riga 41 di 200»). I ruoli devono essere
quelli dell’esperimento, i livelli numeri finiti, e un piano che restituisce altro viene rifiutato con un `TypeError` che lo dice. La pagina
disegna al massimo 20 000 punti di una lista di livelli, diradati in modo uniforme, e conta punti e tempo sull’intera lista. Un esperimento senza `plan`
non mostra il riquadro. Si prova con `testing.plan(experiment, params=...)`; il plugin fet-sweeps ne dichiara uno per ciascuno dei suoi tre
esperimenti, e un test verifica che il piano coincida con ciò che una misura vera imposta.

I titoli delle sezioni precedenti vengono disegnati nella pagina come righe con titolo della scheda di impostazione, nell’ordine
in cui sono scritti; i campi che non stanno sotto un titolo vengono per primi, senza intestazione, e quelli sotto lo stesso titolo stanno sulla stessa riga quando c’è posto.

## Un piccolo disegno accanto a un’intestazione {#drawings}

Un’intestazione, o il modulo nel suo insieme, può portare un piccolo disegno di ciò che farà la misura: una funzione del
modulo che restituisce fino a 8 `Path(levels, dashed=False)`, ciascuno con al massimo 10 000 livelli. L’app li disegna
piccoli, in ordine, con i livelli equidistanti e i propri colori. Un `Path` tratteggiato è un ritorno o una guida.

```python
from nanoapp_sdk import Experiment, Heading, Param, Path, drawn, experiment


def sweep_path(form):
    return [Path([0, form.top, 0]), Path([0, -form.top, 0], dashed=True)]


sweep = Heading("Sweep", drawing=sweep_path)  # accanto ai campi di questa intestazione


@experiment(name="Ramp", columns={"v": "V"})
def ramp(run, top: float = Param(1.0, unit="V", heading=sweep)):
    run.emit(v=top)


@experiment(name="Ramp as a class", columns={"v": "V"})
class RampClass(Experiment):
    top: float = Param(1.0, unit="V")
    sweep = Heading("Sweep", [top])

    @drawn(sweep)  # forma a classe: il metodo che disegna accanto a quell’intestazione
    def sweep_path(self):
        return [Path([0, self.top, 0]), Path([0, -self.top, 0], dashed=True)]

    def measure(self, run):
        run.emit(v=self.top)
```

- `Heading("Sweep", drawing=fn)` funziona in entrambe le forme, `@drawn(intestazione)` su un metodo solo in una classe, e
  `@experiment(drawing=fn)` disegna accanto ai campi che non stanno sotto alcuna intestazione. Un’intestazione con due
  disegni viene rifiutata.
- Il manifest dice solo che un disegno esiste. La funzione gira nel worker del plugin, dopo che le impostazioni cambiano,
  e l’app ridisegna.
- Se solleva un’eccezione, impiega più di un secondo o restituisce un’altra forma, il disegno non compare e una riga del
  registro indica il plugin e l’errore; il modulo continua a funzionare.

fet-sweeps disegna così lo sweep della sua intestazione **Direction**: in avanti e, tratteggiato, all’indietro quando
**Sweep back** è attivo.

## Come è disposto il modulo {#layout}

La disposizione segue la dichiarazione e la larghezza della scheda, mai i valori del momento, perciò una scelta non sposta
mai ciò che le sta accanto.

- **Celle.** Il modulo è una griglia di celle della stessa larghezza. Un numero, un intero, una scelta a elenco e un
  interruttore occupano una cella; una scelta disegnata come pulsanti, un numero con cursore e una scelta multipla le cui
  voci ci stanno ne occupano due; testo, file e una scelta multipla che non ci sta occupano tutta la riga.
- **Righe.** Sotto un’intestazione i campi riempiono le righe da sinistra a destra, nell’ordine dichiarato; `Line(a, b, c)`
  tra i membri dell’intestazione tiene dei campi su una sola riga ([Esperimenti come classi](classes.md#headings)).
- **Una scelta e i suoi campi.** Una scelta e i campi che la nominano in `when=` formano un blocco. I campi che mostra
  stanno sulla riga della scelta quando entrano nelle celle rimaste, e subito sotto quando non entrano: "Use | Value" su
  una riga se è fisso, "Use" e sotto "Start, Stop, Points" se varia. Cambiare scelta può cambiare l’altezza della sua
  intestazione, mai la larghezza.
- **Intestazioni mezze e intere.** Un’intestazione è mezza, accanto a un’altra mezza, quando ogni riga che può avere, in
  ogni stato, sta in metà scheda; altrimenti è intera. Le intestazioni mezze consecutive si accoppiano nell’ordine
  dichiarato, e un’intestazione intera occupa la propria riga. Conviene mettere le intere per ultime: le corte si
  accoppiano e nulla resta mezzo vuoto.
- **Etichette.** Sotto il titolo di un’intestazione ogni etichetta si legge da sola: "Column name", non "Name". `check`
  elenca le etichette che due campi della stessa intestazione hanno in comune.
