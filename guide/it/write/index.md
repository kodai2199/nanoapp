# Un plugin è una cartella

Tutto quello con cui l’app misura e tutto quello che esegue arriva dai plugin, e questa metà della guida spiega
come scriverne uno. Basta un po’ di Python (funzioni, argomenti, un ciclo `for`), perché di thread, protocolli e
comunicazione con l’app si occupa l’SDK, la piccola libreria che il plugin importa.

!!! abstract "In breve"
    - Un plugin è una cartella che contiene `pyproject.toml`, `uv.lock` e un ambiente Python dedicato.
    - Il plugin dichiara **esperimenti**, **driver** e **analisi**, e l’app ne ricava l’elenco da un manifest generato.
    - L’app non importa mai il codice del plugin: lo esegue in un processo separato, il worker.
    - L’app cerca i plugin nella cartella `plugins` dentro la cartella delle impostazioni; con **Aggiungi da una cartella…**{.ui} se ne aggiunge uno che si trova altrove.

## Come l’app esegue un plugin {#running}

Ogni plugin è un piccolo progetto Python a sé stante. A partire da `pyproject.toml` e `uv.lock` l’app gli costruisce
un ambiente, poi avvia un **worker**, cioè un processo Python che gira in quell’ambiente e carica il codice del
plugin. App e worker si scambiano brevi messaggi attraverso le pipe del worker, un oggetto JSON per riga; di questo
protocollo però si occupa l’SDK, e chi scrive il plugin non deve preoccuparsene.

```mermaid
flowchart LR
  F["Cartella del plugin"]:::plugin --> E["Ambiente (.venv)"]:::plugin --> W["Processo worker"]:::plugin
  W <--> A["App"]
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
```

Ne segue che un plugin non ha bisogno di nulla di quanto è installato nell’app, e quello che installa non arriva né
all’app né agli altri plugin. Anche un crash o una chiamata a uno strumento che non risponde più restano confinati
nel worker. L’unico pacchetto che il plugin deve portarsi dietro è l’SDK, che funziona con Python 3.11 e successivi.

## Che cosa offre un plugin {#offers}

Ciò che un plugin offre è elencato in `entries`, dentro `pyproject.toml`, e ogni voce è una di queste tre cose:

- Un **esperimento**, cioè una funzione che imposta, attende, legge ed emette punti
  ([il primo esperimento](first-experiment.md)).
- Un **driver**, una classe che insegna all’app a comunicare con un certo modello di strumento
  ([scrivere un driver](driver.md)).
- Un’**analisi**, una funzione che legge misure concluse e restituisce una figura o un fit ([analisi](analysis.md)).

Un esperimento non nomina mai uno strumento: dichiara invece dei **ruoli**, ognuno di un certo **tipo** (ad esempio
`SourceMeter`). Il driver, dal canto suo, indica di quali tipi è ciascun canale del suo strumento. Nella schermata
**Banco di misura**{.ui} l’utente assegna a ogni ruolo un canale del tipo giusto, e così lo stesso esperimento
funziona su qualunque strumento abbia i canali adatti (si veda [Ruoli](roles.md)).

```mermaid
flowchart LR
  EX["Esperimento"]:::plugin --> R["Ruolo · SourceMeter"]:::project
  DR["Driver"]:::plugin --> CH["Canale · di tipo SourceMeter"]:::hw
  CH -- "banco" --> R
  classDef hw fill:#12926a26,stroke:#12926a
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
  classDef project fill:#2563eb1f,stroke:#2563eb
```

## Che cosa c’è nella cartella {#folder}

La curva IV che fa da esempio in questa guida finisce per avere cinque file; il primo esperimento ne richiede due,
più `uv.lock`:

| File | Contenuto |
|---|---|
| `pyproject.toml` | Nome del plugin, versioni di Python e dell’SDK richieste, e che cosa offre. |
| `iv_curve.py` | L’esperimento. |
| `test_iv_curve.py` | I test, che non hanno bisogno né dell’app né di uno strumento ([test](testing.md)). |
| `strings.toml` | Le traduzioni, una tabella per lingua ([etichette in più lingue](languages.md#strings)). |
| `uv.lock` | Lo scrive `uv` e contiene la versione esatta di ogni pacchetto. |

In `pyproject.toml` ci sono due parti particolari.

- Nella tabella `[tool.nanoapp]` c’è la riga `entries`, che si scrive a mano. Ogni voce ha la forma
  `modulo:oggetto`, cioè il nome del file senza `.py`, i due punti e il nome della funzione o della classe.
- Più sotto, tra `# >>> nanoapp` e `# <<< nanoapp`, si trova il **manifest**, che elenca tutti i parametri, le
  colonne e i ruoli del plugin: grazie a questo l’app può mostrare il modulo senza eseguire il codice. Il manifest
  non si scrive a mano ma lo genera `python -m nanoapp_sdk sync`, da rilanciare ogni volta che si cambia un nome,
  un’unità, un limite o un’etichetta.

`[tool.nanoapp]` ammette anche due chiavi facoltative. `systems` dice su quali sistemi funziona il plugin,
scegliendo tra `"windows"`, `"linux"` e `"macos"`; se manca, valgono tutti e tre. `requires` elenca il software
esterno a Python di cui il plugin ha bisogno, come il driver fornito dal costruttore dello strumento: ogni voce ha un
`name` e, facoltativamente, un `why` e un `url`, che l’app mostra a chi prepara lo strumento. Una chiave scritta
male viene rifiutata.

La prima volta che usa un plugin, l’app costruisce `.venv` nella cartella del plugin a partire da `uv.lock` (lo fa
una volta sola) e intanto segnala che sta preparando il plugin. Se `uv.lock` manca, l’app avverte che il plugin non
può essere preparato; per crearlo basta `uv sync`.

Per condividere un plugin lo si tiene in un repository Git, con `pyproject.toml` e `uv.lock` nella cartella
principale, e si marca ogni versione con un tag (`v0.2.1`). Gli altri lo aggiungono con **Aggiungi da Git…**{.ui},
e **Aggiorna**{.ui} porta al tag più recente, come spiegato in [I plugin nelle Impostazioni](../use/plugins.md).

### Installare uv {#uv}

L’app ha bisogno di `uv`, perché è lui a costruire gli ambienti. Chi installa NanoApp con il comando di una riga lo
riceve già incluso ([Installare e aggiornare](../use/install.md)); sul computer su cui si scrivono i plugin, invece,
va installato una volta seguendo la [pagina di installazione di uv](https://docs.astral.sh/uv/getting-started/installation/).
Per controllare che ci sia, in un terminale nuovo:

```sh
uv --version
```

L’SDK si scarica dal suo repository su GitHub, come nel [primo esperimento](first-experiment.md), e per farlo `uv`
usa `git`: va installato dalla [pagina di download di git](https://git-scm.com/downloads) e si controlla con
`git --version`. Senza git si può prendere l’SDK da una copia del repository sul proprio disco
([L’SDK da una copia del repository](testing.md#sdk-checkout)).

### Le versioni di Python {#python}

Con `requires-python` in `pyproject.toml` si indica la versione di Python più vecchia che il plugin supporta, ad
esempio `">=3.11"`, e `uv` trova un Python compatibile oppure lo scarica. Conviene indicare la versione più bassa con
cui il plugin funziona: così lo si potrà usare anche sui computer di laboratorio più datati.

## Dove l’app cerca i plugin {#where}

L’app cerca i plugin nelle cartelle che si chiamano `plugins`. Ogni sottocartella che contiene un `pyproject.toml`
con una tabella `[tool.nanoapp]` è un plugin, tranne quelle il cui nome comincia con un punto, che vengono saltate.
Se due plugin hanno lo stesso nome di progetto, il secondo viene ignorato e l’app ne spiega il motivo.

- La cartella `plugins` dentro la cartella delle impostazioni, cioè `~/.config/nanoapp` su Linux (oppure `nanoapp`
  dentro `XDG_CONFIG_HOME`, se questo è un percorso assoluto), `~/Library/Application Support/NanoApp` su macOS e
  `%APPDATA%\NanoApp` su Windows. È qui che vanno i propri plugin; se la cartella non esiste viene saltata, quindi
  va creata.
- La cartella `plugins` accanto alla cartella `src` dell’app, quando l’app gira da una copia del suo repository.
  La usano solo i plugin ufficiali.

Un plugin può anche restare dove si trova: basta aggiungerlo da **Impostazioni**{.ui}, **Plugin**{.ui},
**Aggiungi da una cartella…**{.ui}. Se invece lo si vuole copiare nella cartella `plugins`, va copiato senza `.venv`
ma insieme a `uv.lock` (si veda [Manifest, esecuzione e app](first-experiment.md#sync-run)).

La schermata **Esperimenti**{.ui} elenca queste cartelle sotto **I plugin si cercano in**{.ui}, come collegamenti, e
**Apri la cartella**{.ui} ne apre una nel gestore di file. Dopo aver aggiunto o modificato un plugin si preme
**Aggiorna**{.ui}.

Si prosegue con [il primo esperimento](first-experiment.md).
