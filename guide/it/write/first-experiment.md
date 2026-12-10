# Il primo esperimento

Come primo esempio si scrive una curva IV: si imposta una tensione, si aspetta, si legge la corrente e si ripete per
un elenco di tensioni, mentre l’app disegna la corrente in funzione della tensione man mano che arrivano i punti.
L’esperimento è una sola funzione, con una decina di righe di logica. I comandi di questa pagina si danno da un
terminale aperto nella cartella del plugin e richiedono `uv` (si veda [Installare uv](index.md#uv)).

## Preparare la cartella {#folder}

```sh
mkdir iv-curve
cd iv-curve
```

Nella cartella si crea `pyproject.toml`:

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

- `name` è il nome con cui l’app elenca il plugin.
- `dependencies` raccoglie ciò che il plugin importa, cioè l’SDK, in una qualsiasi versione della serie 0.6.
- `dev` contiene ciò che serve solo a chi sviluppa il plugin: `pytest`.
- `package = false` dice che la cartella contiene degli script e non un pacchetto da installare, mentre
  `pythonpath` permette a `pytest` di trovare il file.
- `entries` indica che cosa offre il plugin: la funzione `iv_curve` del file `iv_curve.py`.

Il comando `uv sync` scrive `uv.lock` e `.venv` e installa l’SDK e `pytest`. `uv.lock` va conservato insieme al
plugin, perché permette di ricostruire lo stesso ambiente su qualunque computer.

```sh
uv sync
```

### L’SDK da una copia del repository {#sdk-checkout}

Per provare il plugin con l’SDK di una copia del repository (ad esempio una versione più recente) non serve toccare
`pyproject.toml`: basta aggiungere la cartella dell’SDK al singolo comando, e in `uv.lock` non viene scritto nulla.
Lo stesso si può fare con `pytest` e con `run`.

```sh
uv run --with-editable /home/ada/nanoapp/packages/nanoapp-sdk python -m nanoapp_sdk check
```

I plugin ufficiali del repository prendono invece l’SDK da un percorso scritto nel loro `pyproject.toml`, perché si
trovano accanto all’SDK: quella riga non va copiata.

## Il file dell’esperimento {#code}

`iv_curve.py`:

```python
--8<-- "plugins/iv-curve/iv_curve.py:imports"


--8<-- "plugins/iv-curve/iv_curve.py:experiment"
```

Il decoratore `@experiment` contrassegna la funzione. Il suo primo argomento è sempre `run`, l’oggetto attraverso
cui l’esperimento comunica con l’app mentre è in corso (punti, righe di registro, avanzamento); tutti gli altri
argomenti sono parametri o strumenti.

## Parametri {#params}

Un parametro è un valore che l’utente inserisce nel modulo prima di premere **Avvia**{.ui}: un numero, un intero, un
testo, un interruttore o un file. Lo si scrive come argomento della funzione, con un `Param` come valore
predefinito:

- Il tipo si ricava dall’annotazione: `float`, `int`, `bool`, `str` o `File`.
- Il primo valore passato a `Param` è quello che compare nel modulo.
- `unit` compare accanto al campo, mentre `min` e `max` delimitano il valore, estremi inclusi: un valore fuori
  intervallo viene rifiutato prima che parta qualsiasi cosa.
- `label` è il nome del campo e `help` la frase che compare sotto. Entrambi si possono dare in più lingue
  ([Etichette in più lingue](languages.md)). Senza `label` compare il nome dell’argomento reso leggibile:
  `vg_start` diventa «Vg start».

Dentro la funzione un parametro è un valore come un altro. Le firme complete sono nel [riferimento API](api.md).

Il parametro `limit` mostra a che cosa serve `help`. Il source meter legge la corrente ma non la limita, quindi è
l’esperimento a confrontare ogni lettura con `limit` e a interrompere lo sweep quando la supera. Per questo in
`help` conviene scrivere sia che cosa fa un parametro sia che cosa non fa.

## Ruoli {#roles}

Un esperimento dichiara ciò di cui ha bisogno, non quale strumento usare. `smu: kinds.SourceMeter` è un **ruolo**,
cioè un canale che imposta una tensione e legge tensione e corrente. Quale canale faccia da `smu` lo decide
l’utente nella schermata **Banco di misura**{.ui} (si veda [Il banco di misura](../use/bench.md)), e così
l’esperimento funziona con qualsiasi source meter.

Un argomento di ruolo non ha valore predefinito. I tre metodi di un source meter, `set_voltage(volts)`,
`measure_voltage()` e `measure_current()`, non ricevono il canale, perché il ruolo ne rappresenta già uno, e
accettano solo argomenti posizionali: `smu.set_voltage(volts=volts)` dà errore.

Intorno a ogni chiamata, poi, l’SDK pensa a due cose:

- Applica i limiti di sicurezza del banco: una tensione oltre `max_voltage` solleva `LimitError` prima ancora di
  arrivare allo strumento, e un salto grande viene percorso in passi più piccoli.
- Quando l’esperimento finisce, in qualunque modo finisca, riporta il canale a 0 V rispettando gli stessi limiti.
  Per questo la funzione si chiude soltanto con un commento.

Gli altri tipi, i ruoli facoltativi e gli elenchi di canali sono descritti in
[Ruoli e impostazioni](roles.md) e nel [riferimento](reference.md#kinds).

## Colonne e grafici {#columns}

`columns` associa un’unità a ogni nome registrato; con `Column("V", label=...)` si aggiunge anche un’etichetta per
tabelle e assi, altrimenti compare il nome reso leggibile (`vg_start` diventa «Vg start»). `run.emit(v=volts, i=amps)` registra un punto: i nomi devono
corrispondere esattamente alle colonne dichiarate, e se ne manca uno o ce n’è uno sconosciuto l’errore lo indica
per nome. Ogni valore può essere un numero, un testo o un booleano.

NanoApp aggiunge a ogni punto una colonna, `elapsed`, con i secondi trascorsi dall’inizio della misura, pause
comprese. È l’unico nome riservato e non si può usare in un grafico: per disegnare la corrente in funzione del tempo
bisogna dichiarare ed emettere una propria colonna di tempo ([riferimento](reference.md#names)).

`plots` elenca i grafici disegnati durante la misura: `("v", "i")` mette `v` sull’asse orizzontale e `i` su quello
verticale. `Plot("v", "i", log_y=True)` disegna il valore assoluto su un asse logaritmico, come si legge di solito
una curva di trasferimento. Altre disposizioni sono descritte in [Colonne e grafici dai parametri](layout.md).

## Quando agiscono Ferma e Pausa {#checkpoints}

**Ferma**{.ui} e **Pausa**{.ui} non interrompono il codice a metà di una riga: hanno effetto a un **punto di
controllo**. Sono punti di controllo tutte le chiamate a `run` (`emit`, `log`, `progress`, `sweep`, `sleep`) e tutte
le chiamate a uno strumento. Un’attesa lunga lo è per tutta la sua durata: `run.sleep(settle)` termina subito se si
preme Ferma, e il tempo passato in pausa non viene conteggiato. Per questo si usa sempre `run.sleep` e mai
`time.sleep`.

- **Pausa** sospende l’esperimento al punto di controllo successivo e lo tiene lì finché non si preme
  **Riprendi**{.ui}.
- **Ferma** solleva `Aborted` al punto di controllo successivo, e il canale torna a 0 V. `Aborted` non è un errore
  come gli altri: `except Exception` non lo cattura, e non va catturato. Le operazioni di pulizia vanno in un blocco
  `finally`.

Se un ciclo non contiene né chiamate a `run` né chiamate a uno strumento, al suo interno serve un `run.check()`;
altrimenti Ferma deve aspettare che il ciclo finisca.

### Letture a intervalli di tempo {#time}

Un esperimento che, invece di fare lo sweep di un valore, legge ogni pochi secondi per un certo tempo ha bisogno del
numero di punti e di un’attesa. Il numero di punti è la durata divisa per l’intervallo, più uno, perché c’è una
lettura a 0 s e una alla fine. Va calcolato con `round` e non con `int` (`0.3 / 0.1` vale `2.9999999999999996`), e
all’intervallo si dà un `min` nel suo `Param`, in modo che non possa valere zero. Con `run.progress(done, total)` si
comunica all’app a che punto è la misura: `run.sweep` lo fa da sé, mentre un ciclo scritto a mano deve chiamarlo,
come fa la curva IV. Ecco un frammento in cui `duration` e `interval` sono parametri in secondi, `smu` è un ruolo
di tipo source meter e `i` l’unica colonna:

```python
points = round(duration / interval) + 1
for n in range(points):
    run.emit(i=smu.measure_current())
    run.progress(n + 1, points)
    if n < points - 1:
        run.sleep(interval)
```

Anche ogni lettura richiede un po’ di tempo, quindi la distanza reale tra i punti è maggiore di `interval`; l’istante
in cui è stato preso ciascun punto resta comunque registrato in `elapsed`.

## Sincronizzare, eseguire e aprire nell’app {#sync-run}

`sync` scrive il manifest a partire dal codice e `check` verifica che sia aggiornato:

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

Ora `pyproject.toml` contiene, tra `# >>> nanoapp` e `# <<< nanoapp`, un blocco con nome, ruolo, colonne, grafico e
i cinque parametri. Questo blocco è generato e non va modificato a mano.

Il comando `run` esegue l’esperimento senza l’app, sul source meter simulato dell’SDK, quindi non tocca niente di
reale. `--role smu=c` assegna al ruolo il canale `c` del source meter simulato, che è un diodo; `--set` cambia un
parametro, e con 20 punti l’output resta breve:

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

C’è una riga per ogni punto e, in fondo, una riga che dice come si è conclusa l’esecuzione. Sotto circa 0,3 V la
corrente è soltanto il rumore del simulatore, intorno a 1 nA; poi sale ripidamente e sopra 0,7 V la curva tende a
una retta, dovuta alla resistenza in serie di 50 ohm del diodo simulato.

Il source meter simulato ha tre canali indipendenti: `a` e `b` sono gate e drain di un transistor fittizio, mentre
`c` è un diodo verso massa. Senza `--role`, a `smu` viene assegnato `a`, cioè il gate, che perde soltanto circa
1 pA per volt, e la tabella mostra quindi solo rumore. Il simulatore e i suoi limiti sono descritti in
[Test](testing.md); per una curva vera serve un source meter vero sul banco.

Ctrl+C equivale a Ferma. Per provarlo basta `settle=1`, che lascia un secondo tra un punto e l’altro:

```sh
uv run python -m nanoapp_sdk run --set settle=1
```

```text
       v (V)         i (A)
          -1   9.40715e-10
       -0.95  -1.39753e-09
stopped: 2 points; the instruments are at their safe state
```

Anche qui i valori che il modulo non accetterebbe vengono rifiutati, prima che parta qualsiasi cosa:

```sh
uv run python -m nanoapp_sdk run --set points=1
```

```text
error: parameter 'points' must be between 2 and 10000; got 1
```

Per vedere il plugin nell’app si apre **Impostazioni**{.ui}, **Plugin**{.ui}, si preme
**Aggiungi da una cartella…**{.ui} e si sceglie la cartella. Il plugin viene usato dove si trova, quindi le modifiche
hanno effetto dopo **Aggiorna**{.ui} (maggiori dettagli in [I plugin nelle Impostazioni](../use/plugins.md#add-folder)).
In alternativa si può copiare la cartella, senza `.venv` ma con `uv.lock`, nella cartella `plugins` (si veda
[Dove l’app cerca i plugin](index.md#where)). A quel punto `Curva IV` compare nella schermata **Esperimenti**{.ui};
la prima volta che lo si apre l’app prepara l’ambiente, e serve qualche istante. Resta solo da assegnare un canale a
`smu` nella schermata **Banco di misura**{.ui} e avviare l’esperimento come qualsiasi altro, come spiegato in
[Eseguire una misura](../use/run.md).

Se la schermata segnala che un plugin non può essere letto, il comando `check` lanciato nella sua cartella dice che
cosa manca; una volta corretto il problema si preme **Aggiorna**{.ui}.

Si prosegue con [i test](testing.md), che non hanno bisogno dell’app.
