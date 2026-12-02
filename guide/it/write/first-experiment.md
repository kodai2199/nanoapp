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
dependencies = ["nanoapp-sdk"]

[dependency-groups]
dev = ["pytest>=8"]

[tool.uv]
package = false

[tool.uv.sources]
nanoapp-sdk = { path = "<the folder of the SDK>", editable = true }

[tool.pytest.ini_options]
pythonpath = ["."]

[tool.nanoapp]
entries = ["iv_curve:iv_curve"]
```

Cosa dice ogni parte:

- `name` è il nome del plugin. L'app elenca i plugin con questo nome.
- `requires-python` è il Python più vecchio su cui il plugin funziona.
- `dependencies` è ciò che il plugin importa. Al tuo codice serve solo l'SDK, `nanoapp-sdk`.
- `dev` contiene ciò che serve solo a te mentre lavori: `pytest`.
- `package = false` dice che è una cartella di script, non un pacchetto da installare.
- `[tool.uv.sources]` dice dove trovare l'SDK. Sta nel repository dell'app, in
  `packages/nanoapp-sdk`. Scrivi il percorso completo di quella cartella al posto di
  `<the folder of the SDK>`, per esempio `"/home/ada/nanoapp/packages/nanoapp-sdk"`. Usa un
  percorso completo, non uno che comincia con `..`. Copierai la cartella dentro la cartella
  `plugins` della cartella delle impostazioni, dove `..` porta altrove, e l'app esegue lì
  `uv sync --locked --no-dev --inexact --project <folder>`.
- `pythonpath` fa trovare il tuo file a `pytest`.
- `entries` dice cosa offre il plugin: la funzione `iv_curve` nel file `iv_curve.py`.

Ora crea l'ambiente. Questo scrive `uv.lock` e una cartella `.venv`, e ci installa l'SDK e
`pytest`.

```sh
uv sync
```

`uv.lock` registra il percorso completo dell'SDK, quindi finché l'SDK non è pubblicato la cartella
funziona solo su un computer che ha l'SDK in quel percorso.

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
oppure `True` o `False`. NanoApp aggiunge una colonna sua, `elapsed`, i secondi dall'inizio della
misura. Quel nome non lo puoi usare.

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
reale. Cambia un parametro con `--set`; qui cinque punti tengono breve la risposta:

```sh
uv run python -m nanoapp_sdk run --set points=5
```

```text
       v (V)         i (A)
          -1   9.40715e-10
        -0.5  -1.39708e-09
           0  -6.79714e-10
         0.5   3.71004e-10
           1  -1.01535e-09
done: 5 points
```

La tabella va nel terminale, una riga per punto. L'ultima riga dice come è finita.

Non leggere queste correnti come fisica. `run` dà al ruolo `smu` il primo canale del source meter
simulato, il canale `a`, che è il gate di un transistor inventato. Il gate perde circa 1 pA per
volt, e il simulatore aggiunge circa 1 nA di rumore a ogni lettura. La tabella mostra quindi che il
tuo codice gira, non una curva vera. Per una curva vera serve un source meter vero nella schermata
**Banco di misura**{.ui}.

Per vedere Ferma al lavoro, rendi lenta la misura e premi Ctrl+C mentre va. Con `settle=1` c'è un
secondo tra un punto e l'altro:

```sh
uv run python -m nanoapp_sdk run --set settle=1
```

```text
       v (V)         i (A)
          -1   9.40715e-10
        -0.9  -1.39748e-09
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

Per vederlo nell'app, copia l'intera cartella, senza `.venv`, dentro la cartella `plugins` che sta
nella cartella delle impostazioni (vedi [Dove guarda l'app](index.md#where)). Assicurati che
`uv.lock` vada con lei; contiene il percorso completo dell'SDK, quindi l'app può preparare il
plugin solo su un computer che ha l'SDK in quel percorso. Apri la schermata **Esperimenti**{.ui} e
premi **Aggiorna**{.ui}. `Curva IV` è nell'elenco. La prima volta che la apri, l'app prepara
l'ambiente del plugin, e ci vuole un momento. Poi dai al ruolo `smu` un canale nella schermata
**Banco di misura**{.ui} e fai partire l'esperimento come ogni altro: vedi
[Una misura](../use/run.md).

Se la schermata dice che un plugin non si può leggere, esegui `check` nella sua cartella: ti dice
cosa manca. Dopo la correzione, premi di nuovo **Aggiorna**{.ui}.

La riga di comando dell'app, che può far girare un plugin senza finestra, richiede una copia del
repository dell'app. Quindi provi il tuo plugin nell'app: **Esperimenti**{.ui}, poi
**Aggiorna**{.ui}.

Avanti: [collaudalo](testing.md) senza l'app.
