# Il primo esperimento

Una curva IV: impostare una tensione, attendere, leggere la corrente, ripetere su un elenco di tensioni.
L'app disegna la corrente in funzione della tensione man mano che arrivano i punti. L'esperimento è una
sola funzione, con una decina di righe di logica. I comandi si eseguono in un terminale dentro la cartella
del plugin; serve `uv` ([Un plugin è una cartella](index.md#uv)).

## Preparare la cartella {#folder}

```sh
mkdir iv-curve
cd iv-curve
```

Si crea `pyproject.toml`:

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

- `name` è il nome con cui l'app elenca il plugin.
- `dependencies` contiene ciò che il plugin importa: l'SDK, una qualsiasi versione della serie 0.6.
- `dev` contiene ciò che serve solo a chi scrive: `pytest`.
- `package = false` indica una cartella di script, non un pacchetto da installare. `pythonpath` permette a
  `pytest` di trovare il file.
- `entries` dice che cosa offre il plugin: la funzione `iv_curve` nel file `iv_curve.py`.

`uv sync` scrive `uv.lock` e `.venv` e installa l'SDK e `pytest`. `uv.lock` va tenuto insieme al plugin:
ricostruisce lo stesso ambiente su ogni computer.

```sh
uv sync
```

### L'SDK da una copia del repository {#sdk-checkout}

Per provare il plugin con l'SDK di una copia del repository (una versione più recente, per esempio) si
lascia intatto `pyproject.toml` e si aggiunge la cartella a un solo comando. In `uv.lock` non si scrive
nulla; lo stesso vale per `pytest` e `run`.

```sh
uv run --with-editable /home/ada/nanoapp/packages/nanoapp-sdk python -m nanoapp_sdk check
```

I plugin ufficiali del repository prendono l'SDK da un percorso nel loro `pyproject.toml`, perché stanno
accanto ad esso. Quella riga non va copiata.

## Il file dell'esperimento {#code}

`iv_curve.py`:

```python
--8<-- "plugins/iv-curve/iv_curve.py:imports"


--8<-- "plugins/iv-curve/iv_curve.py:experiment"
```

`@experiment` segna la funzione. Il primo argomento è sempre `run`, l'oggetto che parla con l'app mentre
l'esperimento procede: punti, righe di registro, avanzamento. Ogni altro argomento è un parametro o uno
strumento.

## Parametri {#params}

Un parametro è un numero, un intero, un testo, un interruttore o un file che l'utente compila nel modulo
prima di **Avvia**{.ui}. Si scrive come argomento il cui valore predefinito è un `Param`:

- Il tipo viene dall'annotazione: `float`, `int`, `bool`, `str` o `File`.
- Il primo valore di `Param` è quello che il modulo mostra.
- `unit` compare accanto al campo. `min` e `max` delimitano il valore, estremi inclusi; un valore fuori
  intervallo viene rifiutato prima che parta qualsiasi cosa.
- `label` è il nome del campo e `help` la frase sotto di esso. Entrambi possono essere dati in più lingue
  ([Etichette in più lingue](languages.md)).

Dentro la funzione un parametro è un valore ordinario. Tutte le firme sono nel [riferimento API](api.md).

`limit` mostra a che serve `help`. Il source meter legge la corrente ma non la ferma, quindi l'esperimento
confronta ogni lettura con `limit` e interrompe la scansione oltre quel valore. In `help` va scritto che cosa
fa un parametro e che cosa non fa.

## Ruoli {#roles}

Un esperimento dice ciò che gli serve, non quale strumento. `smu: kinds.SourceMeter` è un **ruolo**: un
canale che imposta una tensione e legge tensione e corrente. Nella schermata **Banco di misura**{.ui}
l'utente decide quale canale fa `smu` ([Il banco di misura](../use/bench.md)), così l'esperimento funziona
con qualsiasi source meter.

Un argomento di ruolo non ha valore predefinito. I tre metodi di un source meter, `set_voltage(volts)`,
`measure_voltage()` e `measure_current()`, non prendono il canale, perché il ruolo ne rappresenta già uno, e
accettano solo valori posizionali: `smu.set_voltage(volts=volts)` non funziona.

Intorno a ogni chiamata l'SDK fa due cose:

- Valgono i limiti di sicurezza del banco. Una tensione sopra `max_voltage` solleva `LimitError` prima di
  raggiungere lo strumento, e un salto grande viene percorso in passi più piccoli.
- Quando l'esperimento termina, comunque termini, il canale torna a 0 V sotto gli stessi limiti. Per questo la
  funzione finisce con un commento.

Altri tipi, ruoli facoltativi ed elenchi di canali: [Ruoli e relative impostazioni](roles.md) e il
[riferimento](reference.md#kinds).

## Colonne e grafici {#columns}

`columns` associa a ogni nome registrato un'unità; `Column("V", label=...)` aggiunge un'etichetta per tabelle e
assi (senza, si vede il nome). `run.emit(v=volts, i=amps)` registra un punto: i nomi devono essere
esattamente le colonne dichiarate, e uno mancante o sconosciuto è un errore che lo nomina. Un valore è un
numero, un testo o un booleano.

NanoApp aggiunge a ogni punto una colonna, `elapsed`: i secondi dall'inizio della misura, pause comprese. È
l'unico nome riservato, e un grafico non può usarlo. Per la corrente in funzione del tempo si dichiara e si
emette una colonna di tempo propria ([riferimento](reference.md#names)).

`plots` elenca i grafici disegnati durante la misura: `("v", "i")` mette `v` sull'asse orizzontale e `i` su
quello verticale. `Plot("v", "i", log_y=True)` disegna il valore assoluto su asse logaritmico, come si legge
una curva di trasferimento. Altre disposizioni: [Colonne e grafici dai parametri](layout.md).

## Punti di controllo per Ferma e Pausa {#checkpoints}

**Ferma**{.ui} e **Pausa**{.ui} agiscono a un **punto di controllo**, non a metà di una riga. Ogni chiamata a
`run` (`emit`, `log`, `progress`, `sweep`, `sleep`) è un punto di controllo, come ogni chiamata a uno
strumento. Un'attesa lunga lo è per tutta la durata: `run.sleep(settle)` termina subito con Ferma, e il tempo
in pausa non conta. Si usa `run.sleep`, mai `time.sleep`.

- **Pausa** trattiene l'esperimento al punto di controllo successivo fino a **Riprendi**{.ui}.
- **Ferma** solleva `Aborted` al punto di controllo successivo e il canale torna a 0 V. `Aborted` non è un
  errore ordinario: `except Exception` non lo cattura, e non va catturato. Per ripulire si usa `finally`.

Un ciclo senza chiamate a `run` né a uno strumento richiede un `run.check()` al suo interno, altrimenti
Ferma aspetta la fine del ciclo.

### Letture a intervalli di tempo {#time}

Un esperimento che legge ogni pochi secondi per un certo tempo, invece di scorrere un valore, ha bisogno del
numero di punti e di un'attesa. Il numero è la durata divisa per l'intervallo, più uno, perché c'è una lettura
a 0 s e una alla fine. Si usa `round`, non `int` (`0.3 / 0.1` vale `2.9999999999999996`), e si dà
all'intervallo un `min` nel `Param`, in modo che non possa essere zero. `run.progress(done, total)` dice
all'app a che punto è la misura; `run.sweep` lo fa da sé, un ciclo proprio lo chiama, come la curva IV.
Un frammento, con `duration` e `interval` parametri in secondi, `smu` un ruolo source meter e `i` unica
colonna:

```python
points = round(duration / interval) + 1
for n in range(points):
    run.emit(i=smu.measure_current())
    run.progress(n + 1, points)
    if n < points - 1:
        run.sleep(interval)
```

Ogni lettura richiede un tempo suo, quindi la distanza reale supera `interval`; `elapsed` registra quando è
stato preso ogni punto.

## Sincronizzare, eseguire, vederlo nell'app {#sync-run}

`sync` scrive il manifest a partire dal codice, e `check` conferma che sia aggiornato:

```sh
uv run python -m nanoapp_sdk sync
```

```text
pyproject.toml updated
```

```sh
uv run python -m nanoapp_sdk check
```

```text
the manifest matches the code
```

In `pyproject.toml` c'è ora un blocco tra `# >>> nanoapp` e `# <<< nanoapp` con nome, ruolo, colonne,
grafico e i cinque parametri. È generato: non si modifica.

`run` esegue l'esperimento senza app, sul source meter simulato dell'SDK, senza toccare nulla di reale.
`--role smu=c` assegna al ruolo il canale `c` di quel source meter, un diodo; `--set` cambia un parametro, e
20 punti tengono breve l'output:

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

Una riga per punto, e un'ultima riga che dice come è finita. Sotto circa 0,3 V la corrente è il rumore del
simulatore, intorno a 1 nA; poi sale ripida e sopra 0,7 V si piega verso una retta, la resistenza in serie di
50 ohm del diodo simulato.

Il source meter simulato ha tre canali indipendenti: `a` e `b` sono gate e drain di un transistor simulato,
`c` un diodo verso massa. Senza `--role`, `smu` riceve `a`, il gate, che perde solo circa 1 pA per volt: la
tabella mostra rumore. Il simulatore e i suoi limiti sono descritti in [Test](testing.md); per una curva vera
serve un source meter vero nel banco.

Ctrl+C equivale a Ferma. Con `settle=1` passa un secondo tra i punti, abbastanza per provarlo:

```sh
uv run python -m nanoapp_sdk run --set settle=1
```

```text
       v (V)         i (A)
          -1   9.40715e-10
       -0.95  -1.39753e-09
stopped: 2 points; the instruments are at their safe state
```

Un valore che il modulo rifiuterebbe viene rifiutato anche qui, e non parte nulla:

```sh
uv run python -m nanoapp_sdk run --set points=1
```

```text
error: parameter 'points' must be between 2 and 10000; got 1
```

Per vederlo nell'app: **Impostazioni**{.ui}, **Plugin**{.ui}, **Aggiungi da una cartella…**{.ui}, quindi
la cartella. Viene usata dov'è, e le modifiche valgono dopo **Aggiorna**{.ui} (vedi
[I plugin nelle Impostazioni](../use/plugins.md#add-folder)). In alternativa si copia la cartella, senza
`.venv` e con `uv.lock`, nella cartella `plugins` ([Dove guarda l'app](index.md#where)). `Curva IV` compare
nella schermata **Esperimenti**{.ui}. La prima apertura prepara l'ambiente, e richiede un momento. Poi si
assegna un canale a `smu` nella schermata **Banco di misura**{.ui} e si esegue come ogni esperimento
([Una misura](../use/run.md)).

Se la schermata dice che un plugin non può essere letto, `check` nella sua cartella indica che cosa manca;
dopo la correzione si preme **Aggiorna**{.ui}.

Avanti: [i test](testing.md) senza l'app.
