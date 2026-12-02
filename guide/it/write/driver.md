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
