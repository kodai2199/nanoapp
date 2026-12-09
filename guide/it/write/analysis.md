# Scrivere un'analisi

!!! abstract "In breve"
    Un'analisi è un esperimento che legge misure già fatte invece degli strumenti. Ha lo stesso modulo, emette
    righe e dichiara grafici allo stesso modo, e lascia dietro di sé una misura. `@analysis` sostituisce
    `@experiment`, e un argomento ha come valore predefinito `Runs(...)`: le misure scelte dall'utente. Firme:
    [riferimento delle API](api.md).

Conviene aver letto prima [Il primo esperimento](first-experiment.md); questa pagina tratta solo le
differenze. Per usare un'analisi, vedere [Confrontare e analizzare le misure](../use/analyse.md).

```mermaid
flowchart LR
  A["Misure in ingresso"] --> B["Analisi"]:::plugin
  B --> C["Nuova misura"]:::made
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
  classDef made fill:#2563eb,stroke:#2563eb,color:#ffffff,font-weight:600
```

Le misure scelte dall'utente entrano come colonne; le righe emesse dall'analisi formano una nuova misura, che
si apre, si esporta, si rinomina e si cerca come ogni altra.

## Scrivere l'analisi più piccola {#smallest}

Questa legge le correnti più grandi di ogni misura ed emette una riga per misura. È un file intero, da mettere
in una cartella di plugin come per la curva IV.

