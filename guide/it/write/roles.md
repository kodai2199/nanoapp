# Ruoli e impostazioni

Negli esempi visti finora ogni ruolo corrispondeva a un solo canale, sempre obbligatorio. Un ruolo però può anche essere
facoltativo oppure accettare un elenco di canali; può inoltre portare con sé delle impostazioni per ciascun canale scelto e
stabilire che cosa succede al canale quando la misura finisce.

!!! abstract "In breve"
    - `X | None = None` rende un ruolo facoltativo, mentre `list[X] = Roles(...)` accetta un numero qualsiasi di canali.
    - Con `each=` e una classe `Settings`, ogni canale scelto riceve parametri propri.
    - `at_end` stabilisce se a fine misura un canale torna a zero o può restare dov’è.

Gli esempi sono tratti dal lock-in sweep, un esperimento di prova che fa variare fino a sei sorgenti DC e legge un lock-in e,
se serve, anche un voltmetro.

## La dichiarazione {#declaration}

I ruoli sono gli argomenti che seguono `run`, e l’annotazione di ciascuno è un tipo.

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:declaration"
```

- `lockin: LockIn` ha la forma già nota: un solo canale, obbligatorio.
- `sources: list[DCSource] = Roles(...)` è un elenco, in cui l’utente sceglie da zero a sei sorgenti DC.
- `meter: Voltmeter | None = None` è facoltativo, e l’utente può lasciarlo vuoto.

`LockIn`, `DCSource` e `Voltmeter` sono tipi. La pagina sui driver spiega come [dichiararne uno
proprio](driver.md#own-kind) e come [usare quello di un altro plugin](driver.md#other-plugin).

## Un canale o nessuno {#optional}

Con `X | None = None` il ruolo diventa facoltativo: finché l’utente non sceglie un canale, il modulo mostra
**Nessuno**{.ui}. La funzione riceve il canale scelto, oppure `None` se non ne è stato scelto nessuno. Di conseguenza:

- prima di usare `meter` si controlla `if meter is not None:`, e solo in quel caso si aggiunge la sua colonna, come
  spiegato in [Colonne e grafici dai parametri](layout.md);
- il valore predefinito è sempre `None`, e non ne sono ammessi altri.

In questo modo la misura può fare a meno dello strumento, e il modulo lo dice chiaramente invece di chiedere un canale
che non serve.

## Un elenco di canali {#lists}

Un ruolo a elenco si dichiara con `list[X] = Roles(min=0, max=None, each=..., at_end=...)`, passando tutti gli argomenti
per nome:

- `min` e `max` fissano il numero minimo e massimo di canali che la misura può prendere; con `max=None` non c’è un limite
  superiore;
- `each` è una classe `Settings` con le impostazioni che accompagnano ogni canale scelto, descritte [più
  avanti](#settings);
- `at_end` indica che cosa il ruolo ammette a fine misura, come spiegato in [A fine misura](#at-end);
- `label` e `help` sono i testi del modulo, come per `Param`.

La funzione riceve un elenco con i canali nell’ordine in cui l’utente li ha scelti; se `min` è 0 e non ne è stato scelto
nessuno, l’elenco è vuoto. Nel modulo compare una riga per canale, ciascuna con un pulsante per toglierla, e un pulsante
**Aggiungi: Sorgente DC** che prende il nome dal tipo. Lo stesso canale non può occupare due ruoli, perciò il modulo
propone solo i canali ancora liberi. Il numero di canali viene verificato prima dell’avvio, quindi il codice non ne
riceve mai meno di `min` né più di `max`.

### Provare senza l’app {#try}

`python -m nanoapp_sdk run` collega i ruoli al source meter simulato dell’SDK; per un ruolo a elenco si scrive
`--role sources=a,b` oppure un `--role` per ogni canale. In questo modo, però, si raggiungono solo i ruoli di tipo source
meter (e `kinds.Raw`). Per un lock-in o per qualsiasi altro tipo si passa invece da `testing.start(experiment, roles={...}).wait()`,
fornendo un oggetto driver come il lock-in simulato di `plugins/sim-lock-in`. A un ruolo a elenco si passa un elenco di
coppie `(driver, canale)`, a cui un terzo elemento aggiunge le impostazioni; i dettagli sono nella pagina sui
[test](testing.md). Se `roles` manca, `testing.start` collega solo i ruoli source meter e `Raw` e rifiuta tutti gli altri
tipi.

## Impostazioni per ogni canale {#settings}

Alcune informazioni riguardano il singolo canale e non l’esperimento: se una sorgente resta fissa o viene fatta variare,
tra quali valori e con quanti punti. Per raccoglierle si scrive una classe `Settings`, che ha l’aspetto degli argomenti
di un esperimento: ogni attributo è un `Param` del tipo corrispondente.

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:settings"
```

