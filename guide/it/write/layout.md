# Colonne e grafici dai parametri

!!! abstract "In breve"
    Quando le colonne dipendono dalle scelte dell’utente, invece di indicare `columns=` e `plots=` nel decoratore si dà
    all’esperimento una funzione `layout(form)`, che restituisce `Layout(columns, plots)`: colonne e grafici seguono
    così le risposte dell’utente. I grafici e le loro opzioni sono in [I grafici](plots.md). Le firme sono nel [riferimento delle API](api.md).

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

## Disegnare i grafici {#plots}

`Plot`, `Map`, famiglie, due assi, intervalli, colori e il resto sono in [I grafici, opzione per opzione](plots.md). Un
layout può restituirne uno qualsiasi; [Grafici che seguono una risposta del modulo](plots.md#follow) ne mostra uno.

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
