# Un plugin è una cartella

Tutto ciò con cui l'app può misurare viene da plugin. Il modello di uno strumento è un plugin.
Un esperimento è un plugin. Questa parte della guida ti mostra come scriverne uno.

Devi conoscere un po' di Python: funzioni, argomenti, un ciclo `for`. Non devi sapere nulla di
thread, di Qt o di come si costruiscono i pacchetti. Ci pensa l'SDK, la piccola libreria che
importi.

## Cosa c'è nella cartella {#folder}

Un plugin è una cartella. La cartella è un piccolo progetto Python con un suo ambiente. Quello che
installi per lui non tocca né l'app né un altro plugin.

La cartella dell'esempio di questa guida, la curva IV, contiene quattro cose:

| File | Cos'è |
|---|---|
| `pyproject.toml` | Il file del progetto: il nome, il Python che serve, l'SDK che usa e l'elenco di ciò che offre. |
| `iv_curve.py` | Il tuo codice: l'esperimento. |
| `test_iv_curve.py` | I tuoi test. Girano sul tuo portatile, senza app e senza strumenti. |
| `uv.lock` | Scritto da `uv`: le versioni esatte di tutto ciò che il plugin usa. |

Due cose in `pyproject.toml` sono speciali.

- La tabella `[tool.nanoapp]` ha una riga `entries`. Dice cosa offre il plugin, come
  `modulo:oggetto`: il nome del file senza `.py`, i due punti e il nome della funzione o della
  classe. Questa riga la scrivi tu.
- Sotto, tra una riga che comincia con `# >>> nanoapp` e una riga che comincia con `# <<< nanoapp`,
  c'è il **manifest**. Elenca ogni parametro, colonna e ruolo di strumento del tuo esperimento,
  così l'app può mostrare il modulo senza far girare il tuo codice. Non lo scrivi mai. Lo scrive
  il comando `python -m nanoapp_sdk sync`, a partire dal tuo codice. Dopo aver cambiato nel codice
  un nome, un'unità, un limite o un'etichetta, esegui di nuovo `sync`.

Altre due chiavi di `[tool.nanoapp]` sono facoltative. `systems` elenca i sistemi su cui il plugin
funziona, scelti tra `"windows"`, `"linux"` e `"macos"`; se la lasci fuori, valgono tutti e tre.
`requires` elenca il software che serve al plugin fuori da Python, per esempio un driver dello
strumento. Ogni voce ha un `name` e, se vuoi, un `why` e un `url`; l'app li mostra a chi prepara lo
strumento. Una chiave scritta male viene rifiutata.

Non devi mettere il plugin in una cartella `plugins`: **Impostazioni**{.ui}, **Plugin**{.ui}, **Aggiungi da una cartella…**{.ui} lo
aggiunge dov'è, e **Aggiungi da Git…**{.ui} ne aggiunge uno da un repository (vedi [I plugin nelle Impostazioni](../use/plugins.md)).
Per condividere un plugin, tienilo in un repository Git con `pyproject.toml` e `uv.lock` in cima, e dai un tag a ogni release (`v0.2.1`).
Gli altri lo aggiungono dal suo indirizzo, e **Aggiorna**{.ui} prende il tag più recente.

La prima volta che l'app usa un plugin, ne costruisce l'ambiente: una cartella `.venv` dentro la
cartella del plugin, fatta da `pyproject.toml` e `uv.lock`. Ci vuole un momento, una volta sola.
Mentre lavora, l'app mostra che sta preparando il plugin. Per farlo le serve `uv.lock`: senza
quel file dice che il plugin non può essere preparato. Lo scrive `uv sync` nella cartella del
plugin, e la pagina seguente mostra quando eseguirlo.

### Installare uv {#uv}

`uv` è lo strumento che crea l'ambiente. Lo usa anche l'app, quindi deve essere installato sul
computer dove gira l'app. L'installazione di NanoApp con una riga lo installa per te (vedi [Installare e aggiornare](../use/install.md)); questo
vale per il computer dove scrivi i plugin. Installalo una volta, dalla [pagina di installazione di uv](https://docs.astral.sh/uv/getting-started/installation/),
poi apri un nuovo terminale e controlla:

```sh
uv --version
```

### Le versioni di Python {#python}

L'SDK funziona con Python 3.11 e successivi. Il `pyproject.toml` del tuo plugin dice quale Python
gli serve in `requires-python`, per esempio `">=3.11"`. `uv` trova un Python adatto, o lo scarica,
quindi non devi installarlo tu. Scegli la versione più vecchia che puoi: così il plugin funziona
anche su un computer di laboratorio con un Python più vecchio.

## Dove guarda l'app {#where}

L'app cerca i plugin nelle cartelle chiamate `plugins`. Ogni plugin è una sottocartella di una di
queste: l'app apre ogni sottocartella che ha un `pyproject.toml` con una tabella `[tool.nanoapp]`,
e salta i nomi che cominciano con un punto. Due plugin non possono avere lo stesso nome di
progetto: il secondo viene ignorato, e l'app ne dice il motivo.

Le cartelle sono:

- `plugins` dentro la cartella delle impostazioni dell'app. Qui metti i tuoi plugin.
  La cartella delle impostazioni è `~/.config/nanoapp` su Linux,
  `~/Library/Application Support/NanoApp` su macOS e `%APPDATA%\NanoApp` su Windows. Su Linux, se
  la variabile d'ambiente `XDG_CONFIG_HOME` è un percorso assoluto, la cartella è invece `nanoapp`
  dentro quel percorso.
- `plugins` accanto alla cartella `src` dell'app, quando fai partire l'app da una copia del suo
  repository. La usano solo i plugin di prima parte.

Una cartella che non esiste ancora viene saltata. La crei tu.

Per mettere lì un plugin, copia la sua cartella senza `.venv` e con `uv.lock`: vedi
[Sincronizzare, eseguire, vederlo nell'app](first-experiment.md#sync-run).

L'app ti dice dove cerca. Nella schermata **Esperimenti**{.ui}, quando non trova nessun plugin, dice
dove si mettono gli esperimenti, e sotto l'elenco mostra **I plugin si cercano in**{.ui} con le
cartelle come collegamenti. **Apri la cartella**{.ui} ne apre una nel tuo gestore di file. Dopo aver
aggiunto o cambiato un plugin, premi **Aggiorna**{.ui}: l'app rilegge le cartelle.

Avanti: [il tuo primo esperimento](first-experiment.md).