```python
from nanoapp_sdk import Param, Plot, Runs, analysis, testing


@analysis(
    name="Corrente di picco",
    columns={"run": "", "vds": "V", "peak": "A"},
    plots=[Plot("vds", "peak")],
)
def peak(
    run,
    runs=Runs(vg="V", ids="A", vds=("V", None), min=1),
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

- `@analysis` sostituisce `@experiment`. `name`, `columns`, `plots`, `in_name`, `check` e `layout` hanno lo
  stesso significato; `columns` sono le colonne del risultato.
- `run` è il primo argomento, come sempre: emette righe, scrive il registro e riporta l'avanzamento. Ogni
  chiamata è un punto di controllo, quindi **Ferma**{.ui} funziona.
- Esattamente un altro argomento ha come valore predefinito `Runs(...)`; il nome è libero. Ogni altro
  argomento è un `Param`. Un argomento strumento viene rifiutato: un'analisi non tocca alcuno strumento.

Il file si aggiunge a `entries` in `pyproject.toml` e si esegue `python -m nanoapp_sdk sync`, come per un
esperimento.

## Dichiarare le colonne in ingresso {#columns}

```python
runs = Runs(vg="V", ids="A", vds=("V", None), min=1, max=None)
```

Ogni parola chiave è il nome con cui si legge la colonna; il suo valore è l'unità che deve misurare: `"V"`,
`"A"`, oppure `""` se non ne ha. `("V", None)` rende la colonna facoltativa. `min` e `max` limitano quante
misure l'utente può scegliere; `max=None` significa nessun limite superiore.

A decidere quali analisi l'app propone è l'unità, non il nome: **Analizza…**{.ui} elenca quelle le cui colonne
esistono, con l'unità giusta, in ogni misura selezionata. I nomi servono solo a preselezionare una colonna
nel modulo, vale la prima corrispondenza:

1. il nome esatto;
2. lo stesso nome senza badare alle maiuscole (`VG`);
3. lo stesso nome senza trattini bassi (`v_g`);
4. la colonna scelta l'ultima volta per questa analisi;
5. la prima colonna con l'unità giusta.

Le unità si confrontano dopo aver risolto i prefissi: una colonna in `mA` va bene per `"A"`. L'utente può
cambiare ogni scelta. Per essere scelte senza domande, le colonne si chiamano come nei plugin di questo
repository: `vg`, `vds`, `ids`, `ig`.

La funzione riceve unità SI, qualunque sia il prefisso della misura, come liste di numeri. Un buco nei dati è
`nan`.

## Leggere una misura {#input-run}

Ogni `r` in `runs` è un `InputRun` (in `nanoapp_sdk.analysis`):

| Nome | Che cos'è |
|---|---|
| `r["vg"]` | La colonna, come lista di numeri. Una colonna non dichiarata è un errore che elenca quelle dichiarate. |
| `r.has("vds")` | Se è arrivata una colonna facoltativa. |
| `r.name`, `r.id`, `r.sample` | Nome, numero e campione della misura (o `None`). |
| `r.parameters` | I parametri della misura, da nome a valore. |
| `r.units` | L'unità di ogni colonna dell'analisi. |
| `r.value("vds")` | L'unico valore di una grandezza: la colonna se tutti i suoi valori sono uguali, altrimenti il parametro della misura con quel nome, altrimenti `None`. |
| `len(r)` | Il numero di punti. |
| `r.segments("vg")` | Gli sweep della misura: vedi sotto. |

`r.value` è il motivo per cui `vds` è facoltativa qui sopra: una curva di trasferimento tiene Vds costante,
come colonna o come parametro, e in entrambi i casi la si trova.

## Tagliare una misura in sweep {#segments}

`r.segments("vg")` taglia una misura dove la colonna spazzata inverte il verso e restituisce una lista di
`Segment`:

- `seg.direction` è `"forward"` mentre la colonna sale, `"backward"` mentre scende.
- `seg.cycle` conta i segmenti forward da 1; un segmento backward ha il ciclo del forward che lo precede.
- `seg["vg"]` e `seg["ids"]` sono quel tratto di una colonna qualunque. `seg.start` e `seg.stop` sono i suoi
  indici nella misura (`stop` escluso), `len(seg)` la lunghezza, `seg.has(...)` come `r.has`.

??? note "Dettagli: quando un'inversione conta"
    Un passo più piccolo di un miliardesimo dell'intervallo della colonna non è un passo, quindi un punto
    ripetuto a un'inversione non crea un segmento. Una misura che va in un solo verso dà un solo segmento
    forward. Il punto di inversione appartiene al segmento che finisce lì. Un buco (`nan`) non inverte nulla.

Così le analisi FET leggono la transconduttanza, sweep per sweep:

```python
--8<-- "plugins/fet-analyses/fet_analyses.py:segments"
```

## Ricordare un campo per campione {#sample}

Un parametro che è una proprietà del campione, non dell'analisi, prende `remember="sample"`:

```python
length: float | None = Param(None, unit="m", label="Lunghezza del canale", remember="sample")
```

In un'analisi l'app conserva il valore per utente e campione, riempie il campo quando si sceglie di nuovo lo
stesso campione e salva ciò che è stato scritto quando si preme **Avvia**{.ui}. Il nome del campo ne è
l'identità: due analisi con un campo dello stesso nome ne condividono il valore. Un valore predefinito `None`
rende il campo facoltativo (annotato `float | None`); senza valore predefinito il modulo non parte finché il
campo non è compilato. Anche il `Param` di un esperimento accetta `remember="sample"`, ma oggi solo il modulo
di un'analisi lo compila.

`nanoapp_sdk.device` offre tre campi già pronti: `device.channel_length()` (m), `device.channel_width()` (m) e
`device.oxide_capacitance()` (F/m²). Ognuno è un `Param` con la sua unità, le etichette in inglese e in
italiano e `remember="sample"`, sotto l'intestazione **Device**. L'argomento deve avere il nome del campo
(`channel_length`, `channel_width` o `oxide_capacitance`); ogni altro nome viene rifiutato. L'analisi della
soglia li dichiara così:

```python
--8<-- "plugins/fet-analyses/fet_analyses.py:declaration"
```

Un'altra proprietà, come lo spessore di un film, è un `Param(None, unit="m", remember="sample")` a piacere.

??? note "Dettagli: misure di più campioni"
    La funzione viene chiamata una volta per ogni insieme di misure in ingresso i cui campi del campione hanno
    gli stessi valori, con quei valori come argomenti; righe, grafici e registro di tutte le chiamate finiscono
    nell'unico risultato. Con un solo campione, il caso comune, la chiamata è una. Se un insieme ha meno misure
    di `Runs(min=...)` o più di `Runs(max=...)`, l'analisi fallisce prima di ogni chiamata e il messaggio
    nomina il campione. La funzione si scrive per un solo insieme di misure.

## Emettere righe e grafici {#rows}

Le righe si emettono come in un esperimento: `run.emit(**row)` con esattamente le colonne dichiarate. La
perdita di gate, un'intera piccola analisi tratta da `fet-analyses`:

```python
--8<-- "plugins/fet-analyses/fet_analyses.py:leakage"
```

Quando qualcosa viene escluso, lo si dice con `run.log(...)`, così l'utente vede perché manca un numero.

I `plots` sono quelli di un esperimento: coppie `("x", "y")`, `Plot(..., log_y=True)`, `Plot(..., by="run")`
per una curva per ogni valore di una colonna. Per gli sweep c'è un'opzione in più: `Plot("vg", "gm",
by="run", directions=True)` taglia ogni curva dove `vg` inverte il verso, la parte di andata a tratto pieno e
quella di ritorno tratteggiata, ogni ciclo in una sfumatura del colore della curva. Funziona anche in un
esperimento, mentre è in corso.

## Collaudare un'analisi {#test}

`testing.run(analysis, runs=[...])` la esegue senza l'app. Ogni elemento di `runs` è un dizionario con le
`columns` come liste di numeri e, se servono, `name`, `parameters` e `sample`; oppure il risultato di un
`testing.run` precedente di un esperimento, i cui punti diventano le colonne.

```python
result = testing.run(
    peak,
    runs=[
        {
            "name": "S12",
            "columns": {"vg": [0.0, 1.0, 2.0], "ids": [1e-9, 3e-6, 2e-6]},
            "parameters": {"vds": 0.1},
        }
    ],
)
assert result.state == "done"
assert result.points == [{"run": "S12", "vds": 0.1, "peak": 3e-06}]
```

Il risultato è lo stesso oggetto di un esperimento; `points` sono le righe. I test di `fet-analyses`
alimentano le analisi con misure fatte dall'esperimento curva di trasferimento sul transistor simulato:

```python
--8<-- "plugins/fet-analyses/test_fet_analyses.py:feed"
```

e confrontano i numeri con ciò che è stato dato al modello:

```python
--8<-- "plugins/fet-analyses/test_fet_analyses.py:test"
```

Per misure salvate su disco, senza un test:

```sh
uv run python -m nanoapp_sdk run --runs percorso/misura-1 percorso/misura-2
```

Ogni cartella contiene `run.json` e `points.csv` (il CSV che **Esporta come CSV**{.ui} scrive nella cartella
`exports` di una misura: va copiato accanto a `run.json`). Il comando legge le colonne nominate
dall'analisi e stampa le righe. `--set NOME=VALORE` cambia un parametro, come per un esperimento.
`--field CARTELLA NOME=VALORE` imposta un campo del campione per la misura in quella cartella (ripetibile); le
misure con valori diversi vengono analizzate in chiamate separate. L'SDK non legge altri formati; la tabella
Parquet conservata dall'app richiede l'app, e da un checkout la legge `python -m nanoapp_core analyse`.

## Leggere l'esempio svolto: fet-analyses {#fet}

`plugins/fet-analyses/` nel repository ha quattro analisi per transistor a effetto di campo: **Tensione di
soglia**, **Transconduttanza e mobilità**, **Resistenza di uscita** e **Perdita di gate**.

- `fet_methods.py` contiene i numeri come semplici funzioni su array numpy, senza SDK, quindi si collaudano
  da sole.
- `fet_analyses.py` contiene le quattro dichiarazioni, sottili: ognuna legge `r["vg"]` e `r["ids"]` in
  array, chiama un metodo ed emette. Gli estratti qui sopra vengono da lì.
- `test_fet_analyses.py` le esegue sul transistor simulato, i cui valori veri sono noti: soglia entro 0,1 V,
  pendenza sotto soglia e mobilità entro il 10 %.

Un esperimento può suggerire analisi: l'esperimento curva di trasferimento dichiara
`@experiment(analyses=("Threshold voltage", "Transconductance and mobility", "Gate leakage"))`. I nomi sono
quelli delle analisi, e l'app le elenca per prime, sotto **Suggerite**{.ui}.

## Provarla nell'app {#app}

Il plugin si aggiunge come in [Il primo esperimento](first-experiment.md#sync-run). Si seleziona nella
schermata **Misure**{.ui} una misura che registra le colonne lette e si preme <kbd>Shift A</kbd>.
