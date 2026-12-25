# Il primo esperimento

Una curva IV: si imposta una tensione, si legge la corrente, si ripete. La prima versione la scrive NanoApp, poi la
si modifica. Servono NanoApp, un editor di testo e, la prima volta, la rete. Nessuno strumento è necessario.

## Creare il plugin {#folder}

1. Si apre **Impostazioni**{.ui} (<kbd>Ctrl ,</kbd>), poi **Plugin**{.ui}, e si preme **Nuovo plugin…**{.ui}. Lo stesso
   pulsante è nella schermata **Esperimenti**{.ui} finché non ce n’è nessuno.
2. Si sceglie **IV curve**, si scrive il nome `Diode test` e si preme **Crea**{.ui}.
3. Compare la riga **Diode test** con **Preparazione…**{.ui}: scarica, una volta sola, quello che serve al plugin.
   Si aspetta **Pronto**{.ui}.
4. Si preme **Mostra cartella**{.ui}.

![La finestra Nuovo plugin: i tre esempi, il nome Diode test e la cartella che verrà creata](../assets/pictures/new-plugin.png)

La cartella è il proprio plugin:

| File | Contenuto |
|---|---|
| `iv_curve.py` | L’esperimento. È il file da modificare. |
| `test_iv_curve.py` | I suoi test, che non hanno bisogno né dell’app né di uno strumento ([test](testing.md)). |
| `pyproject.toml` | Nome del plugin, che cosa richiede e che cosa offre. |
| `uv.lock` | Lo scrive l’app: la versione esatta di ogni pacchetto. Va lasciato dov’è. |

## Eseguirlo nell’app {#app}

1. Senza strumenti veri, si attivano quelli simulati: in **Impostazioni**{.ui}, **Strumenti simulati**{.ui} su
   **Attivo**{.ui}.
2. In **Strumenti**{.ui} si preme **Aggiungi strumento**{.ui}, si sceglie il source meter simulato (`SIM::1`) e lo
   si aggiunge. Con un source meter vero si aggiunge quello.
