# I grafici, opzione per opzione

!!! abstract "In breve"
    Un grafico è `Plot(x, y, ...)`, una mappa è `Map(x, y, z, ...)`. Si indicano in `@experiment(plots=[...])` oppure si
    restituiscono da una [`layout(form)`](layout.md). Una semplice coppia `("gate", "R")` è un grafico senza opzioni.
    Le opzioni si danno sempre per nome. Un grafico può nominare solo colonne dichiarate dall’esperimento; un’opzione
    sbagliata viene rifiutata quando il file si carica, con il suo nome e il suo valore. Le firme sono nel [riferimento
    delle API](api.md).

## Un grafico con quasi tutte le opzioni {#example}

La misura a impulsi disegna la tensione pulsata e la corrente di drain su due assi y, una curva per ogni ripetizione,
sugli ultimi 300 punti:

```python
--8<-- "plugins/pulses/pulses/plots.py:plots"
```

`LAST` vale 300 e `_t(en, it)` produce `{"en": en, "it": it}`, un testo in due lingue; entrambi sono definiti in cima a quel file.

Le stesse opzioni compaiono sullo schermo come interruttori e legende: [Una misura](../use/run.md#curves).

## Quali colonne {#columns}

| Opzione | Che cosa fa |
|---|---|
| `y` | Una colonna, o un elenco di colonne diverse: `Plot("gate", ["X", "Y"])` disegna più curve con una legenda. L’utente può nasconderne una. |
| `by` | Una colonna: una curva di `y` per ogni suo valore, cioè una famiglia. Non si combina con un elenco in `y` e non può essere né `x` né `y`. |
| `y2` | Una colonna, o un elenco, disegnata su un asse a destra. Non può essere `x`, `y`, `by` o `leg`. |
| `leg` | Una colonna che per ogni punto vale `"up"` o `"back"`. La scheda del grafico offre allora **Andata**{.ui} e **Ritorno**{.ui}, e ogni grafico che nomina la colonna disegna solo il tratto scelto. Se nella misura nessun punto ha un valore, la scelta non compare. |
| `directions=True` | Una curva per ogni verso dello sweep, disegnate separate. |

## Più curve nello stesso grafico {#curves}

`Plot(x, [y1, y2])` disegna più colonne in funzione di `x`: `Plot("gate", ["X", "Y"])` traccia X e Y in funzione di
gate. Una coppia come `("gate", "R")` è un grafico con una sola curva. Per curve di grandezza molto diversa se ne
mettono alcune sull’asse di destra con `y2`.

![Due curve su un asse logaritmico, con la legenda a destra](../assets/pictures/run-curves.png)

## Una famiglia di curve {#families}

`Plot(x, y, by=colonna)` disegna una curva di `y` in funzione di `x` per ogni valore della colonna `by`; in legenda
ogni curva prende il nome del proprio valore. L’esperimento Pulse check traccia una curva di corrente per ogni valore
di bias:

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulse-check/pulse_check.py:declaration"
```

Un grafico mostra al massimo 200 curve. Le altre vengono raccolte in un’unica curva grigia, che sullo schermo si chiama
**Altri**{.ui} e nell’immagine esportata `others (N)`, dove N è il numero di valori che raccoglie: nessuna riga va
persa.

![Una caratteristica di uscita: una curva per ogni tensione di gate](../assets/pictures/run-family.png)

## Gli assi {#axes}

| Opzione | Che cosa fa |
|---|---|
| `log_x`, `log_y` | Con `True` l’asse mostra il logaritmo del valore assoluto. La colonna deve contenere numeri: con testo o `True`/`False` la misura fallisce. `log_y` vale anche per `y2`. |
| `x_range`, `y_range`, `y2_range` | `(minimo, massimo)`: l’asse tiene quell’intervallo. Due numeri finiti, il primo minore del secondo, e sopra 0 su un asse logaritmico. Il grafico ha allora **Adatta ai dati**{.ui}. |
| `title` | Il titolo del grafico. |
| `x_title`, `y_title`, `y2_title` | I titoli degli assi. `y2_title` e `y2_range` richiedono `y2`. |

Un titolo è un testo, oppure un testo per lingua con `"en"` sempre presente: `title={"en": "Gate sweep", "it": "Sweep di
gate"}`. Si veda [Etichette nelle lingue](languages.md).

## L’aspetto {#looks}

| Opzione | Che cosa fa |
|---|---|
| `style` | `"line"` (predefinito), `"points"` o `"both"`. |
| `colors` | `{colonna: nome}`, con un nome fra `blue`, `green`, `red`, `orange`, `purple`, `grey`. La colonna deve essere una di quelle disegnate. |
| `lines` | Sottili linee tratteggiate di riferimento: `Ref(y=0)` oppure `Ref(x=1.5, label="V_th")`. Un `Ref` ha uno solo fra `x` e `y`, un numero finito; `label` è un testo o un testo per lingua. |

## Gli interruttori {#switches}

| Opzione | Che cosa fa |
|---|---|
| `last` | Un numero intero di 2 o più. Il grafico ha **Ultimi punti**{.ui} con quel numero: se è attivo, disegna solo quegli ultimi punti e scorre. |
| `start` | Gli interruttori che partono attivi: `start={"log_y": True, "last": True}`. Chiavi: `log_x`, `log_y`, `last` (richiede `last=`) e `fit` (richiede un intervallo). Ogni altra chiave è rifiutata. |

## Disegnare una mappa {#maps}

Per uno sweep 2D, `Map(x, y, z)` disegna la colonna `z` come celle colorate su una griglia di `x` e `y`. Le tre colonne
devono essere diverse. Il lock-in sweep restituisce due mappe quando ha un asse esterno (si veda [il
layout](layout.md#layout)).

- Ogni cella resta vuota finché non arriva il suo punto, in qualunque ordine, anche con uno sweep a serpentina. Una
  misura può avere più mappe (R, X, Y, fase), e la scheda del grafico le mostra tutte. Passando con il mouse su una
  cella se ne leggono x, y e z.
- `xs` e `ys` elencano i valori della griglia in ordine strettamente crescente (niente ripetizioni; uno sweep in discesa si disegna su un asse crescente: `sorted(set(values))`). Se mancano, la griglia viene
  costruita dai punti, man mano che arrivano. Conviene indicarli quando lo sweep è noto: le celle vuote sono disegnate
  fin dall’inizio. L’app non può distinguere le celle ancora da misurare da quelle che non esistono.
- `scale` può valere `"linear"` (predefinito), `"log"` per valori su più decadi oppure `"symmetric"` per valori con
  segno, come X, Y o una fase, così lo zero resta al centro.
- `label`, un testo o un testo per lingua, è l’etichetta della barra dei colori.
- `leg` vale come per `Plot`: la mappa disegna solo il tratto scelto.

![Una mappa che si riempie, con la barra dei colori a destra](../assets/pictures/run-map.png)

## Grafici che seguono una risposta del modulo {#follow}

I grafici si fissano nel decoratore. Se dipendono da ciò che l’utente ha scelto, si restituiscono da `layout(form)`. I
grafici della misura a impulsi nominano la tensione che viene pulsata, gate o drain, e il titolo la segue:

```python
--8<-- "plugins/pulses/pulses/plots.py:layout"
```

`form.pulsed` è la risposta al campo **Canale a impulsi**. Se la risposta cambia, cambiano subito, prima della misura,
i grafici, i loro titoli e le colonne che disegnano. Il resto sulla funzione, colonne comprese: [Colonne e grafici dai
parametri](layout.md).

Avanti: [provare il plugin](testing.md) senza l’app.
