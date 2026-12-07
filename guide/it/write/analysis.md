# Scrivere un'analisi

Un'analisi è un esperimento che legge misure già fatte invece di strumenti. Ha lo stesso modulo, emette righe
e dichiara grafici nello stesso modo, e ciò che lascia è una misura: la apri, la esporti, la rinomini e la cerchi come qualunque misura.
Leggi prima [Il tuo primo esperimento](first-experiment.md); questa pagina dice solo che cosa cambia.

Per usare un'analisi, vedi [Confrontare e analizzare le misure](../use/analyse.md).

## L'analisi più piccola {#smallest}

Questa legge le correnti più grandi di ogni misura che riceve ed emette una riga per misura. È un file intero; mettilo
in una cartella di plugin come hai fatto per la curva IV.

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

Che cosa cambia rispetto a un esperimento:

- `@analysis` al posto di `@experiment`. `name`, `columns`, `plots`, `in_name`, `check` e `layout` significano la stessa cosa. `columns` sono
  le colonne del risultato.
- Il primo argomento è `run`, come sempre. Emette righe, scrive il registro e riporta l'avanzamento. Ogni chiamata è un punto di controllo,
  quindi **Ferma**{.ui} funziona.
- Esattamente un altro argomento ha un valore predefinito `Runs(...)`. Sono le misure scelte dall'utente. Il nome lo scegli tu.
- Ogni altro argomento è un `Param`, come in un esperimento. Un argomento strumento viene rifiutato: un'analisi non tocca
  nessuno strumento.

Aggiungi il file a `entries` in `pyproject.toml` ed esegui `python -m nanoapp_sdk sync`, come per un esperimento.

## Le colonne in ingresso {#columns}

```python
runs = Runs(vg="V", ids="A", vds=("V", None), min=1, max=None)
```

`Runs` elenca le colonne che leggi. Ogni parola chiave è il nome con cui la leggi, e il suo valore è l'unità che deve misurare:
`"V"`, `"A"`, oppure `""` per una colonna senza unità. `("V", None)` rende la colonna facoltativa: una misura può non averla. `min` e
`max` limitano quante misure l'utente può scegliere; `max=None` vuol dire nessun limite superiore.

È l'unità, non il nome, a decidere quali analisi l'app offre per una selezione: **Analizza…**{.ui} elenca solo quelle le cui
colonne esistono, con l'unità giusta, in ogni misura selezionata. Quindi i nomi delle tue colonne non devono coincidere con quelli dell'esperimento.
Servono solo ad aiutare l'app a preselezionare una colonna nel modulo:

1. la colonna della misura con il nome esatto,
2. altrimenti lo stesso nome senza badare alle maiuscole (`VG`),
3. altrimenti lo stesso nome senza trattini bassi (`v_g`),
4. altrimenti la colonna che l'utente ha scelto l'ultima volta per questa analisi,
5. altrimenti la prima colonna con l'unità giusta.

Le unità si confrontano dopo aver risolto i prefissi: una colonna in `mA` va bene per `"A"`. L'utente può cambiare ogni scelta nel modulo. Per
essere scelte senza domande, chiama le colonne come i plugin di questo repository: `vg`, `vds`, `ids`, `ig`.

Alla funzione arrivano unità SI, qualunque sia il prefisso della misura, come liste di numeri. Un buco nei dati è `nan`.

## Una misura {#input-run}

Ogni `r` in `runs` è un `InputRun`:

| Nome | Che cos'è |
|---|---|
| `r["vg"]` | La colonna, come lista di numeri. Una colonna che non hai dichiarato è un errore che elenca le colonne che hai. |
| `r.has("vds")` | Se è arrivata una colonna facoltativa. |
| `r.name`, `r.id`, `r.sample` | Il nome della misura, il suo numero e il suo campione (o `None`). |
| `r.parameters` | I parametri della misura, da nome a valore. |
| `r.units` | L'unità di ogni colonna dell'analisi. |
| `r.value("vds")` | L'unico valore di una grandezza: la colonna se tutti i suoi valori sono uguali, altrimenti il parametro della misura con quel nome, altrimenti `None`. |
| `len(r)` | Il numero di punti. |
| `r.segments("vg")` | Gli sweep della misura: vedi sotto. |