3. Il suo canale `c` è un diodo. Se ne impostano i limiti: **Tensione massima**{.ui} `5`, **Salto massimo**{.ui} `0.5`,
   **Attesa tra i passi**{.ui} `0.05`, **Limite di corrente (compliance)**{.ui}
   `10 mA` (la casella parte in µA: si scrive anche l’unità); poi si preme **Conferma i limiti**{.ui}.
   Con il valore predefinito di 1 µA la curva si appiattirebbe ([Impostare i limiti di sicurezza](../use/instruments.md#limits)).
4. In **Esperimenti**{.ui} si apre **Diode test**, si assegna a `smu` il canale `c`, si preme **Conferma i collegamenti**{.ui}
   e poi **Avvia**{.ui}.

![Il modulo di Diode test: il collegamento e i tre parametri](../assets/pictures/run-iv-form.png)

## Modificare, riaprire, riavviare {#edit}

Si apre `iv_curve.py` nell’editor e si aggiunge un’attesa tra l’impostazione della tensione e la lettura della
corrente. Il nuovo argomento va tra gli altri:

```python
    wait: float = Param(0.1, unit="s", min=0, label="Wait"),
```

e il ciclo diventa:

```python
    for n in range(points):
        volts = start + (stop - start) * n / (points - 1)
        smu.set_voltage(volts)
        run.sleep(wait)
        run.emit(v=volts, i=smu.measure_current())
```

Si salva. L’app aperta continua con il codice che aveva quando si è aperta. **Si chiude NanoApp e la si riapre**:
ora il modulo ha il campo **Wait**. Premendo **Avvia**{.ui} gira il codice nuovo.

Ora si lascia una parentesi aperta, si salva e si riapre. In **Esperimenti**{.ui} la scheda del plugin, `diode-test`,
dice **Non si può aprire**{.ui} e indica file e riga, ad esempio `iv_curve.py:14: SyntaxError: '(' was never closed`.
Si corregge il file, si salva e si preme **Prepara di nuovo**{.ui} sulla scheda. Il pulsante serve solo per un plugin che
non si è potuto leggere; uno già letto viene riletto quando si riapre NanoApp.

Riaprendo l’app si chiudono anche gli strumenti. Mentre si scrive un ciclo conviene provarlo
[dal terminale](#sync-run), che non richiede riaperture.

## Il file dell’esperimento {#code}

`iv_curve.py`, come l’ha scritto l’app:

```python
--8<-- "packages/nanoapp-core/src/nanoapp_core/examples/iv-curve/iv_curve.py:imports"


--8<-- "packages/nanoapp-core/src/nanoapp_core/examples/iv-curve/iv_curve.py:experiment"
```

`@experiment` contrassegna la funzione. Il primo argomento è sempre `run`, l’oggetto che comunica con l’app mentre
l’esperimento è in corso; qui serve a registrare i punti. Ogni altro argomento è un parametro o uno strumento.

Il suo `pyproject.toml`, senza la riga che dice da dove viene l’SDK (la scrive l’app) e senza la parte generata:

```toml
--8<-- "packages/nanoapp-core/src/nanoapp_core/examples/iv-curve/pyproject.toml:project"
--8<-- "packages/nanoapp-core/src/nanoapp_core/examples/iv-curve/pyproject.toml:tools"
```

L’SDK è la piccola libreria che il plugin importa. `entries` dice che cosa offre il plugin: la funzione `iv_curve`
di `iv_curve.py`. Se si rinomina il file o la funzione, il nome nuovo va scritto lì.

## I parametri {#params}

Un parametro è un numero, un intero, un testo, un interruttore o un file che l’utente inserisce nel modulo prima di
**Avvia**{.ui}. Si scrive come argomento con un valore predefinito `Param`:

- Il tipo viene dall’annotazione: `float`, `int`, `bool`, `str` o `File`. È obbligatorio.
- Il primo valore di `Param` è quello che il modulo mostra.
- `unit` compare accanto al campo. `min` e `max` limitano il valore, estremi compresi; un valore fuori viene
  rifiutato prima che parta qualsiasi cosa.
- `label` dà il nome al campo e `help` è una frase sotto (i campi affiancati ne condividono una riga). Senza `label`
  il nome dell’argomento viene reso leggibile: `vg_start` diventa "Vg start". I testi italiani non si scrivono qui:
  vanno in `strings.toml` ([Etichette in più lingue](languages.md)).

Nella funzione un parametro è un valore normale. Tutte le firme sono nel [riferimento API](api.md).

## I ruoli {#roles}

Un esperimento dice che cosa gli serve, non quale strumento. `smu: kinds.SourceMeter` è un **ruolo**: un canale che
imposta una tensione e legge tensione e corrente. In **Strumenti**{.ui} si aggiungono gli strumenti, e nel modulo
dell’esperimento si sceglie il canale che fa da `smu` ([Gli strumenti](../use/instruments.md)): così l’esperimento
funziona con qualunque source meter. Un argomento ruolo non ha valore predefinito.

L’SDK applica i limiti di sicurezza degli strumenti a ogni chiamata, e quando l’esperimento finisce, comunque
finisca, il canale torna a 0 V: per questo la funzione termina con un commento. Altri tipi, ruoli facoltativi e
liste di canali: [Ruoli e impostazioni](roles.md) e il [riferimento](reference.md#kinds).

## Le colonne {#columns}

`columns` associa a ogni nome registrato un’unità; `Column("V", label=...)` aggiunge un’etichetta per tabelle e
assi (senza, il nome viene reso leggibile). `run.emit(v=volts, i=amps)` registra un punto: i nomi devono essere
esattamente le colonne dichiarate, e uno mancante o sconosciuto è un errore che lo nomina. Un valore è un numero,
un testo o un booleano.

Una colonna di parole ha unità `""`. Questo registra una nota accanto a ogni lettura, su un elenco di tensioni
scritto a mano:

```python
columns={"v": "V", "i": "A", "note": ""}
```

```python
    for volts in [0.0, 0.5, 1.0]:
        smu.set_voltage(volts)
        note = "off" if volts == 0 else "on"
        run.emit(v=volts, i=smu.measure_current(), note=note)
```

Per aspettare si usa `run.sleep(secondi)` e non `time.sleep`: Ferma e Pausa agiscono durante l’attesa
([Ferma, Pausa e tempo](pacing.md#sweep)).

## I grafici {#plots}

`plots` elenca i grafici disegnati durante la misura: `("v", "i")` mette `v` sull’asse orizzontale e `i` su quello
verticale. Altre disposizioni, anche con assi logaritmici: [Colonne e grafici dai parametri](layout.md).

## Senza l’app: il terminale {#sync-run}

Il comando `nanoapp` fa in un terminale quello che fa l’app, senza bisogno di riaprirla. Su Windows si scrive in
PowerShell, altrove nel terminale. Con lo zip portatile e con winget il percorso è diverso:
[Il comando nanoapp](../use/install.md#command). I comandi che cominciano con `uv` richiedono anche `uv`
([Installare uv](index.md#uv)).

`nanoapp new` crea un plugin, come **Nuovo plugin…**{.ui}. Stampa la cartella creata. Ci si sposta con `cd` seguito da
quella cartella, tra virgolette se contiene spazi; il resto di questa sezione si scrive lì. Se **Diode test** è
già stato creato nell’app, si salta il primo comando e si va nella cartella aperta da **Mostra cartella**{.ui}.

```sh
nanoapp new iv-curve "Diode test"
```

`nanoapp run` deve sapere quali strumenti usare. Si salva questo nella cartella del plugin come `instruments.toml`:

```toml title="instruments.toml"
[instruments.meter]                  # "meter" è un nome a scelta
plugin = "sim-source-meter"          # il plugin con il driver
address = "SIM::1"                   # dove si trova lo strumento
limits = { max_voltage = 5, current_limit = 0.01 }   # volt, ampere

[roles]
smu = "meter:c"                      # ruolo = strumento:canale
```

- Una tabella `[instruments.NOME]` per ogni strumento. `plugin` è un nome dell’elenco stampato da `nanoapp plugins`.
- `address` è ciò a cui il driver si collega: `SIM::1` per lo strumento simulato, un nome di risorsa VISA come
  `GPIB0::24::INSTR` per uno vero.
- `limits` vale per tutti i canali dello strumento: `max_voltage` in volt, `current_limit` in ampere e,
  facoltativi, `max_step` in volt e `step_delay` in secondi. Un canale usato da una misura ha bisogno di almeno un
  limite. Senza `current_limit` un source meter tiene la corrente a 1 µA.
- `[roles]` dice quale canale fa ogni ruolo. Il nome del ruolo è quello dell’argomento della funzione.

```sh
nanoapp plugins
```

L’app tiene aggiornata la parte generata di `pyproject.toml` per sé, non nella propria cartella. Quindi dopo aver
cambiato il modulo (un parametro, una colonna, un ruolo, un nome o un’etichetta) la si scrive con `sync` prima di
`nanoapp run`, prima dei test e prima di condividere il plugin. `check` dice soltanto se è aggiornata. Se il codice
ha un errore, `sync` lo stampa in una riga con file e numero di riga.

```sh
uv run python -m nanoapp_sdk sync
```

```text
pyproject.toml is already up to date
```

```sh
uv run python -m nanoapp_sdk check
```

```text
the manifest matches the code
```

```sh
nanoapp run diode-test --instruments instruments.toml --set points=20
```

`diode-test` è il nome della cartella: il nome dato, in minuscolo, con `-` al posto degli spazi.
`--set NOME=VALORE` cambia un parametro; si ripete per cambiarne altri. La misura stampa una tabella con le colonne
`v (V)` e `i (A)`, una riga per punto, e termina con `done: 20 points`. Sotto circa 0,3 V la corrente è il rumore
del simulatore, intorno a 1 nA; sopra, il diodo si accende. Ctrl+C equivale a Ferma. Non si salva nulla se non lo
si chiede ([Scrivere un’analisi](analysis.md#app) salva le misure).

Si eseguono anche i test:

```sh
uv run pytest
```

I test in `test_iv_curve.py` descrivono l’esempio com’era appena creato. Dopo aver cambiato una colonna, un
parametro o un nome, si modificano i test che li usano, oppure si eliminano; altrimenti falliscono.

### Un plugin in un’altra cartella {#elsewhere}

`nanoapp new iv-curve "Diode test" --to lab` crea il plugin dentro `lab`, una cartella che esiste già, come
`lab/diode-test`, invece che nella cartella dei plugin di NanoApp. Poi lo si aggiunge con **Aggiungi da una cartella…**{.ui} in **Impostazioni**{.ui},
**Plugin**{.ui}, e da quel momento lo trovano sia l’app sia `nanoapp`; oppure si passa `--plugins lab` a
`nanoapp plugins`, `nanoapp instruments` e `nanoapp run`: la cartella che contiene i plugin, o quella di un solo plugin. Si
può ripetere. `--plugins` sostituisce le cartelle in cui NanoApp cerca, quindi tutti i plugin che la misura
richiede, compreso quello del driver, devono trovarsi nelle cartelle indicate.

## Errori comuni {#mistakes}

| Che cosa succede | Che cosa si vede |
|---|---|
| Manca una parentesi o una virgola | `iv_curve.py:14: SyntaxError: '(' was never closed`, oppure `invalid syntax` con un suggerimento |
| Un nome è scritto male | `failed: NameError: name 'begin' is not defined (iv_curve.py, line 40)`, quando la misura ci arriva |
| `run.emit` nomina una colonna non dichiarata | `ValueError: unknown column 'volt'; the declared columns are: v, i` |
| Un parametro non ha il tipo | `argument 'points': the type must be float, int, bool or str ...` |
| Una tensione supera il limite | `LimitError: smu: -1000.0 V is beyond the limit of 5.0 V (max_voltage)` |
| Il canale non ha limiti | `error: meter:c has no limits` |
| La funzione o il file sono stati rinominati | `pyproject.toml, line 20: “iv_curve:iv_curve” is not in the plugin. If you renamed it, write the new name there.` |
| `nanoapp run` dopo aver cambiato il modulo senza `sync` | `The manifest of “diode-test” no longer matches its code (differs in: parameters). Run “uv run python -m nanoapp_sdk sync” in …/diode-test.` |

Due cose da sapere sul proprio codice:

- Il codice fuori dalle funzioni gira ogni volta che NanoApp si apre, quando legge il plugin. Strumenti, calcoli
  lunghi e cicli vanno dentro le funzioni. Un file che dopo 60 secondi non ha finito di caricarsi viene fermato e
  indicato.
- L’app esegue una copia della cartella e poi la elimina, quindi un file che il codice scrive accanto a sé va
  perso. Ciò che si vuole conservare si registra con `run.emit` o `run.log`: entrambi finiscono nella cartella della
  misura. Leggere un file di dati accanto al codice va bene: `Path(__file__).parent / "table.csv"` dà il file
  com’era quando il plugin è stato letto.

Si prosegue con [i test](testing.md), poi con [un driver](driver.md).
