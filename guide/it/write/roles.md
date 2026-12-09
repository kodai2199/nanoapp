# Ruoli e relative impostazioni

Un ruolo è un argomento strumento del tuo esperimento. Finora ogni ruolo era un canale, sempre
presente. Questa pagina mostra le altre forme: un ruolo che può restare vuoto, un ruolo che prende
un elenco di canali, le impostazioni che ogni canale scelto porta con sé e che cosa succede a un
canale quando la misura finisce.

Gli esempi vengono dallo sweep lock-in, un esperimento di prova che fa variare fino a sei sorgenti
DC e legge un lock-in, con un voltmetro se lo vuoi.

## La dichiarazione {#declaration}

Guarda gli argomenti dopo `run`. Ognuno che ha un tipo come annotazione è un ruolo.

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:declaration"
```

- `lockin: LockIn` è la forma che conosci: un canale, sempre obbligatorio.
- `sources: list[DCSource] = Roles(...)` è un elenco: l'utente sceglie da zero a sei sorgenti DC.
- `meter: Voltmeter | None = None` è facoltativo: l'utente può lasciarlo vuoto.

`LockIn`, `DCSource` e `Voltmeter` sono tipi. Da dove vengono lo trovi in
[Un driver](driver.md#own-kind) e in [Usare il tipo di un altro plugin](driver.md#other-plugin).

## Un canale, o nessuno {#optional}

Scrivi `X | None = None` e il ruolo è facoltativo. Nel modulo il ruolo mostra **Nessuno**{.ui} finché
l'utente non sceglie un canale. Nel tuo codice l'argomento è il canale, oppure `None` se non ne è
stato scelto nessuno:

- Controlla `if meter is not None:` prima di chiamarlo, e aggiungi la sua colonna solo allora (vedi
  [Colonne e grafici dai parametri](layout.md)).
- Il valore predefinito è sempre `None`: un ruolo facoltativo non ne ha un altro.

Perché: una misura può così fare a meno di uno strumento, e il modulo lo dice invece di chiedere un
canale che non serve.

## Un elenco di canali {#lists}

Un ruolo a elenco si scrive `list[X] = Roles(min=0, max=None, each=..., at_end=...)`.

- `min` e `max` limitano quanti canali sceglie la misura. `max=None` vuol dire nessun limite
  superiore. `min` vale 0 se non lo scrivi.
- `each` è una classe `Settings`: le impostazioni che ogni canale scelto porta con sé. Vedi sotto.
- `at_end` dice quali finali il ruolo permette. Vedi [Alla fine](#endings).
- `label` e `help` sono i testi del modulo, come per un `Param`.

La tua funzione riceve un elenco, nell'ordine in cui l'utente ha scelto i canali. L'elenco è vuoto
se l'utente non ne ha scelti e `min` è 0. Nel modulo il ruolo mostra una riga per ogni canale, un
pulsante per aggiungerne uno con il nome del tipo ("Aggiungi Sorgente DC") e uno per toglierlo.

Un canale non riempie mai due ruoli: il modulo offre solo i canali liberi. Il numero è controllato
prima che la misura parta, quindi il tuo codice non vede mai meno di `min` né più di `max` canali.

## Impostazioni per ogni canale {#settings}

Alcuni dati appartengono al canale e non a tutto l'esperimento: se una sorgente resta fissa o
varia, da dove a dove, in quanti punti. Mettili in una classe `Settings`. Somiglia agli argomenti di
un esperimento: ogni attributo è un `Param` con il suo tipo.

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:settings"
```

Passala come `each=Source` e ogni riga dell'elenco riceve questi campi, con tipo, limiti ed
etichette nelle due lingue. Il `when` dei campi (vedi [Il modulo](form.md#when)) mostra "Valore"
solo per una sorgente fissa e i campi della variazione solo per un asse.

Il tuo esperimento le legge dal canale stesso:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:settings-read"
```

`source.settings.use` e `source.settings.value` sono ciò che l'utente ha scritto nella riga di
quella sorgente. Un campo nascosto dal suo `when` non c'è: leggilo solo con la stessa condizione.

Un parametro `File` non può essere un'impostazione.

La coda, una serie e la registrazione della misura conservano le impostazioni come un parametro
qualsiasi. Una serie può anche fare una voce per ogni valore di un'impostazione di una sorgente.

Perché le impostazioni stanno sul ruolo e non in un lungo elenco di parametri: aggiungi una
sorgente e le sue impostazioni arrivano con lei, la togli e se ne vanno. Il controllo
dell'esperimento legge `source.settings.use` e non deve abbinare "la sorgente 3" a "l'inizio della
sorgente 3".

## Alla fine: azzerare o lasciare acceso {#endings}

Quando una misura finisce, ogni canale usato torna al suo stato sicuro. Per una sorgente DC è una
discesa a 0 V. Un tipo può permettere anche un altro finale: **lasciare acceso**, che lascia il canale al
suo valore con l'uscita accesa. Il riferimento di un lock-in, per esempio, non viene mai spento:
può solo restare com'è.

Il tipo del driver dice quali finali permette, e il primo è quello predefinito. Il ruolo può
restringerli, e il modulo offre i finali che permettono entrambi:

```python
--8<-- "packages/nanoapp-core/tests/plugins/keeps/keeps.py:ending"
```

- `at_end=("keep", "zero")` su un ruolo dice che la misura può fare l'uno o l'altro, e lascia acceso per
  impostazione predefinita.
- Quando un ruolo li permette entrambi, il modulo mostra **Alla fine**{.ui} con **Azzera**{.ui} e
  **Lascia acceso**{.ui}, per ogni canale. Quando ne permette uno solo, non c'è nessuna scelta da
  mostrare.
- `Role(...)` contiene le opzioni di un ruolo singolo e `Roles(...)` quelle di un elenco. Prendono
  gli stessi `each`, `at_end`, `label` e `help`.

Che cosa vede l'utente:

- **Azzera** porta il canale al suo valore sicuro, come sempre.
- **Lascia acceso** lascia il canale dov'è. Il risultato della misura lo dice (per esempio "gate
  lasciato acceso a 1.20 V"), la registrazione lo conserva e il banco mostra il canale come lasciato acceso,
  con un pulsante **Azzera**{.ui}.
- Un canale lasciato acceso appartiene alla prossima misura che lo sceglie. Quella misura parte dal valore
  lasciato acceso e la sua registrazione lo dice. Ogni altra misura che vuole il canale viene rifiutata
  ("aux1 lasciato acceso a 0.50 V: azzerarlo dal banco") e la coda si ferma lì con quel motivo.

Perché: una misura con il lock-in ha spesso bisogno di un gate che resti acceso tra due misure, e
un rifiuto chiaro è più sicuro di una tensione a sorpresa.

Non scrivi nulla di tutto questo. L'SDK fa il finale quando la tua funzione ritorna, fallisce o
viene fermata, e il tuo codice non imposta mai da sé lo stato di acceso.

Nei test, `testing.run` restituisce `result.kept`, i canali lasciati accesi; vedi
[Collaudo](testing.md).

Avanti: [il modulo](form.md).
