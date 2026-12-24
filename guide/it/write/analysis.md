# Scrivere un’analisi

!!! abstract "In breve"
    Un’analisi è un esperimento che legge misure già concluse anziché strumenti. Ha lo stesso modulo, produce righe
    e dichiara grafici nello stesso modo, e alla fine lascia anch’essa una misura. Si dichiara con `@analysis` al
    posto di `@experiment`, e uno dei suoi argomenti ha come valore predefinito `Inputs(...)`, cioè le misure scelte
    dall’utente. Le firme complete sono nel [riferimento delle API](api.md).

Questa pagina tratta solo ciò che cambia rispetto a un esperimento, quindi conviene aver letto prima
[Il primo esperimento](first-experiment.md). L’uso delle analisi nell’app è descritto invece in
[Confrontare e analizzare le misure](../use/analyse.md).

```mermaid
flowchart LR
  A["Misure in ingresso"] --> B["Analisi"]:::plugin
  B --> C["Nuova misura"]:::made
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
  classDef made fill:#2563eb,stroke:#2563eb,color:#ffffff,font-weight:600
```

Le misure scelte dall’utente entrano nell’analisi come colonne, e le righe che l’analisi produce formano una nuova
misura, che si apre, si esporta, si rinomina e si cerca come tutte le altre.

## Scrivere un’analisi minima {#smallest}

L’esempio seguente prende le correnti più grandi di ogni misura e produce una riga per misura. È un file completo, da
mettere in una cartella di plugin come si è fatto per la curva IV.

```python
from nanoapp_sdk import Param, Plot, Inputs, analysis, testing


@analysis(
    name="Corrente di picco",
    columns={"run": "", "vds": "V", "peak": "A"},
    plots=[Plot("vds", "peak")],
)
def peak(
    run,
    runs=Inputs(vg="V", ids="A", vds=("V", None), min=1),
    top: int = Param(1, min=1, label="Letture mediate"),
):
    for r in runs:
        largest = sorted(abs(i) for i in r["ids"])[-top:]
        vds = r.value("vds")
        run.emit(
            run=r.name,
            vds=vds if vds is not None else float("nan"),
            peak=sum(largest) / len(largest),
        )
```

- `@analysis` prende il posto di `@experiment`. `name`, `columns`, `plots`, `in_name`, `check` e `layout` hanno lo
  stesso significato, e `columns` sono le colonne del risultato.
- Come sempre, il primo argomento è `run`, con cui si producono le righe, si scrive nel registro e si comunica
  l’avanzamento. Ogni sua chiamata è un punto di controllo, quindi **Ferma**{.ui} funziona.
- Uno e un solo altro argomento ha come valore predefinito `Inputs(...)` (o `Input(...)`), con il nome che si preferisce; tutti gli
  altri sono `Param`. Un argomento strumento viene rifiutato, perché un’analisi non tocca alcuno strumento.

Poi, come per un esperimento, si aggiunge il file a `entries` in `pyproject.toml` e si esegue
`python -m nanoapp_sdk sync`.

## Dichiarare le colonne in ingresso {#columns}

```python
runs = Inputs(vg="V", ids="A", vds=("V", None), min=1, max=None)
```

Ogni parola chiave è il nome con cui la colonna viene letta, e il suo valore è l’unità in cui la colonna deve essere
misurata: `"V"`, `"A"`, oppure `""` se non ha unità. Con `("V", None)` la colonna diventa facoltativa. `min` e `max`
fissano quante misure l’utente può scegliere, al minimo e al massimo; `max=None` vuol dire nessun limite superiore.

Un’analisi che legge una sola misura scrive invece `Input(vg="V", ids="A")`: le stesse colonne, e l’argomento è
quella misura, un `InputRun`, non una lista. Se ne vengono date due, l’analisi viene rifiutata.


```python
from nanoapp_sdk import Input, analysis


@analysis(name="Picco di una misura", columns={"peak": "A"})
def one_peak(run, source=Input(ids="A")):
    run.emit(peak=max(source["ids"]))
```


