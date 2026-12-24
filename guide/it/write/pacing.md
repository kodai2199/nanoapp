# Ferma, Pausa e tempo

Che cosa succede quando l’utente preme **Ferma**{.ui} o **Pausa**{.ui}, e come si cadenzano le letture nel tempo. Gli
esempi usano la curva di uscita di `fet-sweeps`, un plugin che si installa con l’app: una scansione di drain per ogni tensione di
gate, con un’attesa dopo ogni cambio di tensione.

## Una scansione con un’attesa {#sweep}

```python
--8<-- "plugins/fet-sweeps/fet_sweeps.py:sweeps"
```

`legs` prepara l’elenco delle tensioni di drain e `walk`, in `fet_core.py`, porta il gate su ciascun livello e il drain
lungo quell’elenco, restituendo ogni punto quando si è assestato:

```python
--8<-- "plugins/fet-sweeps/fet_core.py:walk"
```

Nel ciclo ci sono due cose da vedere:

- `run.sleep(settle)` aspetta che lo strumento si assesti dopo ogni cambio di tensione. È un punto di controllo
  ([più avanti](#checkpoints)).
- `run.progress(done, total)` dice all’app a che punto è la misura; un ciclo scritto a mano la chiama
  ([Letture a intervalli di tempo](#time)).

`run.log(...)` scrive una riga nel registro della misura. Il source meter tiene la corrente entro il suo
**Limite di corrente (compliance)**{.ui} ([Gli strumenti](../use/instruments.md#limits)); un ciclo che deve fermarsi a una
corrente propria controlla ogni lettura, la registra nel registro e si ferma con `break`. L’uscita torna comunque a 0 V.

## Quando agiscono Ferma e Pausa {#checkpoints}

**Ferma**{.ui} e **Pausa**{.ui} non interrompono il codice a metà di una riga: hanno effetto a un **punto di
controllo**. Sono punti di controllo tutte le chiamate a `run` (`emit`, `log`, `progress`, `sweep`, `sleep`) e tutte
le chiamate a uno strumento. Un’attesa lunga lo è per tutta la sua durata: `run.sleep(settle)` termina subito se si
preme Ferma, e il tempo passato in pausa non viene conteggiato. Per questo si usa sempre `run.sleep` e mai
`time.sleep`.

- **Pausa** sospende l’esperimento al punto di controllo successivo finché non si preme
  **Riprendi**{.ui}.
- **Ferma** solleva `Aborted` al punto di controllo successivo, e il canale torna a 0 V. `Aborted` non è un errore
  come gli altri: `except Exception` non lo cattura, e non va catturato. Le operazioni di pulizia vanno in un blocco
  `finally`.

Se un ciclo non contiene né chiamate a `run` né chiamate a uno strumento, al suo interno serve un `run.check()`;
altrimenti Ferma deve aspettare che il ciclo finisca.

Senza l’app, Ctrl+C equivale a Ferma. Per provarlo, nella cartella `plugins/fet-sweeps` di una copia del repository di NanoApp, basta `settle=1`, che
lascia un secondo tra un punto e l’altro; il plugin ha tre esperimenti, quindi il comando indica quale lanciare:

```sh
uv run python -m nanoapp_sdk run fet_sweeps:output_curve --role gate=a --role drain=b --set settle=1
```

```text
     vds (V)        vg (V)       ids (A)        ig (A)
           0             0             0             0
         0.5             0   9.93203e-12             0
           1             0   9.89837e-12             0
stopped: 3 points; the instruments are at their safe state
```

Il numero dopo `stopped:` è il punto in cui Ctrl+C ha fermato la misura e cambia da un’esecuzione all’altra.

## Salti diretti: jump, max_edge e check_level {#edges}

`set_voltage` su un source meter procede a gradini: una variazione più grande di `max_step` viene fatta in più passi, con un’attesa
fra l’uno e l’altro. Un impulso è il contrario, un solo comando verso il nuovo livello. `jump(volts)` invia esattamente
un `set_voltage` e non procede mai a gradini:

```python
--8<-- "plugins/pulses/pulses/measure.py:jump"
```

Ciò che lascia passare un salto è il `max_edge` del canale, il "Salto diretto massimo" che l’utente imposta sullo
strumento, in V. È facoltativo e vuoto di default, e in quel caso il canale non ammette salti diretti:

- `jump` solleva `LimitError` se non c’è un `max_edge`, se il livello supera `max_voltage` o se la variazione rispetto
  all’ultimo livello è più grande di `max_edge`. In nessuno di questi casi viene impostato un livello.
- Se la misura non ha ancora impostato un livello sul canale, `jump` rilegge prima la tensione per conoscere la variazione.
- È un punto di controllo come ogni chiamata a uno strumento: Stop e Pausa agiscono anche qui.

Una misura che salta dovrebbe dirlo prima di partire: si controlla la sequenza con `picks[...].limits.get("max_edge")`
in `check`, come in [Che cosa dice una scelta al codice](roles.md#limits), così l’utente vede la riga troppo grande e
non una misura fallita.

`check_level(volts)` rifiuta un livello che il canale non può dare e non imposta alcun livello. Se il driver ha un metodo
`check_level(channel, volts)`, decide lui, e il driver Keithley lo fa rispetto all’inviluppo dello strumento; altrimenti
il limite è il minore fra `max_voltage` e 200 V. Si chiama all’inizio della misura, sul canale, per rifiutare un
livello sbagliato prima del primo cambio:

```python
--8<-- "plugins/keithley/keithley/base.py:check_level"
```

Il `check_level` di un driver solleva `LimitError` con una frase su cui l’utente può agire.

## La colonna elapsed {#elapsed}

NanoApp aggiunge a ogni punto una colonna, `elapsed`, con i secondi trascorsi dall’inizio della misura, pause
comprese. È l’unico nome riservato e non si può usare in un grafico: per disegnare la corrente in funzione del tempo
bisogna dichiarare ed emettere una propria colonna di tempo ([riferimento](reference.md#names)).

## Letture a intervalli di tempo {#time}

Un esperimento che, invece di fare lo sweep di un valore, legge ogni pochi secondi per un certo tempo ha bisogno del
numero di punti e di un’attesa. Il numero di punti è la durata divisa per l’intervallo, più uno, perché c’è una
lettura a 0 s e una alla fine. Va calcolato con `round` e non con `int` (`0.3 / 0.1` vale `2.9999999999999996`), e
all’intervallo si dà un `min` nel suo `Param`, in modo che non possa valere zero. Con `run.progress(done, total)` si
comunica all’app a che punto è la misura: `run.sweep` lo fa da sé, mentre un ciclo scritto a mano deve chiamarlo.
Ecco un frammento in cui `duration` e `interval` sono parametri in secondi, `smu` è un ruolo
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
