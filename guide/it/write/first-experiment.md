# Il primo esperimento

Come primo esempio si scrive una curva IV: si imposta una tensione, si legge la corrente e si ripete per
un elenco di tensioni, mentre l’app disegna la corrente in funzione della tensione man mano che arrivano i punti.
L’esperimento è una sola funzione, con un ciclo di quattro righe.
Per eseguirlo da riga di comando servono otto idee: una cartella, una funzione, i parametri, un ruolo, le colonne, i
grafici, un manifest e un’esecuzione; per vederlo nell’app ne servono altre due, aggiungere il plugin e assegnare un
canale al suo ruolo negli strumenti. I comandi di questa pagina si danno da un terminale aperto nella cartella del
plugin e richiedono `uv` e `git` (si veda [Installare uv](index.md#uv)).

## Preparare la cartella {#folder}

```sh
mkdir iv-curve
cd iv-curve
```

Nella cartella si crea `pyproject.toml`:

```toml
--8<-- "packages/nanoapp-core/src/nanoapp_core/examples/iv-curve/pyproject.toml:project"
nanoapp-sdk = { git = "https://github.com/kodai2199/nanoapp", subdirectory = "packages/nanoapp-sdk" }
--8<-- "packages/nanoapp-core/src/nanoapp_core/examples/iv-curve/pyproject.toml:tools"
```

- `name` è il nome con cui l’app elenca il plugin.
- `dependencies` raccoglie ciò che il plugin importa, cioè l’SDK, in una qualsiasi versione dell’intervallo scritto lì.
- `[tool.uv.sources]` dice a `uv` da dove prendere l’SDK: dal suo repository su GitHub, che `uv` scarica con `git`. La riga va tenuta
  finché la versione che serve non è su PyPI; per usare invece una copia del repository sul proprio disco
  si veda [L’SDK da una copia del repository](testing.md#sdk-checkout).
- `dev` contiene ciò che serve solo a chi sviluppa il plugin: `pytest`.
- `package = false` dice che la cartella contiene degli script e non un pacchetto da installare, mentre
  `pythonpath` permette a `pytest` di trovare il file.
- `entries` indica che cosa offre il plugin: la funzione `iv_curve` del file `iv_curve.py`.

Il comando `uv sync` scarica l’SDK, scrive `uv.lock` e `.venv` e installa l’SDK e `pytest`. `uv.lock` va conservato insieme al
plugin, perché permette di ricostruire lo stesso ambiente su qualunque computer.

```sh
uv sync
```

## Il file dell’esperimento {#code}

`iv_curve.py`:

```python
--8<-- "packages/nanoapp-core/src/nanoapp_core/examples/iv-curve/iv_curve.py:imports"


--8<-- "packages/nanoapp-core/src/nanoapp_core/examples/iv-curve/iv_curve.py:experiment"
```

Il decoratore `@experiment` contrassegna la funzione. Il suo primo argomento è sempre `run`, l’oggetto attraverso
cui l’esperimento comunica con l’app mentre è in corso, qui per registrare i punti; tutti gli altri
argomenti sono parametri o strumenti.

## Parametri {#params}

Un parametro è un valore che l’utente inserisce nel modulo prima di premere **Avvia**{.ui}: un numero, un intero, un
testo, un interruttore o un file. Lo si scrive come argomento della funzione, con un `Param` come valore
predefinito:

- Il tipo si ricava dall’annotazione: `float`, `int`, `bool`, `str` o `File`.
- Il primo valore passato a `Param` è quello che compare nel modulo.
- `unit` compare accanto al campo, mentre `min` e `max` delimitano il valore, estremi inclusi: un valore fuori
  intervallo viene rifiutato prima che parta qualsiasi cosa.
- `label` è il nome del campo e `help` la frase che compare sotto. Senza `label` compare il nome dell’argomento reso
  leggibile: `vg_start` diventa «Vg start». I testi in italiano non si scrivono qui, ma in `strings.toml`
  ([Etichette in più lingue](languages.md)).

Dentro la funzione un parametro è un valore come un altro. Le firme complete sono nel [riferimento API](api.md).

## Ruoli {#roles}

Un esperimento dichiara ciò di cui ha bisogno, non quale strumento usare. `smu: kinds.SourceMeter` è un **ruolo**,
cioè un canale che imposta una tensione e legge tensione e corrente. Quale canale faccia da `smu` lo decide
l’utente nella schermata **Strumenti**{.ui} (si veda [Gli strumenti](../use/instruments.md)), e così
l’esperimento funziona con qualsiasi source meter. Un argomento di ruolo non ha valore predefinito.

L’SDK applica i limiti di sicurezza degli strumenti a ogni chiamata e, quando l’esperimento finisce, in qualunque modo
finisca, riporta il canale a 0 V. Per questo la funzione si chiude soltanto con un commento. Gli altri tipi, i ruoli
facoltativi e gli elenchi di canali sono descritti in [Ruoli e impostazioni](roles.md) e nel
[riferimento](reference.md#kinds).

## Colonne {#columns}

`columns` associa un’unità a ogni nome registrato; con `Column("V", label=...)` si aggiunge anche un’etichetta per
tabelle e assi, altrimenti compare il nome reso leggibile. `run.emit(v=volts, i=amps)` registra un punto: i nomi devono
corrispondere esattamente alle colonne dichiarate, e se ne manca uno o ce n’è uno sconosciuto l’errore lo indica
per nome. Ogni valore può essere un numero, un testo o un booleano.

## Grafici {#plots}

`plots` elenca i grafici disegnati durante la misura: `("v", "i")` mette `v` sull’asse orizzontale e `i` su quello
verticale. Le altre disposizioni, assi logaritmici compresi, sono descritte in
[Colonne e grafici dai parametri](layout.md).

L’attesa tra i punti e il modo in cui agiscono Ferma e Pausa: [Ferma, Pausa e tempo](pacing.md#sweep).

## Manifest, esecuzione e app {#sync-run}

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
i tre parametri: è il manifest. Questo blocco è generato e non va modificato a mano.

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
         0.5         1e-06
         0.6         1e-06
         0.7         1e-06
         0.8         1e-06
         0.9         1e-06
done: 20 points
```

C’è una riga per ogni punto e, in fondo, una riga che dice come si è conclusa l’esecuzione. Sotto circa 0,3 V la
corrente è soltanto il rumore del simulatore, intorno a 1 nA; poi sale ripidamente. Da 0,5 V in poi la colonna
mostra `1e-06` e non cresce più: un source meter tiene la corrente entro il suo **limite di corrente**, 1 µA se gli strumenti non ne imposta un altro, e il diodo simulato ne assorbirebbe di più. Su un insieme di strumenti vero il limite si imposta per
canale ([Gli strumenti](../use/instruments.md#limits)).

Il source meter simulato ha tre canali indipendenti: `a` e `b` sono gate e drain di un transistor fittizio, mentre
`c` è un diodo verso massa. Senza `--role`, a `smu` viene assegnato `a`, cioè il gate, che perde soltanto circa
10 pA per volt, e la tabella mostra quindi solo rumore. Il simulatore e i suoi limiti sono descritti in
[Test](testing.md); per una curva vera serve un source meter vero sugli strumenti.

Anche qui i valori che il modulo non accetterebbe vengono rifiutati, prima che parta qualsiasi cosa. Ctrl+C equivale a
Ferma ([Ferma, Pausa e tempo](pacing.md)).

Per vedere il plugin nell’app si apre **Impostazioni**{.ui}, **Plugin**{.ui}, si preme
**Aggiungi da una cartella…**{.ui} e si sceglie la cartella. Il plugin viene usato dove si trova, quindi le modifiche
hanno effetto dopo **Aggiorna**{.ui} (maggiori dettagli in [I plugin nelle Impostazioni](../use/plugins.md#add-folder)).
In alternativa si può copiare la cartella, senza `.venv` ma con `uv.lock`, nella cartella `plugins` (si veda
[Dove l’app cerca i plugin](index.md#where)). A quel punto l’esperimento compare nella schermata **Esperimenti**{.ui}
come `IV curve`: il nome, come le etichette dei parametri e delle colonne, resta in inglese finché non c’è un
`strings.toml` ([Etichette in più lingue](languages.md)). La prima volta che lo si apre l’app prepara l’ambiente, e
serve qualche istante. Resta solo da assegnare un canale a `smu` nella schermata **Strumenti**{.ui} e avviare
l’esperimento come qualsiasi altro, come spiegato in [Eseguire una misura](../use/run.md). Senza strumenti veri si
attivano lì gli strumenti simulati e si assegna a `smu` il canale `c` del source meter simulato, il diodo usato in
questa pagina ([Provare con gli strumenti simulati](../use/instruments.md#simulated)).

Se la schermata segnala che un plugin non può essere letto, il comando `check` lanciato nella sua cartella dice che
cosa manca; una volta corretto il problema si preme **Aggiorna**{.ui}.

Si prosegue con [i test](testing.md), che non hanno bisogno dell’app.
