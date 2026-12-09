# Un plugin è una cartella

Tutto ciò con cui l'app misura, e tutto ciò che esegue, viene da plugin. Questa metà della guida
spiega come scriverne uno. Basta un po' di Python: funzioni, argomenti, un ciclo `for`. Thread,
protocolli e dialogo con l'app sono compito dell'SDK, la piccola libreria che il plugin importa.

!!! abstract "In breve"
    - Un plugin è una cartella con un `pyproject.toml`, un `uv.lock` e un ambiente proprio.
    - Dichiara **esperimenti**, **driver** e **analisi**; l'app legge l'elenco da un manifest generato.
    - L'app esegue il codice del plugin in un processo worker separato e non lo importa mai.
    - L'app cerca i plugin nella cartella `plugins` delle impostazioni; **Aggiungi da una cartella…**{.ui} ne aggiunge uno da qualsiasi posizione.

## Come l'app esegue un plugin {#running}

Un plugin è un piccolo progetto Python a sé. L'app ne costruisce l'ambiente da `pyproject.toml` e
`uv.lock`, poi avvia un **worker**: un processo Python, dentro quell'ambiente, che carica il codice
del plugin. App e worker si scambiano brevi messaggi sulle pipe del worker (un oggetto JSON per riga);
il protocollo riguarda l'SDK, non chi scrive il plugin.

```mermaid
flowchart LR
  F["Cartella del plugin"]:::plugin --> E["Ambiente (.venv)"]:::plugin --> W["Processo worker"]:::plugin
  W <--> A["App"]
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
```

Ne segue che il plugin non dipende da ciò che l'app ha installato, e ciò che installa non raggiunge
l'app né altri plugin. Un arresto anomalo o una chiamata allo strumento che non risponde restano nel
worker. L'SDK è l'unico pacchetto che il plugin deve portare con sé, e gira su Python 3.11 e successivi.

## Che cosa offre un plugin {#offers}

`entries` in `pyproject.toml` elenca ciò che il plugin offre, e ogni voce è di uno di tre tipi:

- Un **esperimento**: una funzione che imposta, attende, legge ed emette punti
  ([il primo esperimento](first-experiment.md)).
- Un **driver**: una classe che insegna all'app a parlare con un modello di strumento ([un driver](driver.md)).
- Un'**analisi**: una funzione che legge misure concluse e restituisce una figura o un fit ([analisi](analysis.md)).

Un esperimento non nomina mai uno strumento. Dichiara dei **ruoli**, ciascuno di un **tipo** come
`SourceMeter`. Un driver dice quali tipi fa ogni canale del suo strumento. Nel **Banco di misura**{.ui}
l'utente assegna a ogni ruolo un canale che fa quel tipo: così lo stesso esperimento gira su qualunque
strumento con i canali adatti ([ruoli](roles.md)).

```mermaid
flowchart LR
  EX["Esperimento"]:::plugin --> R["Ruolo · SourceMeter"]:::project
  DR["Driver"]:::plugin --> CH["Canale · fa SourceMeter"]:::hw
  CH -- "banco" --> R
  classDef hw fill:#12926a26,stroke:#12926a
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
  classDef project fill:#2563eb1f,stroke:#2563eb
```

## Cosa c'è nella cartella {#folder}

La curva IV di questa guida ha quattro file:

| File | Che cos'è |
|---|---|
| `pyproject.toml` | Nome, Python e SDK richiesti, e ciò che il plugin offre. |
| `iv_curve.py` | L'esperimento. |
| `test_iv_curve.py` | I test; non servono né l'app né uno strumento ([test](testing.md)). |
| `uv.lock` | Scritto da `uv`: la versione esatta di ogni pacchetto. |

`pyproject.toml` ha due parti speciali.

- La tabella `[tool.nanoapp]` ha una riga `entries`, scritta a mano. Ogni voce è `modulo:oggetto`: il
  nome del file senza `.py`, i due punti, il nome della funzione o della classe.