Passando `each=Source`, ogni riga dell’elenco riceve questi campi, con tipi, limiti ed etichette nelle due lingue. Grazie
a `when` (descritto in [Il modulo](form.md#when)) il modulo mostra "Valore" solo quando la sorgente è fissa, e i campi
dello sweep solo quando viene fatta variare.

L’esperimento legge le impostazioni direttamente dal canale:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:settings-read"
```

`source.settings.use` e `source.settings.value` contengono quanto l’utente ha scritto nella riga di quella sorgente. Un
campo nascosto dal proprio `when` non esiste, quindi va letto solo sotto la stessa condizione. Un parametro `File` non
può fare da impostazione. La coda, le serie e la registrazione della misura conservano le impostazioni come qualsiasi
altro parametro, e una serie può eseguire una voce per ciascun valore di un’impostazione di una sorgente.

Le impostazioni stanno sul ruolo, e non in un lungo elenco di parametri, perché così aggiungere una sorgente porta con
sé le relative impostazioni e toglierla le fa sparire. Il `check` dell’esperimento legge direttamente
`source.settings.use`, senza dover associare "sorgente 3" a "start sorgente 3".

## Che cosa dice una scelta al codice: i suoi limiti {#limits}

`check`, `layout`, `plan` e `confirm` ricevono ogni canale scelto come un `Pick`: `role`, `index`, `channel`, `kind`,
`settings`, `at_end`, `limits`, `model` e `switches`. `limits` è un dizionario in sola lettura dei limiti che il canale ha per questa misura,
come `max_voltage` o `max_edge`; è `{}` se il tipo non ne ha. Un limite lasciato vuoto dall’utente non compare fra le
chiavi:

```python
--8<-- "plugins/pulses/pulses/checks.py:edge"
```

Qui `picks` associa il nome di un ruolo al suo `Pick` e `words` costruisce il messaggio nelle due lingue. `max_edge` è facoltativo, quindi `.get` dà `None` se l’utente non ne ha impostato uno. Il modulo può così dire che lo
strumento non ammette salti diretti prima che la misura parta. Che cos’è `max_edge` e come lo usa una misura: [Salti
diretti](pacing.md#edges).

Altri due dati si conoscono senza connettersi. `model` è il nome che il driver dà al canale (`"Keithley 2612"`), oppure
`None` se non è noto. `switches` è `{chiave: {"label": {"en": ..., "it": ...}, "on": True o False}}`: le opzioni sì/no che il
driver del canale dichiara ([Interruttori](driver.md#switches)) e se ciascuna è attiva in questa misura. Il `confirm` di
Impulsi li usa per dire il modello di ogni canale e la sua verifica dell'uscita; le stesse righe le dà `testing.confirm`
([Test](testing.md)).

## A fine misura: azzerare o lasciare acceso {#at-end}

Quando una misura finisce, ogni canale che ha usato torna nel suo stato sicuro: una sorgente DC, ad esempio, scende a
passi fino a 0 V. Un tipo può però ammettere anche un’altra conclusione, **keep**, che lascia il canale al suo valore
con l’uscita accesa. Il riferimento di un lock-in, per esempio, non si spegne mai: l’unica possibilità è lasciarlo
acceso.

Il tipo del driver elenca le conclusioni che ammette, e la prima è quella predefinita. Un ruolo può restringere questa
scelta, e il modulo propone solo le conclusioni ammesse da entrambi:

```python
--8<-- "packages/nanoapp-core/tests/plugins/keeps/keeps.py:at_end"
```

- `at_end=("keep", "zero")` su un ruolo indica che la misura può fare l’una o l’altra cosa e che, se non si sceglie
  altrimenti, lascia acceso.
- Se un ruolo ammette entrambe le conclusioni, il modulo mostra per ogni canale **Alla fine**{.ui} con **Azzera**{.ui} e
  **Lascia acceso**{.ui}; se ne ammette una sola, non c’è nulla da scegliere.
- `Role(...)` raccoglie le opzioni di un ruolo singolo e `Roles(...)` quelle di un ruolo a elenco; entrambi accettano
  `each`, `at_end`, `label` e `help`.

Dal punto di vista dell’utente le cose vanno così:

- **Azzera** porta il canale a passi fino al suo valore sicuro, come sempre.
- Con **Lascia acceso** il canale resta dov’è. Il risultato della misura lo segnala (ad esempio "gate lasciato acceso a
  1.20 V"), la registrazione della misura lo conserva e gli strumenti mostrano il canale come lasciato acceso, con un
  pulsante **Azzera**{.ui}.
- Un canale resta acceso solo se la misura si conclude o l’utente la ferma. Se la misura fallisce (un errore, un programma
  che si chiude, uno strumento che smette di rispondere), NanoApp prova a portare a zero tutti i canali, anche quelli
  lasciati accesi, e segnala come non in sicurezza lo strumento che non riesce a raggiungere.
- Un canale lasciato acceso spetta alla prima misura successiva che lo sceglie: questa parte dal valore a cui il canale
  era rimasto, e la sua registrazione lo riporta. Qualsiasi altra misura che voglia usare quel canale viene invece
  rifiutata ("aux1 lasciato acceso a 0.50 V: azzerarlo dagli strumenti"), e la coda si mette in attesa indicandone il motivo.

Nelle misure con lock-in capita spesso che il gate debba restare acceso tra una misura e l’altra, e un rifiuto è
comunque più sicuro di una tensione inattesa. Nell’esperimento non va scritto nulla di tutto questo: è l’SDK ad applicare
la conclusione scelta quando la funzione termina, fallisce o viene fermata, e il codice non imposta mai da sé lo stato di
canale lasciato acceso.

In un test la conclusione si sceglie con `testing.start(..., at_end={...}).wait()`, e `result.kept` elenca i canali rimasti
accesi (si veda la pagina sui [test](testing.md)).

Avanti: [il modulo](form.md).
