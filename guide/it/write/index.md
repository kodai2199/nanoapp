# Un plugin è una cartella

Tutto quello con cui l’app misura e tutto quello che esegue arriva dai plugin, e questa metà della guida spiega
come scriverne uno. Basta un po’ di Python (funzioni, argomenti, un ciclo `for`), perché di thread, protocolli e
comunicazione con l’app si occupa l’SDK, la piccola libreria che il plugin importa.

!!! abstract "In breve"
    - Si parte da **Nuovo plugin…**{.ui} in **Impostazioni**{.ui}, **Plugin**{.ui}. NanoApp scrive la cartella, la si modifica.
    - Un plugin è una cartella. Dichiara **esperimenti**, **driver** e **analisi**.
    - L’app legge ogni plugin quando si apre e quando lo si aggiunge. Dopo una modifica si chiude NanoApp e la si riapre.
    - L’app esegue il codice del plugin in un programma a parte, così un crash resta lì.

## Partire da un esempio {#new}

Si preme **Nuovo plugin…**{.ui}, si sceglie uno dei tre esempi, si scrive un nome e si preme **Crea**{.ui}:

| Esempio | Che cos’è | Da leggere |
|---|---|---|
| **IV curve** | Un esperimento: imposta una tensione, legge la corrente, ripete. | [Il primo esperimento](first-experiment.md) |
| **Pretend meter** | Un driver di strumento senza cavo. Basta sostituire una classe per pilotare il proprio. | [Scrivere un driver](driver.md) |
| **Peak current** | Un’analisi: la corrente massima di ogni curva IV. | [Scrivere un’analisi](analysis.md) |

I tre funzionano così come sono. Si possono copiare e modificare liberamente: hanno licenza MIT, quindi il proprio
plugin può avere qualsiasi licenza.

