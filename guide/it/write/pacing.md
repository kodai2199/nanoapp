# Ferma, Pausa e tempo

Che cosa succede quando l’utente preme **Ferma**{.ui} o **Pausa**{.ui}, e come si cadenzano le letture nel tempo. Gli
esempi usano la curva IV più completa qui sotto, che aggiunge a quella del [primo esperimento](first-experiment.md)
un’attesa dopo ogni tensione, una barra di avanzamento, una riga di registro e un limite di corrente.

## La curva IV più completa {#iv-curve}

```python
--8<-- "plugins/iv-curve/iv_curve.py:imports"


--8<-- "plugins/iv-curve/iv_curve.py:experiment"
```

Quattro cose sono nuove, tutte nel ciclo e in due parametri in più:

- `run.sleep(settle)` aspetta che lo strumento si assesti dopo ogni cambio di tensione. È un punto di controllo
  ([più avanti](#checkpoints)).
- `run.progress(n + 1, points)` dice all’app a che punto è la misura.
- `run.log(...)` scrive una riga nel registro della misura.
- `limit` è una corrente che la scansione non deve superare: il source meter non limita da sé la corrente, quindi
  il ciclo controlla ogni lettura, la registra nel registro e si ferma con `break`. L’uscita torna comunque a 0 V.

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

Senza l’app, Ctrl+C equivale a Ferma. Per provarlo, nella cartella della curva IV più completa, basta `settle=1`, che
lascia un secondo tra un punto e l’altro:

```sh
uv run python -m nanoapp_sdk run --role smu=c --set settle=1
```

```text
       v (V)         i (A)
          -1   9.41705e-10
       -0.95  -1.39659e-09
        -0.9  -6.79724e-10
stopped: 3 points; the instruments are at their safe state
```

Il numero dopo `stopped:` è il punto in cui Ctrl+C ha fermato la misura e cambia da un’esecuzione all’altra.

## La colonna elapsed {#elapsed}

NanoApp aggiunge a ogni punto una colonna, `elapsed`, con i secondi trascorsi dall’inizio della misura, pause
comprese. È l’unico nome riservato e non si può usare in un grafico: per disegnare la corrente in funzione del tempo
bisogna dichiarare ed emettere una propria colonna di tempo ([riferimento](reference.md#names)).

## Letture a intervalli di tempo {#time}

Un esperimento che, invece di fare lo sweep di un valore, legge ogni pochi secondi per un certo tempo ha bisogno del
numero di punti e di un’attesa. Il numero di punti è la durata divisa per l’intervallo, più uno, perché c’è una
lettura a 0 s e una alla fine. Va calcolato con `round` e non con `int` (`0.3 / 0.1` vale `2.9999999999999996`), e
all’intervallo si dà un `min` nel suo `Param`, in modo che non possa valere zero. Con `run.progress(done, total)` si
comunica all’app a che punto è la misura: `run.sweep` lo fa da sé, mentre un ciclo scritto a mano deve chiamarlo,
come fa la curva IV più completa. Ecco un frammento in cui `duration` e `interval` sono parametri in secondi, `smu` è un ruolo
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
