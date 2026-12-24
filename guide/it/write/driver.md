# Scrivere un driver

Un esperimento chiede un **tipo** di strumento, ad esempio un source meter, e il **driver** è ciò che collega quel
tipo a uno strumento reale. Un driver si scrive quando l’app non conosce ancora lo strumento: da quel momento gli
esperimenti scritti per quel tipo funzionano anche con il nuovo strumento, senza modificarli.

!!! abstract "In breve"
    - Un driver è una classe, contrassegnata con `@driver`, che deriva da uno o più tipi; la voce del plugin indica il nome della classe.
    - I metodi del driver ricevono `channel` come primo argomento, mentre l’esperimento li chiama senza.
    - `connect` apre il collegamento senza cambiare nulla sullo strumento.
    - Conviene tenere un driver in un plugin tutto suo: così un errore ferma solo quello strumento.

## Partire da uno che funziona {#start}

In **Impostazioni**{.ui}, **Plugin**{.ui}, si preme **Nuovo plugin…**{.ui}, si sceglie **Pretend meter**, si scrive
`My meter` e si preme **Crea**{.ui}. In un terminale lo stesso è:

```sh
nanoapp new pretend-meter "My meter"
```

È un source meter completo con un canale e senza cavo: la classe `Link` fa le veci del cavo e dello strumento, con
una resistenza da 10 MΩ sull’uscita. `pretend_meter.py`, per intero:

```python
--8<-- "packages/nanoapp-core/src/nanoapp_core/examples/pretend-meter/pretend_meter.py"
```

