# Il modulo

!!! abstract "In breve"
    Il modulo viene costruito a partire dalle dichiarazioni `Param`, senza scrivere codice per la finestra. Con `heading`
    i campi si raccolgono sotto un titolo, con `when` un campo compare solo quando serve, `choice_labels` dà un nome
    alle scelte e un parametro `File` accetta un file. Ci sono poi due funzioni facoltative: `check` controlla i campi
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

## Usare un file come parametro {#files}

Il parametro si annota con `File`, indicando i suffissi accettati e la dimensione massima in kilobyte. Un `File` non ha
valore predefinito.

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulses/pulses.py:declaration"
```

I `suffixes` si scrivono in minuscolo e iniziano con un punto. Se non viene indicato, `max_kb` vale 512, e in ogni caso
non può superare 1024; un file più grande viene rifiutato.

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
degli impulsi ha una breve funzione apposta, che usa anche nel proprio controllo.

## Controllare i campi tra loro {#check}

`min`, `max` e `choices` controllano un campo alla volta. Per controllare più campi insieme, o il contenuto di un file,
si dà all’esperimento una funzione `check`. Questa riceve il modulo (tutti i parametri, i ruoli scelti e le relative
impostazioni) e restituisce i problemi trovati, ognuno associato a un campo:

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulses/pulses.py:check"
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
--8<-- "packages/nanoapp-core/tests/plugins/pulses/pulses.py:summary"
```

In questo caso **Avvia**{.ui} apre la finestra **Prima di questa misura**{.ui} con il riepilogo e i pulsanti
**Avvia**{.ui} e **Annulla**{.ui}. Per confermare si usa <kbd>Ctrl ↵</kbd>, mentre <kbd>Invio</kbd> da solo non basta.
Ogni riga è un testo o un testo per lingua. La funzione riceve lo stesso modulo di `check`, che a quel punto è già stato
superato, e il riepilogo resta nella registrazione della misura. Un esperimento senza `confirm` parte subito.

??? note "Il riepilogo nella coda e nelle serie"
    Per una misura aggiunta alla coda il riepilogo compare al momento dell’aggiunta. Una serie mostra un unico
    riepilogo per tutte le sue misure, e in seguito la coda non si ferma più per chiederlo.

Entrambe le funzioni si collegano nel decoratore, come fa la dichiarazione degli impulsi vista sopra con `check=check` e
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
`{"levels": {...}, "seconds": 90.0, "points": 861}` (`points` vale per impostazione predefinita la lista più lunga). I ruoli devono essere
quelli dell’esperimento, i livelli numeri finiti, e un piano che restituisce altro viene rifiutato con un `TypeError` che lo dice. La pagina
disegna al massimo 20 000 punti di una lista di livelli, diradati in modo uniforme, e conta punti e tempo sull’intera lista. Un esperimento senza `plan`
non mostra il riquadro. Si prova con `testing.plan(experiment, params=...)`; il plugin fet-sweeps ne dichiara uno per ciascuno dei suoi tre
esperimenti, e un test verifica che il piano coincida con ciò che una misura vera imposta.

I titoli delle sezioni precedenti vengono disegnati nella pagina come righe con titolo della scheda di impostazione, nell’ordine
in cui sono scritti; i campi che non stanno sotto un titolo vengono per primi, senza intestazione, e quelli sotto lo stesso titolo stanno sulla stessa riga quando c’è posto.
