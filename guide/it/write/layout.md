# Colonne e grafici dai parametri

!!! abstract "In breve"
    Quando le colonne dipendono dalle scelte dell'utente, all'esperimento si dà una funzione `layout(form)` al
    posto di `columns=` e `plots=` nel decoratore. Restituisce `Layout(columns, plots)`. I grafici sono di
    tre tipi: più curve in funzione di un solo `x`, una famiglia di curve per i valori di una colonna, e una
    `Map` per gli sweep 2D. Firme: [riferimento delle API](api.md).

## Dichiarare le colonne dai parametri {#layout}

`layout(form)` riceve lo stesso modulo di `check`: ogni parametro, i ruoli scelti e le loro impostazioni.
Lo sweep lock-in scrive una colonna per sorgente, poi le letture, una colonna del voltmetro solo se ne è
stato scelto uno, e grafici diversi per un punto, una linea e una mappa:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:layout"
```

- `columns` e `plots` accettano ciò che accettano `@experiment(columns=..., plots=...)`. Una colonna è
  un'unità, oppure `Column(unità, label=...)`. `Layout(columns)` da solo va bene: la misura ha una tabella e
  niente da disegnare.
- Si dà `layout` oppure `columns`, non entrambi. Con `layout` si lascia fuori anche `plots` dal decoratore.
- Un grafico può nominare solo colonne presenti in `columns`; una sconosciuta viene rifiutata prima della
  misura, con il suo nome. `elapsed` resta riservato.

Il layout gira a ogni controllo del modulo, così il modulo può mostrare "Scrive: gate, X, Y" sotto i campi, e
ancora una volta all'avvio; l'esperimento deve allora emettere esattamente quelle colonne. La registrazione
conserva ciò che il layout ha restituito, quindi CSV, grafici in diretta ed esportazione usano le stesse
colonne.

Gira nel worker del plugin, come `check`, mentre l'utente scrive: deve essere veloce e non aprire file né
strumenti. Per provarlo senza l'app, vedere `testing.layout` in [Collaudo](testing.md).

## Disegnare più curve in un grafico {#curves}

`Plot(x, [y1, y2])` disegna più colonne in funzione di `x`, con una legenda: `Plot("gate", ["X", "Y"])`
disegna X e Y in funzione di gate, e l'utente può nascondere una curva dalla legenda. `log_x=True` e
`log_y=True` prendono il valore assoluto di ciascun asse. Una semplice coppia `("gate", "R")` è un grafico a
una curva.

## Disegnare una famiglia di curve {#families}

`Plot(x, y, by=colonna)` disegna una curva di `y` in funzione di `x` per ogni valore della colonna `by`, con
quel valore come nome in legenda. L'esperimento degli impulsi disegna una curva di corrente per ogni valore
di bias:

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulses/pulses.py:declaration"
```

Qui `Plot("gate", "current", by="bias")` sta nel decoratore; può restituirlo anche un layout. `by` non può
andare con un elenco di colonne y e non può nominare `x` né `y`.

Un grafico mostra al massimo 24 curve. Le altre si riuniscono in un'unica curva grigia, **Altri**{.ui} sullo
schermo e `others (N)` nell'immagine esportata (N è il numero di valori che contiene), così nessuna riga va
persa.

## Disegnare una mappa {#maps}

`Map(x, y, z)` disegna la colonna `z` come celle colorate su una griglia di `x` e `y`, per uno sweep 2D. Le
tre colonne devono essere diverse. Lo sweep lock-in restituisce due mappe quando ha un asse esterno (vedere
il layout qui sopra).

- Una cella resta vuota finché non arriva il suo punto, in qualsiasi ordine, anche a serpentina: la mappa si
  riempie mentre la misura procede. Una misura può avere più mappe (R, X, Y, fase); la scheda del grafico le
  mostra tutte. Passando sopra una cella si vedono i suoi x, y e z.
- `xs` e `ys` elencano i valori della griglia nell'ordine in cui gli assi li mostrano. Senza, la griglia si
  costruisce con i punti che arrivano. Vanno dati quando lo sweep è noto: le celle vuote si disegnano allora
  fin dall'inizio. L'app non sa distinguere le celle ancora da venire da quelle che non esistono.
- `scale` è `"linear"` (predefinito), `"log"` per valori che coprono più decadi, oppure `"symmetric"` per
  valori con segno come X, Y o una fase, così lo zero resta al centro.
- `label` è un testo, o un testo per lingua, per la barra dei colori.

## Mettere parametri nel nome della misura {#in-name}

`in_name=("vds",)` nel decoratore aggiunge quei parametri al nome della cartella della misura, così misure
che differiscono solo per `vds` si distinguono nel gestore file. Ognuno deve essere un parametro della
funzione (non un `File`) e comparire una sola volta.

## Che cosa scrive l'esportazione {#export}

**Esporta come…**{.ui} su una misura scrive **Esporta come CSV**{.ui} o **Esporta come Feather**{.ui} con le
colonne restituite dal layout, oppure **Esporta come PNG**{.ui}: un'immagine in qualità di stampa per ogni
grafico, famiglia e mappa dichiarati dalla misura. Una mappa mantiene la scala di colore dichiarata; la
scala scelta sullo schermo è solo una vista e non viene salvata.

Avanti: [collaudare](testing.md) senza l'app.