In un terminale, `nanoapp new` elenca gli esempi e `nanoapp new iv-curve "Diode test"` ne crea uno
([Il comando nanoapp](../use/install.md#command)):

```sh
nanoapp new
```

## Come l’app esegue un plugin {#running}

Quando si apre, o quando lo si crea o aggiunge, l’app prende una copia del plugin. Tutto parte da quella copia
finché non si chiude l’app, quindi una modifica non cambia nulla finché non la si riapre. I file nella propria
cartella restano dell’autore: l’app vi scrive solo `uv.lock`.

La prima volta l’app prepara quello che serve al plugin (l’SDK, un Python, le proprie librerie), e per farlo serve
la rete. Poi avvia un **worker**, un programma a parte che carica il codice. Un plugin non ha bisogno di nulla di
quanto è installato nell’app, e quello che installa non arriva né all’app né agli altri plugin. L’SDK, la piccola
libreria che il plugin importa, funziona con Python 3.11 e successivi.

```mermaid
flowchart LR
  F["Cartella del plugin"]:::plugin --> C["Copia, letta una volta"]:::plugin --> W["Worker"]:::plugin
  W <--> A["App"]
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
```

## Che cosa offre un plugin {#offers}

Ciò che un plugin offre è elencato in `entries`, dentro `pyproject.toml`, e ogni voce è una di queste tre cose:

- Un **esperimento**, cioè una funzione che imposta, attende, legge ed emette punti
  ([il primo esperimento](first-experiment.md)).
- Un **driver**, una classe che insegna all’app a comunicare con un certo modello di strumento
  ([scrivere un driver](driver.md)).
- Un’**analisi**, una funzione che legge misure concluse e restituisce una figura o un fit ([analisi](analysis.md)).

Un esperimento non nomina mai uno strumento: dichiara invece dei **ruoli**, ognuno di un certo **tipo** (ad esempio
`SourceMeter`). Il driver, dal canto suo, indica di quali tipi è ciascun canale del suo strumento. nel modulo dell’esperimento l’utente assegna a ogni ruolo un canale del tipo giusto, e così lo stesso esperimento
funziona su qualunque strumento abbia i canali adatti (si veda [Ruoli](roles.md)).

```mermaid
flowchart LR
  EX["Esperimento"]:::plugin --> R["Ruolo · SourceMeter"]:::project
  DR["Driver"]:::plugin --> CH["Canale · di tipo SourceMeter"]:::hw
  CH -- "strumenti" --> R
  classDef hw fill:#12926a26,stroke:#12926a
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
  classDef project fill:#2563eb1f,stroke:#2563eb
```

## Che cosa c’è nella cartella {#folder}

| File | Contenuto |
|---|---|
| `pyproject.toml` | Nome, che cosa richiede (Python, l’SDK, librerie) e che cosa offre. |
| `iv_curve.py` | Il codice; `pretend_meter.py` o `peak_current.py` negli altri esempi. |
| `test_iv_curve.py` | I test, che non hanno bisogno né dell’app né di uno strumento ([test](testing.md)). |
| `uv.lock` | Lo scrive l’app: la versione esatta di ogni pacchetto. |
| `strings.toml` | Facoltativo: le traduzioni ([etichette in più lingue](languages.md#strings)). |

In `pyproject.toml` ci sono due parti particolari.

- Nella tabella `[tool.nanoapp]` c’è la riga `entries`, che si scrive a mano. Ogni voce ha la forma
  `modulo:oggetto`, cioè il nome del file senza `.py`, i due punti e il nome della funzione o della classe.
- Più sotto, tra `# >>> nanoapp` e `# <<< nanoapp`, c’è la **parte generata**: ogni parametro, colonna e ruolo, così
  il modulo si può mostrare senza eseguire il codice. Non va modificata a mano.

L’app tiene aggiornata la propria parte generata e non scrive quella nella cartella. Dopo aver cambiato un nome,
un’unità, un limite o un’etichetta si esegue `uv run python -m nanoapp_sdk sync` nella cartella del plugin **prima
di condividerlo con Git, prima di `nanoapp run` e prima dei test del plugin**. Lì un plugin che ne è privo viene
rifiutato, con un messaggio che nomina questo comando.

`[tool.nanoapp]` ammette anche due chiavi facoltative. `systems` dice su quali sistemi funziona il plugin,
scegliendo tra `"windows"`, `"linux"` e `"macos"`; se manca, valgono tutti e tre. `requires` elenca il software
esterno a Python di cui il plugin ha bisogno, come il driver fornito dal costruttore dello strumento: ogni voce ha un
`name` e, facoltativamente, un `why` e un `url`, che l’app mostra a chi prepara lo strumento. Una chiave scritta
male viene rifiutata.

Una libreria importata dal codice si aggiunge scrivendo `uv add NOME` nella cartella del plugin.

Per condividere un plugin lo si tiene in un repository Git, con `pyproject.toml` e `uv.lock` nella cartella
principale, e si marca ogni versione con un tag (`v0.2.1`). Gli altri lo aggiungono con **Aggiungi da Git…**{.ui},
e **Aggiorna**{.ui} porta al tag più recente, come spiegato in [I plugin nelle Impostazioni](../use/plugins.md).

### Installare uv {#uv}

L’app porta con sé quello che le serve per preparare un plugin. Per scrivere a mano i comandi `uv` di questa guida
serve `uv`: il comando di una riga con cui si installa NanoApp lo fornisce ([Installare e aggiornare](../use/install.md));
altrimenti lo si installa una volta dalla
[pagina di installazione di uv](https://docs.astral.sh/uv/getting-started/installation/). Per controllare, in un
terminale nuovo:

```sh
uv --version
```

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
  `%APPDATA%\NanoApp` su Windows. **Nuovo plugin…**{.ui} mette qui i plugin; la cartella la crea l’app.
- La cartella `plugins` accanto alla cartella `src` dell’app, quando l’app gira da una copia del suo repository.
  La usano solo i plugin ufficiali.

Un plugin può anche restare dove si trova: basta aggiungerlo da **Impostazioni**{.ui}, **Plugin**{.ui},
**Aggiungi da una cartella…**{.ui}.

La schermata **Esperimenti**{.ui} elenca queste cartelle sotto **I plugin si cercano in**{.ui}, come collegamenti, e
**Apri la cartella**{.ui} ne apre una nel gestore di file. Una cartella messa lì a mano viene letta quando si riapre
l’app, o con **Aggiorna**{.ui}.

Si prosegue con [il primo esperimento](first-experiment.md).
