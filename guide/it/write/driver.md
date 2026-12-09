# Un driver

Un esperimento chiede un **tipo**, per esempio un source meter. Un **driver** collega quel tipo a uno
strumento reale. Se ne scrive uno per uno strumento che l'app non conosce; gli esperimenti scritti per il
tipo girano poi su di esso senza modifiche.

!!! abstract "In breve"
    - Un driver è una classe costruita su uno o più tipi, segnata con `@driver`; la voce del plugin nomina la classe.
    - I metodi prendono `channel` per primo; l'esperimento li chiama senza.
    - `connect` apre il collegamento e non cambia nulla sullo strumento.
    - Un plugin può offrire insieme esperimenti e driver, e dichiarare tipi propri.

Un plugin di driver ha la stessa cartella di un plugin di esperimento: `pyproject.toml`, un file Python, i
test. La voce nomina una classe, per esempio `entries = ["sim_source_meter:SimSourceMeter"]`.

## Tipo e canali {#kind}

Un **tipo** elenca ciò che un esperimento può chiedere a uno strumento. L'SDK ne ha due:

- `kinds.SourceMeter`: un canale imposta una tensione e legge tensione e corrente (`set_voltage`,
  `measure_voltage`, `measure_current`). Gli appartengono i limiti di sicurezza (tensione massima, salto
  massimo, attesa tra i passi), e riporta il canale a 0 V alla fine della misura.
- `kinds.Raw`: uno strumento intero, a cui si parla con i suoi comandi, `write(command)` e
  `query(command)`. Non viene controllato nulla, quindi i comandi grezzi aggirano i limiti, e non esiste
  uno stato sicuro. Ogni chiamata finisce nel registro della misura come `raw write: <comando>` o
  `raw query: <comando>`.

