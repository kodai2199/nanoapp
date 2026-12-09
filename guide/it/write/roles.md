# Ruoli e relative impostazioni

Finora ogni ruolo era un canale, sempre obbligatorio. Un ruolo può anche essere facoltativo o prendere un
elenco di canali, portare impostazioni per ogni canale scelto, e dire che cosa succede al canale quando la
misura finisce.

!!! abstract "In breve"
    - `X | None = None`: ruolo facoltativo. `list[X] = Roles(...)`: un numero qualsiasi di canali.
    - `each=` con una classe `Settings` dà a ogni canale scelto parametri propri.
    - `at_end` dice se un canale torna a zero o può restare dov'è.

Gli esempi vengono dal lock-in sweep, un esperimento di prova che scorre fino a sei sorgenti DC e legge un
lock-in e, volendo, un voltmetro.

## La dichiarazione {#declaration}

Gli argomenti dopo `run`; ognuno è un'annotazione che è un tipo.

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:declaration"
```

- `lockin: LockIn`: la forma già vista, un canale, obbligatorio.
- `sources: list[DCSource] = Roles(...)`: un elenco; l'utente sceglie da zero a sei sorgenti DC.
- `meter: Voltmeter | None = None`: facoltativo; l'utente può lasciarlo vuoto.

`LockIn`, `DCSource` e `Voltmeter` sono tipi, dichiarati come in [Un tipo tutto proprio](driver.md#own-kind)
e [Usare il tipo di un altro plugin](driver.md#other-plugin).

## Un canale, o nessuno {#optional}

`X | None = None` rende il ruolo facoltativo. Il modulo mostra **Nessuno**{.ui} finché l'utente non sceglie
un canale. L'argomento è il canale, oppure `None` se non è stato scelto nulla:

- Si controlla `if meter is not None:` prima di chiamarlo, e si aggiunge la sua colonna solo allora (vedi
  [Colonne e grafici dai parametri](layout.md)).
- Il valore predefinito è sempre `None`; nessun altro è ammesso.

La misura può così fare a meno dello strumento, e il modulo lo dice invece di chiedere un canale che non
serve.

## Un elenco di canali {#lists}

Un ruolo a elenco si scrive `list[X] = Roles(min=0, max=None, each=..., at_end=...)`, tutti argomenti con
nome.

- `min` e `max` limitano quanti canali prende la misura; `max=None` significa nessun massimo.
- `each`: una classe `Settings`, le impostazioni che ogni canale scelto porta con sé ([sotto](#settings)).
- `at_end`: i finali che il ruolo ammette ([Alla fine](#endings)).
- `label` e `help`: testi del modulo, come per `Param`.

La funzione riceve un elenco nell'ordine di scelta dell'utente, vuoto se non è stato scelto nulla e `min` è 0.
Il modulo mostra una riga per canale, un pulsante **Aggiungi: Sorgente DC**, col nome del tipo, e un
pulsante per togliere una riga. Un canale non riempie mai due ruoli: il modulo offre solo i canali liberi. Il
conteggio è verificato prima che la misura parta, quindi il codice non vede mai meno di `min` né più di
`max`.

### Eseguire senza l'app {#try}

`python -m nanoapp_sdk run` assegna i ruoli al source meter simulato dell'SDK, con `--role sources=a,b`
oppure un `--role` per canale in un ruolo a elenco. Così si raggiungono solo i ruoli source meter (e
`kinds.Raw`). Un lock-in o qualsiasi altro tipo passa da `testing.run(experiment, roles={...})` con un
oggetto driver, come il lock-in simulato di `plugins/sim-lock-in`; un ruolo a elenco prende un elenco di
coppie `(driver, canale)`, con un terzo elemento per le impostazioni ([Test](testing.md)). Senza `roles`,
`testing.run` assegna solo i ruoli source meter e `Raw`, e rifiuta ogni altro tipo.

## Impostazioni per ogni canale {#settings}

Alcuni dati appartengono al canale, non all'esperimento: se una sorgente è fissa o scorre, da dove a dove, in
quanti punti. Li contiene una classe `Settings`, che somiglia agli argomenti di un esperimento: ogni
attributo è un `Param` del suo tipo.

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:settings"
```

Passata come `each=Source`, dà a ogni riga dell'elenco i campi, con tipi, limiti ed etichette nelle due
lingue. Con `when` ([Il modulo](form.md#when)) il modulo mostra "Valore" solo per una sorgente fissa e i campi
di scansione solo per una che scorre.

L'esperimento le legge dal canale:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:settings-read"
```

`source.settings.use` e `source.settings.value` sono ciò che l'utente ha scritto nella riga di quella
sorgente. Un campo nascosto dal suo `when` non c'è: va letto solo nella stessa condizione. Un parametro
`File` non può essere un'impostazione. Coda, serie e registro della misura conservano le impostazioni come
ogni parametro, e una serie può eseguire una voce per ogni valore dell'impostazione di una sorgente.

Le impostazioni stanno sul ruolo, non in un lungo elenco di parametri, perché aggiungendo una sorgente
arrivano le sue impostazioni e togliendola se ne vanno. Il `check` dell'esperimento legge
`source.settings.use` senza dover associare "sorgente 3" a "start sorgente 3".

## Alla fine: azzerare o lasciare acceso {#endings}

Quando una misura finisce, ogni canale usato va nel suo stato sicuro: una sorgente DC torna a 0 V. Un tipo
può ammettere un altro finale, **keep**, che lascia il canale al suo valore con l'uscita accesa. Il
riferimento di un lock-in, per esempio, non viene mai spento: può solo restare acceso.

Il tipo del driver elenca i finali che ammette, il primo è quello predefinito. Un ruolo può restringerli, e
il modulo offre i finali ammessi da entrambi:

```python
--8<-- "packages/nanoapp-core/tests/plugins/keeps/keeps.py:ending"
```

- `at_end=("keep", "zero")` su un ruolo dice che la misura può fare l'uno o l'altro, e di default lascia acceso.
- Quando un ruolo ammette entrambi, il modulo mostra **Alla fine**{.ui} con **Azzera**{.ui} e
  **Lascia acceso**{.ui} per ogni canale; quando ne ammette uno, nessuna scelta compare.
- `Role(...)` contiene le opzioni di un singolo ruolo e `Roles(...)` di un elenco; entrambi prendono `each`,
  `at_end`, `label` e `help`.

Che cosa vede l'utente:

- **Azzera** porta il canale al suo valore sicuro, come sempre.
- **Lascia acceso** lascia il canale dov'è. L'esito della misura lo dice (per esempio "gate lasciato acceso a 1.20 V"),
  il registro della misura lo conserva, e il banco mostra il canale come lasciato acceso, con un pulsante
  **Azzera**{.ui}.
- Un canale lasciato acceso appartiene alla misura successiva che lo sceglie: parte dal valore a cui era rimasto e il
  registro lo riporta. Ogni altra misura che voglia quel canale viene rifiutata ("aux1 lasciato acceso a 0.50 V:
  azzerarlo dal banco"), e la coda si ferma, con il motivo.

Una misura con lock-in richiede spesso che il gate resti acceso tra due misure, e un rifiuto è più sicuro di
una tensione a sorpresa. Nell'esperimento non si scrive nulla di tutto ciò: l'SDK applica il finale quando
la funzione ritorna, fallisce o viene fermata, e un canale resta acceso solo se lo decide chi avvia la misura, mai il codice.

`testing.run(..., at_end={...})` sceglie il finale in un test e `result.kept` elenca i canali lasciati
ccesi ([Test](testing.md)).

Avanti: [il modulo](form.md).