Lo si prova prima di modificarlo. Nell’app si attivano gli **Strumenti simulati**{.ui} (è dichiarato
`simulated=True`), in **Strumenti**{.ui} si preme **Aggiungi strumento**{.ui} e si sceglie **My meter**. Un’app già
aperta elenca un driver nuovo dopo **Aggiorna**{.ui} sulla riga del plugin in **Impostazioni**{.ui}. Dal terminale, si va nella cartella
stampata da `nanoapp new`, si salva questo come `meter.toml` e si esegue su di esso la curva IV del
[primo esperimento](first-experiment.md#sync-run):

```toml title="meter.toml"
[instruments.meter]
plugin = "my-meter"              # il nome della cartella, come lo elenca `nanoapp plugins`
address = "PRETEND::1"
limits = { max_voltage = 5, current_limit = 1e-6 }

[roles]
smu = "meter:main"               # "main" è il canale del driver
```

```sh
nanoapp instruments meter.toml
nanoapp run diode-test --instruments meter.toml --set points=5
```

Il primo comando si connette, stampa la risposta dello strumento a `identify` e si disconnette.

## Sostituire Link con il proprio strumento {#replace}

1. Si scrive la propria `Link` con `write(command)`, `query(command)` (la risposta, senza fine riga), `close()` e il
   suo `ADDRESS`, via VISA o porta seriale. `Link(address)` deve sollevare `ConnectionError` se all’indirizzo non
   risponde nessuno.
2. Si sostituiscono i comandi in `PretendMeter` con quelli dello strumento, e quello che elenca `discover`.
3. Si toglie `simulated=True`, così le sue misure contano come vere. Lo si lascia finché il collegamento è finto.
4. Volendo si rinominano la classe e il `name`. Un nome nuovo di classe o di file va scritto anche in `entries` in
   `pyproject.toml`.

Una libreria richiesta dal collegamento, come `pyvisa`, si aggiunge al plugin con `uv add pyvisa`, scritto nella
sua cartella; l’app la scarica alla prossima apertura.

Il `test_pretend_meter.py` del plugin pilota l’uscita del collegamento finto. I suoi test si saltano da sé quando
`Link.ADDRESS` non è più `PRETEND::1`: un driver vero si prova con un finto collegamento suo ([più sotto](#fake)).

Dopo una modifica alla dichiarazione (nome, canali, tipi), si riscrive la parte generata prima che la usino
`nanoapp` o i test, nella cartella del plugin:

```sh
uv run python -m nanoapp_sdk sync
uv run pytest
```

L’app legge un plugin una volta, quando si apre. Dopo aver modificato un driver **si chiude NanoApp e la si
riapre**: **Aggiorna**{.ui} riconnette gli strumenti ma non rilegge alcun file. Se NanoApp gira da una copia del suo
repository e si modifica un driver sotto la sua cartella `plugins` mentre lo strumento è connesso, si riapre l’app
anche in questo caso.

## Tipi e canali {#kind}

Un **tipo** elenca ciò che un esperimento può chiedere a uno strumento. L’SDK ne definisce tre:

- `kinds.SourceMeter`: un canale che imposta una tensione e legge tensione e corrente (`set_voltage`,
  `measure_voltage`, `measure_current`, `set_current_limit`). A questo tipo appartengono i limiti di sicurezza (tensione massima, salto
  massimo, attesa tra i passi), ed è lui a riportare il canale a 0 V alla fine della misura.
- `kinds.Raw`: uno strumento intero, a cui si parla direttamente con i suoi comandi tramite `write(command)` e
  `query(command)`. In questo caso non si controlla nulla, quindi i comandi grezzi scavalcano i limiti e non esiste
  uno stato sicuro. Ogni chiamata viene annotata nel registro della misura come `raw write: <comando>` o
  `raw query: <comando>`.
- `kinds.TemperatureController`: un canale che imposta una temperatura e la rilegge. Il driver scrive
  `set_temperature(channel, kelvin)`, `read_temperature(channel)` e `read_setpoint(channel)`, e servono tutti e tre.
  I suoi limiti sono la temperatura massima (`max_temperature`, in K) e la velocità massima (`max_rate`, in K/min):
  un valore impostato oltre il primo viene rifiutato, il secondo lo fa percorrere a passi. Nel driver, `read_setpoint` chiede al controllore il valore impostato in vigore, perché ogni
  cammino parte da quel valore. Finché la regolazione è attiva non deve rispondere la temperatura del campione, che può essere
  lontana; a regolazione spenta risponde la temperatura misurata. Il tipo non ha uno stato sicuro: a fine misura il
  controllore resta dov’è. Il suo driver simulato è `testing.SimCryostat`.

Un plugin può dichiarare altri tipi (un lock-in, un voltmetro), come spiegato in
[Dichiarare un tipo nuovo](#own-kind).

Poiché uno strumento ha spesso più canali, la classe del driver deriva da un tipo e scrive i propri metodi con
`channel` come primo argomento: `set_voltage(self, channel, volts)`. Nell’esperimento, invece, la chiamata si scrive
senza canale, perché lo ha già scelto il modulo. `@driver` accetta questi argomenti:

- `name`: il nome che l’app mostra, come testo unico o come un testo per lingua
  ([Etichette in più lingue](languages.md)).
- `channels`: i nomi dei canali dello strumento, tutti diversi tra loro, ad esempio `("a", "b")`. È con uno di
  questi nomi che l’utente assegna un canale a un ruolo.
- `simulated=True`: il driver simula soltanto lo strumento, e l’app lo contrassegna come **Simulato**{.ui}.

## Due canali {#two-channels}

Con più canali, ogni metodo usa `channel` per dire di quale si tratta, e tutto ciò che il driver ricorda si tiene
canale per canale. Un frammento per uno strumento i cui comandi contano i canali come 1 e 2:

```python
NUMBER = {"a": 1, "b": 2}


@driver(name="Acme P200", channels=("a", "b"))
class AcmeP200(kinds.SourceMeter):
    def connect(self, address):
        self.link = Link(address)
        self.on = {"a": False, "b": False}

    def set_voltage(self, channel, volts):
        self.link.write(f":SOUR{NUMBER[channel]}:VOLT {volts}")
        if volts != 0.0 and not self.on[channel]:
            self.link.write(f":OUTP{NUMBER[channel]} ON")
            self.on[channel] = True
```

Anche il limite di corrente, le letture e la domanda se l’uscita è accesa vanno rivolti a quel canale.

## I metodi {#methods}

L’app crea la classe senza passarle argomenti, quindi `__init__` non può contare su nessuno. Tutta la preparazione
va nei metodi che l’app chiama:

- `connect(self, address)`, obbligatorio. Apre il collegamento all’indirizzo `address`, digitato dall’utente o
  scelto tra quelli trovati da `discover`. Se all’indirizzo non risponde nessuno, solleva
  `ConnectionError(f"nothing answers at {address}")`, e l’app mostra il messaggio accanto allo strumento.
- `identify(self)`, facoltativo. Restituisce una riga di testo, di solito la risposta a `*IDN?`, che l’app mostra
  come nome dello strumento. Nei momenti di inattività l’app la richiede di tanto in tanto per controllare che lo
  strumento sia ancora lì, quindi il metodo deve essere rapido e non cambiare nulla.
- `disconnect(self)`, facoltativo. Rilascia il collegamento. Non deve occuparsi della tensione, perché a fine misura
  ci pensa il tipo.
- `discover(self)`, facoltativo. Restituisce gli strumenti trovati, ciascuno come indirizzo o come coppia di
  indirizzo e descrizione, così che l’app possa proporre un elenco quando l’utente aggiunge uno strumento. Non ha
  bisogno di una connessione e deve rispondere entro pochi secondi: dopo 15 s l’app rinuncia al driver.

Un metodo che imposta un valore ne invia uno solo e ritorna: i passi li fa l’SDK, quindi niente rampe al suo interno.

Alla fine di una misura una sorgente viene riportata a 0 V e la sua uscita resta accesa, ferma a 0 V. È il suo stato
sicuro: il driver non ha bisogno di spegnere l’uscita.

Per scrivere un messaggio si usa `print`: non può fallire, neppure quando l’app non c’è più. Non si scrive mai
direttamente sui descrittori di file (`os.write(1, ...)`, l’output proprio di una libreria C): quella scrittura può
fallire e fermare la discesa a zero.

Anche chiudere gli strumenti è un azzeramento. Con il driver Keithley spegne inoltre una sorgente che qualcuno ha
impostato a mano a 0 A su un canale usato da un ruolo.

`set_current_limit` è la prima chiamata di una misura, prima della prima tensione. `measure_voltage` deve restituire il valore vero: prima del primo `set_voltage` di una misura il tipo lo chiama per
sapere dove si trova il canale, e da lì procede a passi.

L’app connette gli strumenti appena si apre il progetto, quando ancora nessuno ha scelto una tensione. Per questo
`connect` deve limitarsi ad aprire il collegamento e a chiedere chi c’è: non deve mai accendere un’uscita, resettare
lo strumento o impostare un livello, operazioni che spettano a `set_voltage`. Lì `kinds.LimitError` va sollevato solo prima di inviare qualcosa; ogni altro errore va lasciato passare.

Una classe con metodi `write` e `query` richiamabili è di tipo `kinds.Raw` anche senza derivare da esso:

```python
@driver(name="Acme T100", channels=("ctrl",))
class AcmeT100:
    def connect(self, address): ...
    def write(self, command): ...  # invia `command`
    def query(self, command): ...  # invia `command`, restituisce la risposta come testo
```

Una dichiarazione sbagliata viene rifiutata quando il file si carica, con un messaggio che indica file e riga e
spiega che cosa scrivere. Il source meter simulato distribuito con NanoApp si appoggia al simulatore dell’SDK, che
fornisce i metodi, e aggiunge un indirizzo, un seme e `discover`:

```python
--8<-- "plugins/sim-source-meter/sim_source_meter.py"
```

## Dichiarare un tipo nuovo {#own-kind}

Un tipo è una piccola classe che deriva da `kinds.Kind`. Non esegue nulla: descrive che cosa sa fare uno strumento,
in modo che esperimenti, strumenti e moduli possano farvi riferimento. Ecco ad esempio la sorgente DC del lock-in
simulato, `plugins/sim-lock-in`:

```python
--8<-- "plugins/sim-lock-in/sim_lock_in.py:kind-dc"
```

Tutti gli attributi sono facoltativi, tranne `methods`:

- `label`: il nome che l’app mostra, come testo unico o come un testo per lingua (con `"en"` obbligatorio). Gli strumenti
  e i moduli rappresentano un tipo a partire dalla sua etichetta: nell’app non c’è nessun tipo scritto nel codice,
  nemmeno il source meter.
- `field_labels`: `{nome: testo}` per le letture, i limiti e le impostazioni del tipo, ciascuna come testo unico o
  come un testo per lingua (con `"en"` obbligatorio). Un nome senza etichetta viene mostrato con le parole dell’app
  oppure così com’è scritto.
- `methods`: i nomi delle chiamate che un esperimento può fare. Il driver le scrive con `channel` come primo
  argomento.
- `readings`: le grandezze che gli strumenti può leggere, come `(nome, unità, metodo)`; compaiono accanto al canale.
- `limits` e `limit_units`: i limiti di sicurezza che il tipo prevede e l’unità di ciascuno, che servono agli strumenti
  per costruire il modulo dei limiti.
- `setting`: la grandezza che si può impostare a mano, come `(nome, unità, metodo)`; gli strumenti mostrano un campo per
  impostarla.
- `at_end`: come una misura può lasciare il canale alla fine, cioè `"zero"`, `"keep"` o entrambi; la prima voce è
  quella predefinita. Se manca vale `("zero",)`. Maggiori dettagli in [Ruoli e impostazioni](roles.md#at-end).

Un tipo con un `setting` descrive anche il proprio stato sicuro, sotto forma di dati:

- `level`: il metodo che rilegge il valore impostato. L’SDK raggiunge un nuovo valore a passi, regolati da
  `max_step` e `step_delay` se il tipo li elenca in `limits`.
- `bound`: il limite che un valore non può superare (`max_level`). Un valore più grande viene rifiutato prima che
  qualsiasi cosa arrivi allo strumento, mentre il ritorno a zero è sempre permesso.
- `zero`: il valore sicuro, 0.0 se non specificato.
- `safe`: se lo strumento ne ha bisogno, un metodo che l’SDK chiama dopo aver raggiunto `zero`, ad esempio per
  spegnere l’uscita.

Lo stato sicuro è descritto come dati proprio perché l’esperimento non possa indebolirlo: non ha modo di cambiare
quello che il tipo dichiara.

Un tipo che si limita a leggere è molto più breve. Quello del lock-in elenca le sue letture e a fine misura ammette
soltanto `"keep"`:

```python
--8<-- "plugins/sim-lock-in/sim_lock_in.py:kind-lockin"
```

## Canali di tipo diverso {#channel-kinds}

Uno strumento reale spesso riunisce più tipi: un lock-in, ad esempio, è insieme un lettore, un oscillatore, quattro
uscite DC e quattro ingressi da voltmetro. In questo caso a `channels` si passa un dizionario che associa al nome di
ogni canale i suoi tipi, e la classe deriva da tutti questi tipi:

```python
--8<-- "plugins/sim-lock-in/sim_lock_in.py:driver"
```

- Gli strumenti mostrano lo strumento una sola volta, con sotto ciascun canale e i suoi tipi.
- Un canale si può scegliere solo per un ruolo il cui tipo è tra quelli del canale: `aux1` va bene per una sorgente
  DC, non per un voltmetro.
- `name` può essere un testo per lingua.

La forma semplice `channels=("a", "b")` resta valida e significa che ogni canale è di tutti i tipi della classe:
il source meter simulato visto sopra è scritto così.

## Usare il tipo di un altro plugin {#other-plugin}

Un esperimento può usare un tipo dichiarato in un altro plugin senza importarlo, dato che ogni plugin ha il proprio
ambiente: ne dichiara una sua copia, con lo stesso nome, ed elenca i metodi che chiama. È quello che fa il lock-in
sweep, un esperimento di prova contenuto in un altro plugin, per i tre tipi del lock-in simulato:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:kinds"
```

L’app cerca la corrispondenza in base al nome e ai metodi indicati dall’esperimento:

- Un driver può coprire il ruolo se sul canale ha un tipo con quel nome e tutti i metodi elencati nella copia.
- Se manca un metodo, il driver non è considerato di quel tipo, e il modulo indica quale metodo manca.
- I limiti, il comportamento a fine misura e la salita a passi vengono dal tipo del driver, mai dalla copia, quindi
  l’esperimento non può indebolirli.

In una copia bastano il nome, l’etichetta e i metodi chiamati.

## Interruttori sulla scheda del canale {#switches}

Un driver può aggiungere opzioni sì/no alla scheda di ogni canale in **Strumenti**. `switches` nel decoratore associa un
nome a `Switch(label, help=None, default=False)`; etichetta e aiuto sono un testo oppure un testo per lingua. Al massimo
4, e il nome è un nome Python. I driver Keithley ne hanno uno, un controllo che l’uscita sia ancora accesa:

```python
--8<-- "plugins/keithley/keithley/base.py:switch"
```

```python
@driver(name="Keithley 2612", channels=("a", "b"), switches=OUTPUT_CHECK)
```

Il driver legge la scelta dell’utente come `self.switches[canale][nome]`, un `bool`, e non prima che `connect` sia stato
eseguito. Quando un’uscita si è spenta, `raise OutputOff(canale)` fa fallire la misura con «L’uscita di <ruolo> è stata spenta durante la misura», che nomina il ruolo a cui il canale era assegnato, e porta tutti i canali a zero:

```python
--8<-- "plugins/keithley/keithley/base.py:checked"
```

Un interruttore cambia il comportamento del driver; non arriva al modulo dell’esperimento. Una dichiarazione sbagliata
(non è un dizionario, più di 4, un nome non valido, un `default` che non è un `bool`) è un `DeclarationError` al
caricamento del file.

## Provare un driver nei test {#fake}

I test non aprono mai uno strumento reale: una sessione vera può accendere un’uscita vera, e fallisce su qualunque
computer a cui lo strumento non è collegato. La pagina [Test](testing.md) descrive il source meter simulato, gli
strumenti finti costruiti a partire da esso e gli argomenti di `testing.start` (`roles`, `limits`).

Per eseguire un proprio driver si crea l’oggetto, si chiama `connect` direttamente e si passa a `testing.start` una
coppia di oggetto e canale per ciascun ruolo, ad esempio `roles={"smu": (meter, "a")}`, dove il secondo elemento è
uno dei `channels` del driver. `testing.start` usa l’oggetto così com’è e non chiama né `connect` né `disconnect`.
Alla classe si fornisce un piccolo collegamento finto (una porta seriale, una sessione VISA) che risponde come lo
strumento: l’esempio in `help(nanoapp_sdk.driver)` fa esattamente questo.

Si prosegue con [i ruoli e le loro impostazioni](roles.md).