Un plugin può dichiarare altri tipi (lock-in, voltmetro): vedi [Un tipo tutto proprio](#own-kind).

La classe del driver si costruisce su un tipo e scrive i metodi con `channel` per primo, perché uno
strumento ha spesso più canali: `set_voltage(self, channel, volts)`. L'esperimento scrive la chiamata
senza, perché il banco l'ha già scelto. `@driver` prende:

- `name`: ciò che l'app mostra, come testo o un testo per lingua ([Etichette in più lingue](languages.md)).
- `channels`: i nomi dei canali dello strumento, per esempio `("a", "b")`, tutti diversi. L'utente assegna
  un canale a un ruolo con uno di questi nomi.
- `simulated=True`: il driver finge soltanto. L'app lo marca **Simulato**{.ui}.

Il source meter simulato fornito con l'app si basa sul simulatore dell'SDK, che fornisce i tre metodi, e
aggiunge un indirizzo, un seme e `discover`:

```python
--8<-- "plugins/sim-source-meter/sim_source_meter.py"
```

L'app costruisce la classe senza argomenti, quindi `__init__` non può contare su alcuno. La preparazione sta
nei metodi che l'app chiama:

- `connect(self, address)`, obbligatorio. Apre il collegamento a `address`, digitato dall'utente o scelto da
  `discover`. Se nessuno risponde, si solleva `ConnectionError(f"nothing answers at {address}")`; l'app
  mostra il messaggio accanto allo strumento.
- `identify(self)`, facoltativo. Restituisce una riga, di solito la risposta a `*IDN?`. L'app la mostra come
  nome dello strumento e la richiede di tanto in tanto quando è inattiva, per vedere se lo strumento c'è
  ancora: deve essere rapido e non cambiare nulla.
- `disconnect(self)`, facoltativo. Rilascia il collegamento. Non serve che cambi la tensione: lo fa il tipo
  quando la misura finisce.
- `discover(self)`, facoltativo. Restituisce gli strumenti trovati, ciascuno un indirizzo o una coppia di
  indirizzo e descrizione, così l'app può proporre un elenco quando l'utente aggiunge uno strumento. Non
  richiede una connessione e deve rispondere in pochi secondi: dopo 15 s l'app rinuncia al driver.

Uno scheletro da cui partire. Ogni `...` sta per codice che parla con lo strumento; i commenti dicono che
cosa invierebbe il codice vero, e i comandi veri stanno nel manuale dello strumento.

```python
from nanoapp_sdk import driver, kinds


@driver(name="Acme P100", channels=("a",))
class AcmeP100(kinds.SourceMeter):
    def connect(self, address):
        # apre il collegamento a `address` e chiede chi c'è; non accende nulla
        ...

    def identify(self):
        # restituisce la risposta dello strumento a "*IDN?", una riga di testo
        ...

    def disconnect(self):
        # rilascia il collegamento
        ...

    def set_voltage(self, channel, volts):
        # invia il comando che imposta la tensione di `channel` a `volts`
        ...

    def measure_voltage(self, channel):
        # chiede la tensione di `channel`; la restituisce come numero
        ...

    def measure_current(self, channel):
        # chiede la corrente di `channel`; la restituisce come numero
        ...
```

`measure_voltage` deve essere sincero: prima del primo `set_voltage` di una misura il tipo gli chiede a che
punto si trova il canale e parte da lì.

L'app connette uno strumento appena si apre il progetto, prima che qualcuno abbia scelto una tensione.
Perciò `connect` apre il collegamento e chiede chi c'è, nient'altro: mai accendere un'uscita, resettare lo
strumento o impostare un livello lì dentro. Quello spetta a `set_voltage`.

Una classe con `write` e `query` richiamabili fa `kinds.Raw` anche senza costruirsi su di esso:

```python
@driver(name="Acme T100", channels=("ctrl",))
class AcmeT100:
    def connect(self, address): ...
    def write(self, command): ...  # invia `command`
    def query(self, command): ...  # invia `command`, restituisce la risposta come testo
```

Un errore nella dichiarazione viene rifiutato quando il file si carica, con un messaggio che nomina file e
riga e dice che cosa scrivere. Per un driver completo su un collegamento finto si legge
`help(nanoapp_sdk.driver)`. Dopo ogni modifica a un driver si esegue `sync`, come per un esperimento
([Sincronizzare, eseguire, vederlo nell'app](first-experiment.md#sync-run)).

## Un tipo tutto proprio {#own-kind}

Un tipo è una piccola classe su `kinds.Kind`. Non esegue nulla: dice che cosa uno strumento sa fare, così
esperimenti, banco e moduli possono parlarne. Questa è la sorgente DC del lock-in simulato,
`plugins/sim-lock-in`:

```python
--8<-- "plugins/sim-lock-in/sim_lock_in.py:kind-dc"
```

Ogni attributo è facoltativo tranne `methods`:

- `label`: il nome che l'app mostra, come testo o un testo per lingua (`"en"` obbligatorio). Banco e moduli
  disegnano un tipo dalla sua etichetta; nessun tipo è scritto nell'app, nemmeno il source meter.
- `field_labels`: `{nome: testo}` per le letture, i limiti e le impostazioni del tipo, ciascuno un testo o un
  testo per lingua (`"en"` obbligatorio). Un nome senza etichetta compare con le parole dell'app o così
  com'è scritto.
- `methods`: le chiamate che un esperimento può fare, per nome. Il driver le scrive con `channel` per primo.
- `readings`: ciò che il banco può leggere, come `(nome, unità, metodo)`; compare accanto al canale.
- `limits` e `limit_units`: i limiti di sicurezza che il tipo conosce e l'unità di ciascuno, così il banco può
  disegnare il modulo dei limiti.
- `setting`: ciò che si può impostare a mano, come `(nome, unità, metodo)`; il banco mostra un campo.
- `at_end`: i finali che una misura può dare al canale, il primo è quello predefinito: `"zero"`, `"keep"` o
  entrambi. Predefinito `("zero",)`. Vedi [Ruoli e impostazioni](roles.md#endings).

Un tipo con un `setting` descrive anche il suo stato sicuro, come dati:

- `level`: il metodo che rilegge l'impostazione. L'SDK raggiunge un nuovo valore a passi, con forma data da
  `max_step` e `step_delay` se il tipo li elenca in `limits`.
- `bound`: il limite che un valore non può superare (`max_level`). Un valore maggiore viene rifiutato prima
  che raggiunga lo strumento; il ritorno a zero è sempre consentito.
- `zero`: il valore sicuro, 0.0 se non indicato.
- `safe`: se lo strumento lo richiede, un metodo che l'SDK chiama dopo il ritorno a `zero`, per esempio per
  spegnere l'uscita.

Lo stato sicuro è fatto di dati perché l'esperimento non possa indebolirlo: non può cambiare ciò che il tipo
dice.

Un tipo di sola lettura è molto più breve. Quello del lock-in elenca le letture e ammette solo il finale
`"keep"`:

```python
--8<-- "plugins/sim-lock-in/sim_lock_in.py:kind-lockin"
```

## Canali con tipi propri {#channel-kinds}

Uno strumento vero fa spesso più tipi. Un lock-in è un lettore, un oscillatore, quattro uscite DC e quattro
ingressi voltmetrici. A `channels` si dà una mappa dal nome di ogni canale ai tipi che fa, e la classe si
costruisce su tutti:

```python
--8<-- "plugins/sim-lock-in/sim_lock_in.py:driver"
```

- Il banco mostra lo strumento una volta, con ogni canale sotto di esso e i suoi tipi.
- Un canale si può scegliere solo per un ruolo di un tipo che fa: `aux1` per una sorgente DC, non per un
  voltmetro.
- `name` può essere un testo per lingua.

La forma semplice `channels=("a", "b")` resta valida e significa che ogni canale fa tutti i tipi della
classe; il source meter simulato qui sopra è scritto così.

## Usare il tipo di un altro plugin {#other-plugin}

Un esperimento può usare un tipo dichiarato in un altro plugin senza importarlo: ogni plugin ha il suo
ambiente. Dichiara una propria copia del tipo, con lo stesso nome, ed elenca i metodi che chiama. Il lock-in
sweep, un esperimento di prova in un altro plugin, lo fa per i tre tipi del lock-in simulato:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:kinds"
```

L'app confronta per nome e per i metodi che l'esperimento nomina:

- Un driver fa il ruolo se ha un tipo con quel nome sul canale e ogni metodo che la copia elenca.
- Se manca un metodo, il driver non fa quel tipo, e il modulo dice quale metodo manca.
- Limiti, finali e percorso a passi vengono dal tipo del driver, mai dalla copia; l'esperimento non può
  indebolirli.

In una copia bastano nome, etichetta e i metodi chiamati.

## Provare un driver {#fake}

I test non aprono mai uno strumento reale: una sessione vera può accendere un'uscita vera e fallisce su ogni
computer senza lo strumento. [Test](testing.md) tratta il source meter simulato e i finti costruiti su di
esso, e gli argomenti di `testing.run` (`roles`, `limits`).

Per eseguire un driver proprio si costruisce l'oggetto, si chiama `connect` direttamente e si dà a
`testing.run` una coppia oggetto e canale per ogni ruolo, per esempio `roles={"smu": (meter, "a")}`.
`testing.run` usa l'oggetto così com'è e non chiama né `connect` né `disconnect`. Il secondo elemento è uno
dei `channels` del driver. Alla classe si dà un piccolo finto del collegamento (una porta seriale, una
sessione VISA) che risponde come lo strumento; l'esempio in `help(nanoapp_sdk.driver)` fa proprio questo.

Avanti: [ruoli e impostazioni](roles.md).
