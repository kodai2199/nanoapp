# Il tuo primo esperimento

Scriverai una curva IV: imposti una tensione, aspetti un attimo, leggi la corrente e ripeti per
un elenco di tensioni. L'app disegna la corrente in funzione della tensione man mano che arrivano i
punti. L'esperimento intero è una funzione con una decina di righe di logica.

Prima ti serve `uv`: vedi [Un plugin è una cartella](index.md#uv). Ogni comando qui sotto va
eseguito in un terminale dentro la cartella del plugin.

## Preparare la cartella {#folder}

Crea una cartella vuota di nome `iv-curve` ed entraci.

```sh
mkdir iv-curve
cd iv-curve
```

Mettici un file di nome `pyproject.toml`:

```toml
[project]
name = "iv-curve"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = ["nanoapp-sdk>=0.6,<0.7"]

[dependency-groups]
dev = ["pytest>=8"]

[tool.uv]
package = false

[tool.pytest.ini_options]
pythonpath = ["."]

[tool.nanoapp]
entries = ["iv_curve:iv_curve"]
```

Cosa dice ogni parte:

- `name` è il nome del plugin. L'app elenca i plugin con questo nome.
- `requires-python` è il Python più vecchio su cui il plugin funziona.
- `dependencies` è ciò che il plugin importa. Al tuo codice serve solo l'SDK, `nanoapp-sdk`. `>=0.6,<0.7` lo prende da PyPI, una qualunque release della linea 0.6.
- `dev` contiene ciò che serve solo a te mentre lavori: `pytest`.
- `package = false` dice che è una cartella di script, non un pacchetto da installare.
- `pythonpath` fa trovare il tuo file a `pytest`.
- `entries` dice cosa offre il plugin: la funzione `iv_curve` nel file `iv_curve.py`.

Ora crea l'ambiente. Questo scrive `uv.lock` e una cartella `.venv`, e ci installa l'SDK e
`pytest`.

```sh
uv sync
```

`uv.lock` registra le versioni esatte, quindi su ogni computer si costruisce lo stesso ambiente: tienilo insieme al plugin.

### L'SDK da una copia del repository {#sdk-checkout}

Per provare il plugin con l'SDK di una copia del repository di NanoApp (uno più nuovo di quello pubblicato, per esempio), non
cambiare il `pyproject.toml`. Aggiungi la cartella a un solo comando:

```sh
uv run --with-editable /home/ada/nanoapp/packages/nanoapp-sdk python -m nanoapp_sdk check
```

Lo stesso vale per `pytest` e per `run`. In `uv.lock` non viene scritto nulla. I plugin di prima parte nel repository (`plugins/`)
prendono ancora l'SDK da un percorso nel loro `pyproject.toml`, finché l'SDK non è pubblicato; non copiare quella riga nel tuo
plugin.

## Il file dell'esperimento {#code}

Metti nella cartella un file di nome `iv_curve.py`, con questo dentro. Le sezioni seguenti lo
spiegano pezzo per pezzo.

```python
--8<-- "plugins/iv-curve/iv_curve.py:imports"


--8<-- "plugins/iv-curve/iv_curve.py:experiment"
```

La riga che comincia con `@experiment` segna la funzione sotto di lei come un esperimento. Il suo
primo argomento si chiama sempre `run`. È l'oggetto con cui parli mentre l'esperimento va: gli
comunichi un punto, una riga di log o l'avanzamento. Ogni altro argomento è uno strumento o un
parametro.

## Parametri {#params}

Un parametro è un numero, un numero intero, un testo o un interruttore che l'utente compila nel
modulo prima di premere **Avvia**{.ui}. Lo scrivi come un argomento con un `Param` come valore
predefinito:

- Il tipo viene dall'annotazione: `float`, `int`, `bool` o `str`.
- Il primo valore di `Param` è ciò che il modulo mostra all'inizio.
- `unit` è mostrata accanto al campo. `min` e `max` sono il valore più piccolo e il più grande che
  il modulo accetta, entrambi inclusi. Un valore fuori da questi viene rifiutato prima che giri
  qualcosa.
- `label` è il nome del campo e `help` è la frase sotto di esso. Entrambi si possono dare in più
  lingue: vedi [Etichette in più lingue](languages.md).

La curva IV ne ha cinque: `start`, `stop`, `points`, `limit` e `settle`. Dentro la funzione sono
valori normali: `points` è il numero che hai dato, non un campo.

Guarda `limit`. Il source meter misura ciò che passa, ma non ferma la corrente da solo. Quindi
l'esperimento controlla ogni lettura rispetto a `limit` e ferma la scansione quando una lo supera.
Il suo testo `help` lo dice. Di' chiaramente in `help` cosa fa un parametro e cosa non fa.

## Ruoli {#roles}

Un esperimento non nomina uno strumento. Dice cosa gli serve. Qui è
`smu: kinds.SourceMeter`: un canale che imposta una tensione e legge tensione e corrente. Il nome
`smu` è un **ruolo**. L'esperimento usa il ruolo; l'utente decide, nella schermata
**Banco di misura**{.ui}, quale canale di quale strumento lo interpreta. Lo stesso esperimento
funziona allora con qualunque source meter. Vedi [Il banco di misura](../use/bench.md).

Un argomento di ruolo non ha valore predefinito. Un source meter ha tre metodi:
`set_voltage(volts)`, `measure_voltage()` e `measure_current()`. Li chiami senza canale: il ruolo
ne rappresenta già uno. Li scrivi solo con valori posizionali: `smu.set_voltage(volts)` funziona,
`smu.set_voltage(volts=volts)` no.

Due cose avvengono per te:

- I limiti di sicurezza del banco valgono per ogni chiamata. Una tensione sopra `max_voltage` solleva
  un `LimitError` prima che qualcosa arrivi allo strumento, e un salto grande viene percorso in
  passi più piccoli.
- Quando l'esperimento finisce, comunque finisca, l'SDK riporta il canale a 0 V, entro gli stessi
  limiti. Per questo la fine della funzione ha solo un commento. Non serve farlo tu.

L'elenco dei tipi è nel [riferimento](reference.md#kinds).

## Colonne e grafici {#columns}

Le colonne sono ciò che l'esperimento registra. In `@experiment`, `columns` associa un nome a
un'unità. `Column("V", label=...)` dà un'unità e anche un'etichetta, che l'app usa nelle tabelle e
sugli assi del grafico. Senza etichetta l'app mostra il nome.

Registri un punto con `run.emit(v=volts, i=amps)`. I nomi devono essere esattamente le colonne
dichiarate: uno mancante o sconosciuto è un errore che lo nomina. Un valore è un numero, un testo
oppure `True` o `False`. NanoApp aggiunge a ogni punto una colonna sua, `elapsed`: i secondi dall'inizio della misura, con
le pause incluse. Viene dopo le tue colonne, con l'unità `s`.

`elapsed` è l'unico nome che l'SDK riserva. Una colonna chiamata `elapsed` in `columns` viene
rifiutata con un `DeclarationError`, e anche `run.emit(elapsed=...)` è un errore, perché non è una
delle tue colonne. (I nomi distinguono maiuscole e minuscole: `Elapsed` è accettato, ma crea solo
confusione.) Nemmeno un grafico può usarla: i nomi in `plots` devono essere colonne che hai
dichiarato, quindi `("elapsed", "i")` viene rifiutato. Se vuoi la corrente in funzione del tempo,
dichiara una colonna del tempo tua e registrala. Vedi [Letture a intervalli di tempo](#time).

`plots` elenca i grafici disegnati mentre la misura va. `("v", "i")` è la corrente in funzione
della tensione: il primo nome è l'asse orizzontale, il secondo quello verticale. Per un asse
logaritmico scrivi `Plot("v", "i", log_y=True)`: il grafico disegna allora il valore assoluto, che
è come si legge una curva di trasferimento.

## Punti di controllo per Ferma e Pausa {#checkpoints}

L'utente può premere **Ferma**{.ui} o **Pausa**{.ui} in qualunque momento. Il tuo codice non viene
interrotto a metà di una riga. Viene fermato a un **punto di controllo**: un posto dove l'SDK
guarda se è stato chiesto Ferma o Pausa.

Ogni chiamata a `run` è un punto di controllo: `run.emit`, `run.log`, `run.progress`, `run.sweep` e
`run.sleep`. Lo è anche ogni chiamata a uno strumento. Un'attesa lunga è un punto di controllo per
tutta la sua durata: `run.sleep(settle)` finisce prima con Ferma, e il tempo passato in pausa non
conta. Usa `run.sleep`, mai `time.sleep`.

- Con **Pausa** l'esperimento si blocca al punto di controllo successivo, e prosegue dopo
  **Riprendi**{.ui}.
- Con **Ferma** l'SDK solleva `Aborted` al punto di controllo successivo, l'esperimento finisce e il
  canale torna a 0 V. `Aborted` non è un errore normale: `except Exception` non lo cattura.
  Non catturarlo. Se devi fare pulizia, usa `finally`.

Se una parte del tuo codice ha un ciclo senza nessuna chiamata a `run` o a uno strumento, aggiungi
`run.check()` al suo interno. È un punto di controllo e non fa altro. Senza, Ferma deve aspettare
la fine del ciclo.

## Letture a intervalli di tempo {#time}

Alcuni esperimenti non fanno variare un valore. Leggono la corrente ogni pochi secondi per un po'.
Il lavoro lo fanno tre chiamate:

- `run.sleep(secondi)` è l'attesa. È un punto di controllo per tutta la sua durata: **Ferma**{.ui}
  la interrompe subito, e **Pausa**{.ui} ne ferma l'orologio, quindi il tempo passato in pausa non
  conta e il resto si aspetta dopo **Riprendi**{.ui}. Un numero negativo viene rifiutato. La curva
  IV qui sopra aspetta con `run.sleep(settle)`.
- Per contare i punti, dividi la durata per l'intervallo e aggiungi uno, perché c'è una lettura a
  0 s e un'altra alla fine. Usa `round`, non `int`: in virgola mobile `0.3 / 0.1` vale
  `2.9999999999999996`, e `int` perderebbe un punto. Dai all'intervallo un `min` nel suo `Param`,
  così il modulo non può darti zero.
- `run.progress(fatti, totale)` dice all'app a che punto sei. `run.sweep` lo fa per te; in un ciclo
  tuo lo chiami tu. La curva IV qui sopra chiama `run.progress(n + 1, points)` dopo ogni punto.

Un frammento, non un file intero. Suppone che `duration` e `interval` siano argomenti `Param` in
secondi, che `smu` sia un ruolo di source meter e che l'unica colonna sia `i`:

```python
points = round(duration / interval) + 1
for n in range(points):
    run.emit(i=smu.measure_current())
    run.progress(n + 1, points)
    if n < points - 1:
        run.sleep(interval)
```

Ogni lettura richiede un po' di tempo, quindi la distanza vera è un po' più dell'`interval`. La
colonna `elapsed` dice quando ogni punto è stato preso davvero.

## Sincronizzare, eseguire, vederlo nell'app {#sync-run}

Scrivi il manifest a partire dal tuo codice:

```sh
uv run python -m nanoapp_sdk sync
```

```text
pyproject.toml updated
```

Apri `pyproject.toml`: sotto le tue righe c'è ora un blocco tra `# >>> nanoapp` e `# <<< nanoapp`.
Contiene il nome, il ruolo, le colonne, il grafico e i cinque parametri con le loro unità e i loro
limiti. Non modificarlo.

Controlla che sia aggiornato:

```sh
uv run python -m nanoapp_sdk check
```

```text
the manifest matches the code
```

Ora esegui l'esperimento, senza app, sul source meter simulato dell'SDK. Non viene toccato nulla di
reale. `--role smu=c` dà al ruolo `smu` il canale `c` di quel source meter, e `--set` cambia un
parametro; qui 20 punti tengono breve la risposta:

```sh
uv run python -m nanoapp_sdk run --role smu=c --set points=20
```

```text
       v (V)         i (A)
          -1   9.41705e-10
        -0.9  -1.39659e-09
        -0.8  -6.79724e-10
        -0.7   3.70494e-10
        -0.6  -1.01636e-09
        -0.5    -7.213e-11
        -0.4   1.79186e-10
        -0.3  -8.31109e-10
        -0.2  -1.30905e-09
        -0.1   1.93878e-10
           0    9.9325e-10
         0.1  -6.46513e-10
         0.2  -3.10763e-10
         0.3   2.74256e-09
         0.4   5.19436e-08
         0.5   2.50086e-06
         0.6   9.92971e-05
         0.7   0.000938185
         0.8    0.00244333
         0.9     0.0041673
done: 20 points
```

La tabella va nel terminale, una riga per punto. L'ultima riga dice come è finita.

È la curva di un diodo. Sotto circa 0,3 V la corrente è solo il rumore del simulatore, circa 1 nA a
ogni lettura: la corrente inversa del diodo, 0,01 pA, è molto più piccola. Poi la corrente sale
ripida, circa trenta volte ogni 0,1 V, arriva a un milliampere vicino a 0,7 V, e sopra si piega
verso una retta, perché il diodo inventato ha una resistenza in serie di 50 ohm.

Il source meter simulato ha tre canali, indipendenti tra loro. Il canale `a` è il gate di un
transistor inventato, `b` il suo drain e `c` un diodo tra `c` e la massa. Senza `--role`, `run` dà
al ruolo `smu` il primo canale, `a`, il gate: perde circa 1 pA per volt, quindi la tabella
mostrerebbe solo rumore. Per la curva IV dai a `smu` il canale `c`. Una curva vera del tuo campione
richiede un source meter vero nella schermata **Banco di misura**{.ui}.

Per vedere Ferma al lavoro, rendi lenta la misura e premi Ctrl+C mentre va. Con `settle=1` c'è un
secondo tra un punto e l'altro:

```sh
uv run python -m nanoapp_sdk run --set settle=1
```

```text
       v (V)         i (A)
          -1   9.40715e-10
       -0.95  -1.39753e-09
stopped: 2 points; the instruments are at their safe state
```

L'ultima riga comincia con `stopped`, e il canale torna a 0 V. Quante righe ottieni dipende da
quando premi i tasti.

Un valore che il modulo rifiuterebbe viene rifiutato anche qui, e non gira nulla:

```sh
uv run python -m nanoapp_sdk run --set points=1
```

```text
error: parameter 'points' must be between 2 and 10000; got 1
```

Per vederlo nell'app, apri **Impostazioni**{.ui}, **Plugin**{.ui}, premi **Aggiungi da una cartella…**{.ui} e scegli la cartella:
l'app la usa dov'è, così continui a modificarla sul posto (vedi [I plugin nelle Impostazioni](../use/plugins.md#add-folder)).
Oppure copia l'intera cartella, senza `.venv`, dentro la cartella `plugins` che sta nella cartella delle impostazioni (vedi
[Dove guarda l'app](index.md#where)), con il suo `uv.lock`. Apri la schermata **Esperimenti**{.ui} e premi **Aggiorna**{.ui}.
`Curva IV` è nell'elenco. La prima volta che la apri, l'app prepara
l'ambiente del plugin, e ci vuole un momento. Poi dai al ruolo `smu` un canale nella schermata
**Banco di misura**{.ui} e fai partire l'esperimento come ogni altro: vedi
[Una misura](../use/run.md).

Se la schermata dice che un plugin non si può leggere, esegui `check` nella sua cartella: ti dice
cosa manca. Dopo la correzione, premi di nuovo **Aggiorna**{.ui}.

La riga di comando dell'app, che può far girare un plugin senza finestra, richiede una copia del
repository dell'app. Quindi provi il tuo plugin nell'app: **Esperimenti**{.ui}, poi
**Aggiorna**{.ui}.

Avanti: [collaudalo](testing.md) senza l'app.