- Sotto, tra `# >>> nanoapp` e `# <<< nanoapp`, c'è il **manifest**: ogni parametro, colonna e ruolo
  del plugin, così l'app mostra il modulo senza eseguire il codice. È generato: lo scrive
  `python -m nanoapp_sdk sync`, da rilanciare dopo aver cambiato un nome, un'unità, un limite o
  un'etichetta.

`[tool.nanoapp]` ha due chiavi facoltative. `systems` elenca dove il plugin funziona, tra `"windows"`,
`"linux"` e `"macos"` (tutti e tre se manca). `requires` elenca il software necessario fuori da
Python, come un driver del costruttore: ogni voce ha un `name` e, se si vuole, un `why` e un `url`, che
l'app mostra a chi prepara lo strumento. Una chiave scritta male viene rifiutata.

La prima volta che l'app usa un plugin costruisce una sola volta `.venv` nella cartella del plugin, a
partire da `uv.lock`, e segnala che sta preparando il plugin. Senza `uv.lock` segnala che il plugin non
può essere preparato; il file lo scrive `uv sync`.

Per condividere un plugin basta tenerlo in un repository Git, con `pyproject.toml` e `uv.lock` in cima, e
marcare ogni versione con un tag (`v0.2.1`). Gli altri lo aggiungono con **Aggiungi da Git…**{.ui} e
**Aggiorna**{.ui} prende il tag più recente (vedi [I plugin nelle Impostazioni](../use/plugins.md)).

### Installare uv {#uv}

`uv` costruisce gli ambienti, quindi serve all'app. L'installazione con una riga di NanoApp lo
include (vedi [Installare e aggiornare](../use/install.md)); su un computer dove si scrivono plugin va
installato una volta, dalla [pagina di installazione di uv](https://docs.astral.sh/uv/getting-started/installation/).
Per verificare, in un nuovo terminale:

```sh
uv --version
```

### Le versioni di Python {#python}

`requires-python` in `pyproject.toml` indica il Python più vecchio supportato, per esempio `">=3.11"`.
`uv` trova un Python adatto o lo scarica. Con la versione più bassa possibile il plugin funziona anche sui
computer di laboratorio meno aggiornati.

## Dove guarda l'app {#where}

L'app guarda nelle cartelle chiamate `plugins`. Ogni sottocartella con un `pyproject.toml` che contiene una
tabella `[tool.nanoapp]` è un plugin; i nomi che iniziano con un punto sono ignorati. Un secondo plugin con
lo stesso nome di progetto viene ignorato, e l'app ne dice il motivo.

- `plugins` nella cartella delle impostazioni: `~/.config/nanoapp` su Linux (o `nanoapp` dentro
  `XDG_CONFIG_HOME`, se è un percorso assoluto), `~/Library/Application Support/NanoApp` su macOS,
  `%APPDATA%\NanoApp` su Windows. Qui vanno i plugin propri. Una cartella che non esiste viene saltata: va
  creata.
- `plugins` accanto alla cartella `src` dell'app, quando l'app gira da una copia del suo repository.
  La usano solo i plugin ufficiali.

Un plugin può anche restare dov'è: **Impostazioni**{.ui}, **Plugin**{.ui}, **Aggiungi da una cartella…**{.ui}.
Per copiarlo invece nella cartella `plugins`, si lascia fuori `.venv` e si tiene `uv.lock` (vedi
[Sincronizzare, eseguire, vederlo nell'app](first-experiment.md#sync-run)).

La schermata **Esperimenti**{.ui} mostra le cartelle sotto **I plugin si cercano in**{.ui}, come
collegamenti; **Apri la cartella**{.ui} ne apre una nel gestore di file. Dopo aver aggiunto o modificato
un plugin si preme **Aggiorna**{.ui}.

Avanti: [il primo esperimento](first-experiment.md).
