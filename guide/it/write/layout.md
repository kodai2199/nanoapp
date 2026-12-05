# Colonne e grafici dai parametri

Finora il tuo esperimento dichiarava colonne e grafici nel decoratore, una volta per tutte. Quando le
colonne dipendono da ciò che l'utente ha scelto, dai all'esperimento una funzione `layout`. Restituisce
le colonne e i grafici per questi parametri. Questa pagina mostra anche ogni tipo di grafico.

## Una funzione layout {#layout}

`layout(form)` riceve lo stesso modulo di `check`: ogni parametro, i ruoli scelti e le loro
impostazioni. Restituisce `Layout(columns, plots)`. Lo sweep lock-in scrive una colonna per ogni
sorgente, poi le letture, una colonna del voltmetro solo se ne è stato scelto uno, e grafici diversi
per un punto, una linea e una mappa:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:layout"
```

- `columns` e `plots` prendono ciò che prendono `@experiment(columns=..., plots=...)`, nelle stesse
  forme. Una colonna è un'unità, oppure `Column(unità, label=...)`.
- Dai `layout` oppure `columns`, non tutti e due. Con `layout` lascia fuori anche `plots` dal
  decoratore: i grafici vanno in `Layout(columns, plots=[...])`.
- `Layout(columns)` da solo, senza grafici, va bene: la misura ha una tabella e niente da disegnare.
- Una colonna nominata da un grafico deve stare in `columns`. Un layout che nomina una colonna
  sconosciuta viene rifiutato prima che la misura parta, con un messaggio che dice quale.
- `elapsed` resta riservato, come prima.

Quando gira:

- A ogni controllo del modulo, così il modulo può dire "Scrive: gate, X, Y" sotto i campi, le
  colonne che questa misura scriverà.
- Un'altra volta quando la misura parte. Il tuo esperimento deve allora emettere esattamente
  queste colonne.
- La registrazione della misura conserva ciò che il layout ha restituito, così il CSV, i grafici in
  diretta e l'esportazione usano le stesse colonne.

Perché una funzione e non una regola: le colonne prendono il nome dai canali scelti dall'utente, e
un elenco di sorgenti dà ogni volta un elenco diverso di colonne.

Il layout gira nel worker del plugin, come `check`, e deve essere veloce: gira mentre l'utente
scrive. Non aprirci file né strumenti.

## Più curve in un grafico {#curves}

`Plot(x, [y1, y2])` disegna più colonne in funzione di `x` in un solo grafico, con una legenda:

- `Plot("gate", ["X", "Y"])` disegna X e Y in funzione di gate.
- L'utente può nascondere una curva dalla legenda.
- `log_x=True` e `log_y=True` funzionano ancora; ogni asse è disegnato sul valore assoluto.
- Una semplice coppia `("gate", "R")` è ancora un grafico con una curva.

## Una famiglia di curve {#families}

`Plot(x, y, by=colonna)` disegna una curva di `y` in funzione di `x` per ogni valore della colonna
`by`. L'esperimento degli impulsi la usa per disegnare una curva di corrente per ogni valore di
bias:

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulses/pulses.py:declaration"
```

Qui `Plot("gate", "current", by="bias")` sta nel decoratore, ma anche un layout può restituirlo.

- `by` non può andare con un elenco di colonne y, e non può nominare `x` né `y`.
- Un grafico mostra al massimo 24 curve. Oltre, le altre vengono riunite in un'unica curva grigia
  **Altri**{.ui} sullo schermo, che nell'immagine esportata diventa `others (N)` (N è quanti valori
  contiene), quindi nessuna riga va persa.
- Ogni curva ha in legenda il nome del suo valore.

## Una mappa {#maps}

`Map(x, y, z)` disegna la colonna `z` come celle colorate su una griglia di `x` e `y`: una
variazione in 2D. Le tre colonne devono essere diverse. Lo sweep lock-in restituisce due mappe
quando ha un asse esterno, nel layout qui sopra:

- Una cella resta vuota finché non arriva il suo punto. I punti possono arrivare in qualsiasi
  ordine, anche a serpentina, quindi la mappa si riempie mentre la misura va avanti.
- `xs` e `ys` elencano i valori della griglia, nell'ordine in cui gli assi li mostrano. Senza, la
  griglia si costruisce con i punti che arrivano. Dalli quando conosci la griglia: allora le celle
  vuote sono disegnate fin dall'inizio.
- `scale` è `"linear"` (il predefinito), `"log"` o `"symmetric"`. I colori seguono i dati: log per
  valori che coprono più decadi, symmetric per valori con segno come X, Y o una fase, così lo zero
  resta al centro.
- `label` è un testo, o un testo per lingua, per la barra dei colori.
- Una misura può avere più mappe, per esempio R, X, Y e fase. La scheda del grafico le mostra tutte.
- Passando sopra una cella si vedono i suoi x, y e z.

Perché `xs` e `ys` li dai tu: conosci la variazione, e l'app non sa distinguere le celle che devono
ancora arrivare da quelle che non esistono.

## Esportare {#export}

**Esporta come…**{.ui} sulla misura scrive i dati come **Esporta come CSV**{.ui} o
**Esporta come Feather**{.ui}, con le colonne che il tuo layout ha restituito, oppure
**Esporta come PNG**{.ui}: un'immagine per ogni grafico, famiglia e mappa che la misura dichiara, in
qualità di stampa. Una mappa tiene la scala dei colori che hai dichiarato: quella scelta
dall'utente sullo schermo è solo una vista e non viene salvata.

## Che cosa resta fuori {#limits}

L'SDK ti dà colonne, grafici e mappe. Queste cose restano fuori, per ora:

- Un plugin non porta finestre sue: niente QML. Quello che un plugin dichiara viene disegnato in
  ogni lingua e tema, e non può rompere l'app.
- Un plugin non può chiedere qualcosa all'utente nel mezzo di una misura. I punti di attesa della
  coda lo fanno tra una misura e l'altra.
- Niente grafici 3D. Una mappa mostra gli stessi dati in modo più leggibile. Saranno aggiunti il
  giorno in cui un plugin ne avrà bisogno.
- Conversioni, un ordine a serpentina, un asse di frequenza e la lettura di un file CSV sono codice
  tuo, nel plugin. L'SDK non ha un aiuto per queste cose finché un secondo plugin non ne ha bisogno
  di uno uguale.
- Una tabella di punti per ogni misura: un intero array per ogni punto, per esempio uno spettro, non
  è supportato.
- Un secondo asse y a destra non è ancora supportato.

Avanti: [collaudalo](testing.md) senza l'app.
