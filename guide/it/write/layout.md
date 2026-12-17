# Colonne e grafici dai parametri

!!! abstract "In breve"
    Quando le colonne dipendono dalle scelte dell’utente, invece di indicare `columns=` e `plots=` nel decoratore si dà
    all’esperimento una funzione `layout(form)`, che restituisce `Layout(columns, plots)`. I grafici possono essere di
    tre tipi: più curve in funzione dello stesso `x`, una famiglia di curve (una per ogni valore di una colonna) e una
    mappa, `Map`, per gli sweep 2D. Le firme sono nel [riferimento delle API](api.md).

## Dichiarare le colonne in base ai parametri {#layout}

`layout(form)` riceve lo stesso modulo di `check`, con tutti i parametri, i ruoli scelti e le relative impostazioni. Il
lock-in sweep scrive una colonna per ogni sorgente e poi le letture, aggiunge la colonna del voltmetro solo se ne è
stato scelto uno e prepara grafici diversi a seconda che la misura sia un punto, una linea o una mappa:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:layout"
```

- `columns` e `plots` accettano gli stessi valori di `@experiment(columns=..., plots=...)`. Una colonna è un’unità di
  misura oppure `Column(unità, label=...)`. Va bene anche `Layout(columns)` da solo: in quel caso la misura ha una
  tabella ma nessun grafico.
- Si indica `layout` oppure `columns`, mai entrambi; con `layout`, anche `plots` va tolto dal decoratore.
- Un grafico può nominare solo colonne presenti in `columns`: un nome sconosciuto viene rifiutato prima della misura, e
  il messaggio lo riporta. Il nome `elapsed` resta riservato.

La funzione viene eseguita a ogni controllo del modulo, ed è per questo che sotto i campi può comparire "Scrive: gate, X,
Y"; viene eseguita ancora una volta quando la misura parte, e da quel momento l’esperimento deve emettere esattamente
quelle colonne. La registrazione della misura conserva quanto restituito dal layout, quindi il CSV, i grafici in diretta
e l’esportazione usano le stesse colonne.

Come `check`, anche `layout` gira nel worker del plugin mentre l’utente scrive: deve quindi essere rapida e non aprire né
file né strumenti. Per provarla senza l’app c’è `testing.layout`, descritto nella pagina sui [test](testing.md).

## Disegnare più curve nello stesso grafico {#curves}

`Plot(x, [y1, y2])` disegna più colonne in funzione di `x`, con una legenda: `Plot("gate", ["X", "Y"])`, ad esempio,
traccia X e Y in funzione di gate, e dalla legenda l’utente può nascondere una curva. Con `log_x=True` e `log_y=True` si
usa il valore assoluto dei dati sull’asse corrispondente. Una semplice coppia come `("gate", "R")` equivale a un grafico
con una sola curva.

## Disegnare una famiglia di curve {#families}

`Plot(x, y, by=colonna)` disegna una curva di `y` in funzione di `x` per ogni valore della colonna `by`, e in legenda
ciascuna curva prende come nome il proprio valore. L’esperimento Pulse check, ad esempio, traccia una curva di corrente
per ogni valore di bias:

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulse-check/pulse_check.py:declaration"
```

Qui `Plot("gate", "current", by="bias")` si trova nel decoratore, ma lo si può restituire anche da un layout. `by` non si
può combinare con un elenco di colonne y e non può indicare né `x` né `y`.

Un grafico mostra al massimo 200 curve. Quelle in più vengono raccolte in un’unica curva grigia, che sullo schermo si
chiama **Altri**{.ui} e nell’immagine esportata `others (N)`, dove N è il numero di valori che raccoglie: in questo modo
nessuna riga va persa.

## Disegnare una mappa {#maps}

Per uno sweep 2D, `Map(x, y, z)` disegna la colonna `z` come celle colorate su una griglia di `x` e `y`. Le tre colonne
devono essere diverse. Il lock-in sweep, come si vede nel layout riportato sopra, restituisce due mappe quando ha un asse
esterno.

- Ogni cella resta vuota finché non arriva il suo punto, in qualunque ordine arrivino i punti (anche con uno sweep a
  serpentina), così la mappa si riempie man mano che la misura procede. Una misura può avere più mappe (R, X, Y, fase),
  e la scheda del grafico le mostra tutte. Passando con il mouse su una cella se ne leggono x, y e z.
- `xs` e `ys` elencano i valori della griglia nell’ordine in cui compaiono sugli assi. Se mancano, la griglia viene
  costruita a partire dai punti, man mano che arrivano. Conviene indicarli quando lo sweep è noto, perché in questo caso
  le celle vuote vengono disegnate fin dall’inizio: da sola, l’app non può distinguere le celle ancora da misurare da
  quelle che non esistono.
- `scale` può valere `"linear"` (il valore predefinito), `"log"` per valori che coprono più decadi oppure `"symmetric"`
  per valori con segno, come X, Y o una fase, in modo che lo zero resti al centro.
- `label`, un testo o un testo per lingua, è l’etichetta della barra dei colori.

## Mettere i parametri nel nome della misura {#in-name}

Con `in_name=("vds",)` nel decoratore, i parametri indicati vengono aggiunti al nome della cartella della misura: così,
nel gestore dei file, si distinguono le misure che differiscono solo per `vds`. Ogni nome deve corrispondere a un
parametro della funzione (non a un `File`) e comparire una sola volta.

## Che cosa contiene l’esportazione {#export}

Da una misura, **Esporta come…**{.ui} permette di scegliere **Esporta come CSV**{.ui} o **Esporta come Feather**{.ui}, che
scrivono le colonne restituite dal layout, oppure **Esporta come PNG**{.ui}, che produce un’immagine in qualità di stampa
per ogni grafico, famiglia e mappa dichiarati dalla misura. Una mappa mantiene la scala di colore dichiarata: quella
scelta sullo schermo serve solo a visualizzarla e non viene salvata.

Avanti: [provare il plugin](testing.md) senza l’app.
