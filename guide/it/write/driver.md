# Un driver

Un esperimento non parla con uno strumento. Parla con un **tipo**, per esempio un source meter, e
un **driver** collega quel tipo a uno strumento vero. Scrivi un driver quando hai uno strumento che
l'app non conosce. L'esperimento che hai scritto per un source meter funziona allora con quello
strumento senza cambiare nulla.

Un driver è un plugin come un esperimento: una cartella con un `pyproject.toml`, un file Python e i
test. La sua voce nomina una classe invece di una funzione, per esempio
`entries = ["sim_source_meter:SimSourceMeter"]`. Un plugin può offrire sia esperimenti sia driver.

## Tipo e canali {#kind}

Un **tipo** è un elenco di cose che un esperimento può chiedere a uno strumento. L'SDK ne ha due:

- `kinds.SourceMeter`: un canale che imposta una tensione e legge tensione e corrente. I suoi
  metodi sono `set_voltage`, `measure_voltage` e `measure_current`. I limiti di sicurezza
  (tensione massima, salto massimo, attesa tra un passo e l'altro) sono suoi, e riporta il canale a
  0 V alla fine di una misura.
- `kinds.Raw`: uno strumento intero, a cui si parla con i suoi comandi: `write(command)` e
  `query(command)`. Non viene controllato nulla, quindi i comandi grezzi aggirano i limiti. Non
  esiste uno stato sicuro.

Un plugin può anche dichiarare tipi suoi, per un lock-in, un voltmetro o qualsiasi cosa l'SDK non
conosca: vedi [Un tipo tutto tuo](#own-kind).

Il tuo driver è una classe costruita su un tipo. Scrivi i metodi del tipo, con `channel` per primo,
perché uno strumento ha spesso più canali: `set_voltage(self, channel, volts)`. L'esperimento lo
scrive senza il canale: l'ha già scelto il banco.

Metti `@driver` sulla classe e dici cos'è:

- `name` è ciò che l'app mostra. Un testo, o un testo per lingua: vedi
  [Etichette in più lingue](languages.md).
- `channels` è l'elenco dei nomi che hanno i canali dello strumento, per esempio `("a", "b")`.
  L'utente dà un canale a un ruolo con uno di questi nomi. Devono essere diversi tra loro.
- `simulated=True` dice che il driver fa solo finta. L'app lo etichetta **Simulato**{.ui}, così
  nessuno lo scambia per uno strumento vero.

Ecco il source meter simulato che viene con l'app. Si basa sul simulatore dell'SDK, che fornisce i
tre metodi, e aggiunge un indirizzo, un seme e `discover`.

```python
--8<-- "plugins/sim-source-meter/sim_source_meter.py"
```

L'app costruisce la tua classe senza argomenti, quindi non contare su `__init__`. Metti la
preparazione in questi metodi, che l'app chiama:

- `connect(self, address)` è obbligatorio. Apre il collegamento allo strumento all'indirizzo
  `address`, un testo che l'utente ha scritto o scelto tra quelli del tuo `discover`. Se lì non
  risponde nessuno, solleva `ConnectionError(f"nothing answers at {address}")`: l'app mostra il
  messaggio accanto allo strumento.
- `identify(self)` è facoltativo. Restituisce una riga, di solito la risposta a `*IDN?`. L'app la
  mostra come nome dello strumento, e la richiede ogni tanto mentre non gira nulla, per vedere se
  lo strumento c'è ancora. Perciò deve essere veloce e non deve cambiare nulla sullo strumento.
- `disconnect(self)` è facoltativo. Lascia andare il collegamento. Non serve che cambi la
  tensione: lo fa il tipo quando una misura finisce.
- `discover(self)` è facoltativo. Restituisce gli strumenti che riesci a trovare, ognuno un
  indirizzo, o una coppia di un indirizzo e una descrizione. L'app lo usa per offrire un elenco
  quando l'utente aggiunge uno strumento. Senza, l'utente scrive l'indirizzo. Non deve richiedere
  una connessione e deve rispondere entro pochi secondi: l'app rinuncia a un driver dopo 15
  secondi.

Quando cominci un driver tuo, parti da questo schema. È uno scheletro, non si può eseguire: ogni
`...` sta per il codice che parla con il tuo strumento, e il commento dice cosa manderebbe il codice
vero. I comandi sono solo esempi; il manuale del tuo strumento ha quelli veri.

```python
from nanoapp_sdk import driver, kinds


@driver(name="Acme P100", channels=("a",))
class AcmeP100(kinds.SourceMeter):
    def connect(self, address):
        # open the link at `address` and ask who is there; do not switch anything on
        ...

    def identify(self):
        # return the instrument's answer to "*IDN?", as one line of text
        ...

    def disconnect(self):
        # let go of the link
        ...

    def set_voltage(self, channel, volts):
        # send the command that sets the voltage of `channel` to `volts`
        ...

    def measure_voltage(self, channel):
        # ask for the voltage of `channel`; return it as a number
        ...

    def measure_current(self, channel):
        # ask for the current of `channel`; return it as a number
        ...
```

Tieni onesto `measure_voltage`: prima del primo `set_voltage` di una misura, il tipo gli chiede
dov'è ora il canale, e parte da lì.

L'app collega uno strumento appena il progetto si apre, prima che qualcuno abbia scelto una
tensione. Quindi `connect` deve aprire il collegamento e chiedere chi c'è, e nient'altro. Non
accendere mai un'uscita, non resettare lo strumento e non impostare un livello in `connect`: spetta
a `set_voltage`.

Ogni errore nella dichiarazione viene rifiutato quando il file è caricato, con un messaggio che
nomina il file e la riga e dice cosa scrivere. Per un driver completo con un collegamento finto,
leggi `help(nanoapp_sdk.driver)`. Dopo aver scritto o cambiato un driver, esegui `sync` come per un
esperimento.

## Un tipo tutto tuo {#own-kind}

Un tipo è una piccola classe su `kinds.Kind`. Non esegue nulla: dice soltanto che cosa sa fare lo
strumento, così l'esperimento, il banco e il modulo ne possono parlare. Questa è la sorgente DC del
lock-in simulato, `plugins/sim-lock-in`:

```python
--8<-- "plugins/sim-lock-in/sim_lock_in.py:kind-dc"
```

Ogni attributo è facoltativo tranne `methods`:

- `label` è il nome che l'app mostra, un testo o un testo per lingua ("en" è obbligatorio). Il banco
  e il modulo disegnano il tipo a partire dalla sua etichetta: nell'app non è scritto nessun tipo,
  nemmeno il source meter.
- `field_labels` dà a una lettura, a un limite o all'impostazione un nome leggibile,
  `{nome: testo}`, ciascuno un testo o un testo per lingua ("en" è obbligatorio). I nomi devono
  essere quelli del tipo: una lettura, un limite o l'impostazione. Il banco e i moduli mostrano
  l'etichetta; un nome che non ne ha viene mostrato con le parole dell'app, o come è scritto.
- `methods` sono le chiamate che un esperimento può fare, per nome. Il driver le scrive con
  `channel` per primo.
- `readings` sono ciò che il banco può leggere: `(nome, unità, metodo)`. Il banco le mostra accanto
  al canale.
- `limits` sono i nomi dei limiti di sicurezza che il tipo conosce, e `limit_units` dà a ciascuno la
  sua unità, così il banco può disegnare il modulo dei limiti.
- `setting` è ciò che si può impostare a mano: `(nome, unità, metodo)`. Il banco mostra un campo
  per impostarlo.
- `at_end` elenca i finali che una misura può dare al canale, il primo è quello predefinito:
  `"zero"`, `"keep"`, o tutti e due. Il valore predefinito è `("zero",)`. Vedi
  [Ruoli e relative impostazioni](roles.md#endings).

Un tipo con un `setting` dice anche, come dati, come funziona il suo stato sicuro:

- `level` è il metodo che rilegge il valore impostato. L'SDK lo usa per arrivare a un nuovo valore a
  passi: `max_step` e `step_delay`, se il tipo li elenca in `limits`, ne danno la forma.
- `bound` nomina il limite che la dimensione di un valore non può superare (`max_level`). Un valore
  oltre il limite viene rifiutato prima che arrivi qualcosa allo strumento. Una discesa a zero è
  sempre permessa.
- `zero` è il valore sicuro, 0.0 se non dici altro.
- `safe` è, se lo strumento ne ha bisogno, un metodo del driver che l'SDK chiama dopo la discesa a
  `zero`, per esempio per spegnere l'uscita.

Perché dati e non codice: la sicurezza sta con il driver e con il suo tipo. Un esperimento non può
indebolirla, perché non può cambiare quello che il tipo dice.

Un tipo che si limita a leggere può essere molto più corto. Quello del lock-in elenca le sue
letture e dice che può solo restare acceso:

```python
--8<-- "plugins/sim-lock-in/sim_lock_in.py:kind-lockin"
```

## Canali con tipi propri {#channel-kinds}

Uno strumento vero fa spesso più tipi. Un lock-in è un lettore, un oscillatore, quattro uscite DC
e quattro ingressi voltmetro. Dai a `channels` una mappa dal nome di ogni canale ai tipi che fa, e
costruisci la classe su tutti:

```python
--8<-- "plugins/sim-lock-in/sim_lock_in.py:driver"
```

- Il banco mostra lo strumento una volta, con ogni canale sotto e i suoi tipi.
- Un canale si può scegliere solo per un ruolo di un tipo che fa: `aux1` per una sorgente DC, non
  per un voltmetro.
- `name` può essere un testo per lingua, come per un esperimento.

La forma vecchia funziona ancora, senza cambiare nulla: `channels=("a", "b")`, un semplice elenco
di nomi, dice che ogni canale fa tutti i tipi della classe. Il source meter simulato qui sopra è
scritto così.

## Usare il tipo di un altro plugin {#other-plugin}

Un esperimento può usare un tipo dichiarato da un altro plugin, anche se non lo può importare: ogni
plugin ha il suo ambiente. Dichiara una copia sua del tipo, con lo stesso nome, ed elenca i metodi
che chiama. Lo sweep lock-in, un esperimento di prova in un altro plugin, lo fa per i tre tipi del
lock-in simulato:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:kinds"
```

L'app abbina per nome e per i metodi che l'esperimento nomina:

- Un driver fa un ruolo quando ha sul canale un tipo con quel nome e tutti i metodi che la copia
  dell'esperimento elenca.
- Se manca un metodo, il driver non fa quel tipo e il modulo dice quale metodo manca.
- I limiti, i finali e la discesa vengono dal tipo del driver, non dalla copia. L'esperimento non
  può indebolirli.

Tieni la copia corta: il nome, un'etichetta e i metodi che chiami bastano.

## Un finto per i test {#fake}

Non aprire mai uno strumento vero da un test. Un test che apre una sessione vera può accendere
un'uscita vera, e fallisce su ogni computer che non ha lo strumento. Prova il tuo driver, e gli
esperimenti che lo usano, contro un finto.

Ci sono tre modi, dal più semplice.

- Usa il `testing.SimSourceMeter()` dell'SDK. È un source meter a tre canali con un transistor e
  un diodo inventati: il gate sul canale `a`, il drain sul canale `b`, il diodo sul canale `c`. Ricorda `voltages`, la tensione
  attuale di ogni canale, e `history`, ogni tensione che gli è stata chiesta, in ordine.
- Fanne uno finto costruendoci sopra e cambiando ciò che ti serve. Il test della curva IV fa così
  per portare la corrente oltre il limite: vedi la fine di [Collaudo](testing.md#pytest).
- Scrivi un driver tuo contro un collegamento finto. La classe del tuo driver parla con un oggetto
  di collegamento, una porta seriale o una sessione VISA. In un test gli dai una piccola classe che
  risponde come lo strumento. L'esempio completo in `help(nanoapp_sdk.driver)` fa proprio questo.

Per usare un driver tuo in un test, costruisci l'oggetto, chiama tu stesso il suo `connect`, e dai a
`testing.run` la coppia dell'oggetto e di un nome di canale per ogni ruolo, per esempio
`roles={"smu": (meter, "a")}`. `testing.run` usa l'oggetto così com'è. Non chiama `connect` né
`disconnect` al posto tuo. Il secondo elemento della coppia è uno dei nomi in `channels`.

Controlla anche i tuoi limiti. L'argomento `limits` di `testing.run` ha le stesse chiavi del banco:
`max_voltage`, `max_step` e `step_delay`. Con loro puoi provare che una tensione troppo alta viene
rifiutata, che un salto grande viene percorso in passi più piccoli e che il canale finisce a 0 V.
Vedi [il riferimento](reference.md#testing-module).

Avanti: [ruoli e relative impostazioni](roles.md).