`r.value` è il motivo per cui `vds` è facoltativa qui sopra: una curva di trasferimento tiene Vds costante, come colonna o come parametro, e si trova in entrambi i casi.

## Sweep di andata e ritorno {#segments}

`r.segments("vg")` taglia una misura dove la colonna spazzata inverte il verso. Restituisce una lista di `Segment`:

- `seg.direction` è `"forward"` mentre la colonna sale e `"backward"` mentre scende.
- `seg.cycle` conta i segmenti forward da 1; un segmento backward ha il ciclo del forward che lo precede.
- `seg["vg"]` e `seg["ids"]` sono quel tratto di una colonna qualunque. `seg.start` e `seg.stop` sono i suoi indici nella misura (`stop`
  escluso), `len(seg)` la sua lunghezza e `seg.has(...)` come `r.has`.

Un passo più piccolo di un miliardesimo dell'intervallo della colonna non è un passo, quindi un punto ripetuto a un'inversione non crea un segmento.
Una misura che va in un solo verso dà un solo segmento, forward. Il punto di inversione appartiene al segmento che finisce lì. Un buco
(`nan`) non inverte nulla. Così si legge la transconduttanza delle analisi FET, sweep per sweep:

```python
--8<-- "plugins/fet-analyses/fet_analyses.py:segments"
```

## Campi ricordati per campione {#sample}

Un parametro il cui valore è una proprietà del campione, non dell'analisi, si scrive con `remember="sample"`:

```python
length: float | None = Param(None, unit="m", label="Lunghezza del canale", remember="sample")
```

L'app conserva il valore per ogni utente e campione, e riempie il campo la volta dopo che si sceglie lo stesso campione; salva quello che
l'utente ha scritto quando preme **Avvia**{.ui}. Il nome del campo è la sua identità: due analisi che danno lo stesso nome a un campo
ne condividono il valore. Un valore predefinito `None` rende il campo facoltativo (annotalo `float | None`); senza valore predefinito il modulo non parte
finché non è compilato.

Tre campi sono già pronti in `nanoapp_sdk.device`: `device.channel_length()` (metri), `device.channel_width()` (metri) e
`device.oxide_capacitance()` (F/m²). Ognuno è un `Param` con la sua unità, l'etichetta in inglese e in italiano e
`remember="sample"`, sotto un'intestazione **Device**. L'argomento deve avere il nome del campo: `channel_length`, `channel_width`
o `oxide_capacitance`; ogni altro nome viene rifiutato. La nostra analisi della soglia li dichiara così:

```python
--8<-- "plugins/fet-analyses/fet_analyses.py:declaration"
```

Se le misure vengono da più campioni, questi campi hanno un valore per ogni campione. La funzione viene chiamata una volta per ogni insieme di
misure in ingresso i cui campi del campione hanno gli stessi valori, con quei valori come argomenti, e righe, grafici e registro
di tutte le chiamate finiscono nell'unico risultato. Con un solo campione, il caso comune, viene chiamata una volta. Se un insieme ha meno misure di `Runs(min=...)` o più di
`Runs(max=...)`, l'analisi fallisce prima di ogni chiamata, e il messaggio nomina il campione. Non scrivi nulla per questo: scrivi la
funzione per un solo insieme di misure.

Un'altra proprietà, come lo spessore di un film, è un tuo `Param(None, unit="m", remember="sample")`.

## Righe e grafici {#rows}

Emetti righe come in un esperimento: `run.emit(**row)` con esattamente le colonne dichiarate. Un'analisi piccola e intera, la perdita di gate, com'è
in `fet-analyses`:

```python
--8<-- "plugins/fet-analyses/fet_analyses.py:leakage"
```

Quando qualcosa viene lasciato fuori, dillo con `run.log(...)`, così l'utente vede perché manca un numero.

I `plots` sono quelli di un esperimento: coppie `("x", "y")`, `Plot(..., log_y=True)`, `Plot(..., by="run")` per una curva per ogni valore
di una colonna. Un'opzione in più serve per gli sweep: `Plot("vg", "gm", by="run", directions=True)` disegna ogni curva tagliata dove `vg` inverte il verso,
la parte di andata a tratto pieno e quella di ritorno tratteggiata, ogni ciclo in una sfumatura del colore della curva. Funziona uguale in un esperimento, mentre va.

## Collaudarla {#test}

`testing.run(analysis, runs=[...])` la esegue senza l'app. Ogni elemento di `runs` è un dizionario con le `columns` come liste di numeri e, se
servono, `name`, `parameters` e `sample`; oppure è il risultato di un `testing.run` precedente di un esperimento, i cui punti diventano le colonne.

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

Il risultato è lo stesso oggetto di un esperimento: `points` sono le righe. I test di `fet-analyses` alimentano le
analisi con misure fatte dallo stesso esperimento curva di trasferimento, sul transistor simulato:

```python
--8<-- "plugins/fet-analyses/test_fet_analyses.py:feed"
```

e controllano i numeri contro quello che è stato dato al modello:

```python
--8<-- "plugins/fet-analyses/test_fet_analyses.py:test"
```

Per provare un'analisi su misure salvate su disco, senza un test:

```sh
uv run python -m nanoapp_sdk run --runs percorso/misura-1 percorso/misura-2
```

Ogni cartella deve contenere `run.json` e `points.csv` (il CSV che **Esporta come CSV**{.ui} scrive nella cartella `exports` di una misura:
copialo accanto a `run.json`). Il comando legge le colonne che l'analisi nomina, per nome, e stampa le righe. `--set NOME=VALORE`
cambia un parametro, come per un esperimento. L'SDK non legge altri formati; la tabella Parquet che conserva l'app
richiede l'app: da un checkout la legge `python -m nanoapp_core analyse`.

## L'esempio: fet-analyses {#fet}

`plugins/fet-analyses/` nel repository ha quattro analisi per transistor a effetto di campo: **Tensione di soglia**, **Transconduttanza e
mobilità**, **Resistenza di uscita** e **Perdita di gate**. Leggilo come esempio svolto.

- `fet_methods.py` contiene i numeri, come semplici funzioni su array numpy, senza SDK, quindi si collaudano da sole.
- `fet_analyses.py` contiene le quattro dichiarazioni, sottili: ognuna legge `r["vg"]` e `r["ids"]` in array, chiama un metodo ed emette.
  Gli estratti qui sopra vengono da lì.
- `test_fet_analyses.py` le esegue su un transistor simulato, `nanoapp_sdk._simfet.FetModel`, i cui valori veri sono noti,
  e confronta: la soglia entro 0,1 V, la pendenza sotto soglia e la mobilità entro il 10 %.

L'esperimento curva di trasferimento del repository suggerisce le tre analisi che leggono le sue misure, con
`@experiment(analyses=("Threshold voltage", "Transconductance and mobility", "Gate leakage"))`: i nomi sono quelli delle
analisi, e l'app le elenca per prime sotto **Suggerite**{.ui}.

## Provarla nell'app {#app}

Aggiungi il plugin come in [Il tuo primo esperimento](first-experiment.md#sync-run) (la sezione **Plugin**{.ui} delle **Impostazioni**{.ui}, **Aggiungi da una cartella…**{.ui}).
Fai una misura di un esperimento che registra le colonne che leggi, selezionala nella schermata **Misure**{.ui} e premi <kbd>Shift A</kbd>.