Un’analisi si può scrivere anche come classe, `class Peak(Analysis)`, con `analyse(self, run, source=Input(...))`:
l’argomento resta un argomento e non viene messo su `self`. Si veda [Esperimenti come classi](classes.md#analyses).

Quali analisi l’app propone dipende dall’unità, non dal nome: **Analizza…**{.ui} elenca solo quelle le cui colonne
esistono, con l’unità giusta, in tutte le misure selezionate. I nomi servono soltanto a preselezionare una colonna
nel modulo, secondo quest’ordine (vale la prima corrispondenza trovata):

1. il nome esatto;
2. lo stesso nome, senza distinguere maiuscole e minuscole (`VG`);
3. lo stesso nome senza trattini bassi (`v_g`);
4. la colonna che l’utente ha scelto l’ultima volta per questa analisi;
5. la prima colonna con l’unità giusta.

Le unità vengono confrontate dopo aver risolto i prefissi, quindi una colonna in `mA` va bene per `"A"`. L’utente può
comunque cambiare ogni scelta. Perché le colonne vengano scelte senza chiedere nulla, conviene dar loro i nomi usati
dai plugin di questo repository: `vg`, `vds`, `ids`, `ig`.

La funzione riceve le colonne come liste di float, in unità SI qualunque sia il prefisso usato nella misura. Un buco
nei dati vale `nan`.

## Leggere una misura {#input-run}

Ogni `r` di `runs` è un `InputRun` (`from nanoapp_sdk import InputRun`):

| Nome | Che cos’è |
|---|---|
| `r["vg"]` | La colonna, come lista di float. Chiedere una colonna non dichiarata dà un errore che elenca quelle dichiarate. |
| `r.has("vds")` | Dice se una colonna facoltativa è arrivata. |
| `r.name`, `r.id`, `r.sample` | Nome, numero e campione (o `None`) della misura. |
| `r.parameters` | I parametri della misura, associati al loro nome. |
| `r.units` | L’unità di ciascuna colonna dell’analisi. |
| `r.value("vds")` | Il valore unico di una grandezza: la colonna, se tutti i suoi valori coincidono; altrimenti il parametro della misura con lo stesso nome; altrimenti `None`. |
| `len(r)` | Il numero di punti. |
| `r.segments("vg")` | Gli sweep della misura, descritti più sotto. |

È grazie a `r.value` che nell’esempio precedente `vds` può essere facoltativa: in una curva di trasferimento Vds resta
costante e viene trovata sia che la misura la registri come colonna, sia che la tenga come parametro.

## Dividere una misura in sweep {#segments}

`r.segments("vg")` divide una misura nei punti in cui la colonna spazzata cambia verso e restituisce una lista di
`Segment`:

- `seg.direction` vale `"forward"` mentre la colonna cresce e `"backward"` mentre decresce.
- `seg.cycle` numera i segmenti forward a partire da 1; un segmento backward ha lo stesso ciclo del forward che lo
  precede.
- `seg["vg"]`, `seg["ids"]` e così via danno il tratto corrispondente di qualunque colonna. `seg.start` e `seg.stop`
  sono gli indici del tratto nella misura (`stop` escluso), `len(seg)` ne dà la lunghezza e `seg.has(...)` funziona
  come `r.has`.

??? note "Dettagli: quando si ha un’inversione"
    Una variazione più piccola di un miliardesimo dell’escursione della colonna non conta come passo, per cui un punto
    ripetuto proprio all’inversione non genera un segmento. Una misura che va sempre nello stesso verso dà un solo
    segmento forward. Il punto di inversione appartiene al segmento che vi termina, e un buco (`nan`) non provoca
    alcuna inversione.

Ecco come le analisi FET leggono la transconduttanza, uno sweep alla volta:

```python
--8<-- "plugins/fet-analyses/fet_analyses.py:segments"
```

## Ricordare un campo per campione {#sample}

Un parametro che descrive il campione, e non l’analisi, si dichiara con `remember="sample"`:

```python
length: float | None = Param(None, unit="m", label="Lunghezza del canale", remember="sample")
```

In un’analisi l’app conserva il valore per ciascun utente e campione: quando si sceglie di nuovo lo stesso campione
il campo si compila da solo, e quando si preme **Avvia**{.ui} quello che si è scritto viene salvato. Il campo è
identificato dal nome e dall’unità di misura: due analisi con un campo dello stesso nome e unità ne condividono il
valore, e un numero non viene mai letto in un’altra unità. Con `None` come valore
predefinito il campo è facoltativo (va annotato `float | None`); senza valore predefinito, invece, il modulo non parte
finché il campo non è compilato. Anche il `Param` di un esperimento accetta `remember="sample"`, ma per ora è solo il
modulo delle analisi a compilarlo.

`nanoapp_sdk.device` mette a disposizione tre campi già pronti: `device.channel_length()` (m),
`device.channel_width()` (m) e `device.oxide_capacitance()` (F/m²). Ciascuno è un `Param` con la sua unità, le
etichette in inglese e in italiano e `remember="sample"`, raccolto sotto l’intestazione **Dispositivo**. L’argomento deve
chiamarsi come il campo (`channel_length`, `channel_width` o `oxide_capacitance`), e qualunque altro nome viene
rifiutato. L’analisi della tensione di soglia li dichiara così:

```python
--8<-- "plugins/fet-analyses/fet_analyses.py:declaration"
```

Per un’altra proprietà, come lo spessore di un film, si dichiara un proprio `Param(None, unit="m", remember="sample")`.

??? note "Dettagli: misure di campioni diversi"
    La funzione viene chiamata una volta per ogni insieme di misure in ingresso che hanno gli stessi valori nei campi
    del campione, e riceve quei valori come argomenti; righe, grafici e registro di tutte le chiamate confluiscono in
    un unico risultato. Con un solo campione, che è il caso più comune, la chiamata è una sola. Se un insieme ha meno
    misure di `Inputs(min=...)` o più di `Inputs(max=...)`, l’analisi fallisce prima di qualunque chiamata, con un
    messaggio che indica il campione. La funzione va scritta pensando a un solo insieme di misure.

## Produrre righe e grafici {#rows}

Le righe si producono come in un esperimento, con `run.emit(**row)` e con esattamente le colonne dichiarate. Ecco la
perdita di gate, una piccola analisi completa presa da `fet-analyses`:

```python
--8<-- "plugins/fet-analyses/fet_analyses.py:leakage"
```

Quando si scarta qualcosa conviene scriverlo con `run.log(...)`, così l’utente capisce perché manca un numero.

I `plots` funzionano come in un esperimento: coppie `("x", "y")`, `Plot(..., log_y=True)` e `Plot(..., by="run")`
per avere una curva per ogni valore di una colonna. Per gli sweep c’è un’opzione in più:
`Plot("vg", "gm", by="run", directions=True)` spezza ogni curva dove `vg` cambia verso e disegna l’andata a tratto
continuo e il ritorno tratteggiato, con ogni ciclo in una sfumatura diversa del colore della curva. L’opzione vale
anche in un esperimento, mentre la misura è in corso.

## Testare un’analisi {#test}

`testing.start(analysis, runs=[...]).wait()` esegue l’analisi senza l’app. Ogni elemento di `runs` può essere un dizionario
con le `columns`, come liste di numeri, e se servono `name`, `parameters` e `sample`; oppure il risultato (`.wait()`) di una
misura di un esperimento eseguita in precedenza, i cui punti diventano le colonne.

```python
result = testing.start(
    peak,
    runs=[
        {
            "name": "S12",
            "columns": {"vg": [0.0, 1.0, 2.0], "ids": [1e-9, 3e-6, 2e-6]},
            "parameters": {"vds": 0.1},
        }
    ],
).wait()
assert result.state == "done"
assert result.points == [{"run": "S12", "vds": 0.1, "peak": 3e-06}]
```

Il risultato è lo stesso oggetto che si ottiene per un esperimento, e `points` contiene le righe. I test di
`fet-analyses` alimentano le analisi con misure prodotte dalla curva di trasferimento di `fet-sweeps` sul transistor
simulato:

```python
--8<-- "plugins/fet-analyses/test_fet_analyses.py:feed"
```

e poi confrontano i numeri ottenuti con quelli dati al modello:

```python
--8<-- "plugins/fet-analyses/test_fet_analyses.py:test"
```

Per analizzare misure salvate su disco, senza scrivere un test, si usa il comando dell’SDK:

```sh
uv run python -m nanoapp_sdk run --runs percorso/misura-1 percorso/misura-2
```

Ogni cartella contiene `run.json` e `points.csv`, cioè il CSV che **Esporta come CSV**{.ui} scrive nella cartella
`exports` di una misura e che va copiato accanto a `run.json`. Il comando legge le colonne indicate dall’analisi e
stampa le righe. Come per un esperimento, `--set NOME=VALORE` cambia un parametro, mentre
`--field CARTELLA NOME=VALORE`, ripetibile, imposta un campo del campione per la misura di quella cartella; le misure
con valori diversi vengono analizzate in chiamate separate. L’SDK non legge altri formati: per la tabella Parquet in
cui l’app conserva i dati serve l’app, e chi lavora nel codice sorgente di NanoApp può leggerla con
`python -m nanoapp_core analyse`.

## Un esempio completo: fet-analyses {#fet}

Nella cartella `plugins/fet-analyses/` del repository ci sono quattro analisi per transistor a effetto di campo:
**Tensione di soglia**, **Transconduttanza e mobilità**, **Resistenza di uscita** e **Perdita di gate**.

- `fet_methods.py` contiene i calcoli veri e propri, scritti come semplici funzioni su array numpy che non usano
  l’SDK e che quindi si possono testare da sole.
- `fet_analyses.py` contiene le quattro dichiarazioni, ridotte all’essenziale: ognuna legge `r["vg"]` e `r["ids"]`
  in array, chiama un metodo e produce le righe. Gli estratti riportati sopra vengono da questo file.
- `test_fet_analyses.py` esegue le analisi sul transistor simulato, di cui si conoscono i valori veri, e richiede la
  soglia entro 0,1 V, la pendenza sottosoglia e la mobilità entro il 10 %.

Un esperimento può suggerire delle analisi tramite il loro identificativo, `"<plugin>:<nome>"`, dove `<nome>` è il nome
della funzione dell’analisi (basta `"<nome>"` per un’analisi dello stesso plugin). La curva di
trasferimento di `fet-sweeps`, ad esempio, dichiara `@experiment(analyses=("fet-analyses:threshold_voltage", ...))`, e l’app le mostra
per prime, sotto **Suggerite**{.ui}. `sync` e `check` rifiutano un nome che questo plugin non dichiara e due analisi
dello stesso plugin con lo stesso nome di funzione. Un suggerimento di un plugin non installato, o che non ha quell’analisi,
viene saltato: l’esperimento funziona comunque e `python -m nanoapp_core plugins` stampa una nota che lo indica.

## Provare l’analisi nell’app {#app}

Il plugin si aggiunge come descritto in [Il primo esperimento](first-experiment.md#sync-run). Poi, nella sezione
**Misure**{.ui}, si seleziona una misura che contenga le colonne lette dall’analisi e si preme <kbd>Shift A</kbd>.
