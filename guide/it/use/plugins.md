# I plugin nelle Impostazioni

Ogni strumento e ogni esperimento di NanoApp viene da un plugin. Le **Impostazioni**{.ui} hanno una pagina per loro: premi
<kbd>Ctrl ,</kbd> e scegli **Plugin**{.ui} (vedi [Impostazioni](settings.md#settings)). Elenca ogni plugin che NanoApp conosce,
dice da dove viene e se è pronto, e ti lascia aggiungere, aggiornare, nascondere e rimuovere. Per scriverne uno, vedi
[Un plugin è una cartella](../write/index.md#folder).

![La pagina Plugin delle Impostazioni](../assets/pictures/settings-plugins.png)

## Che cosa mostra la pagina {#list}

La prima riga conta i plugin. Sotto, ogni plugin ha una riga con il suo nome, una riga che dice da dove viene, e un puntino con
una parola per il suo stato.

La riga dice da dove viene il plugin, poi la sua versione e i suoi sistemi quando ne nomina meno di tre:

| Origine | Significato |
|---|---|
| **Incluso in NanoApp**{.ui} | Un plugin che arriva con l'app: la curva di trasferimento, la curva I-V, il source meter simulato e il lock-in simulato. È di sola lettura e si aggiorna quando si aggiorna l'app. Lo puoi nascondere, non rimuovere. |
| **Git**{.ui} | Un plugin che hai aggiunto da un indirizzo Git. NanoApp ne tiene una copia nella tua cartella dei plugin e mostra il tag o il ramo. |
| **Cartella**{.ui} | Un plugin che hai aggiunto da una cartella. NanoApp usa la cartella dov'è, quindi il suo autore può modificarla sul posto. La riga mostra il percorso. |
| **Cartella dei plugin dell’utente**{.ui} | Un plugin che hai messo tu nella cartella `plugins` della cartella delle impostazioni di NanoApp. |
| **Nella copia del progetto**{.ui} | Solo quando avvii NanoApp da una copia del suo repository: i plugin di quella copia. |

Lo stato è uno di questi:

| Stato | Significato |
|---|---|
| **Pronto**{.ui} | Il suo ambiente è costruito; i suoi esperimenti e i suoi strumenti si possono usare. |
| **Da preparare**{.ui} | Il suo ambiente non è ancora costruito. Scegli **Prepara di nuovo**{.ui} nel suo menu, oppure apri un suo esperimento: NanoApp lo costruisce e la scheda dice **Preparazione…**{.ui}. La prima volta serve la rete. |
| **Non si è potuto preparare**{.ui} | La costruzione non è riuscita. La riga sotto dice perché (un file di blocco mancante o non aggiornato, per esempio). |
| **Non fatto per Linux** (oppure **Windows**, **macOS**) | Il plugin dice di essere fatto per altri sistemi. Resta nell'elenco e può non funzionare qui. |
| **Non si riesce a leggere il suo manifesto** | Il `pyproject.toml` del plugin ha un errore; la riga sotto dice quale. |

Un plugin con un aggiornamento disponibile mostra **aggiornamento: v0.3.0** (il suo tag più recente) e un pulsante
**Aggiorna**{.ui}.

## Aggiungere da una cartella {#add-folder}

Premi **Aggiungi da una cartella…**{.ui}, scegli la cartella del plugin nella finestra **Scegliere la cartella del plugin**{.ui} e
il plugin entra nell'elenco. La cartella deve contenere un plugin: un `pyproject.toml` con una tabella `[tool.nanoapp]`. Se non
è così, NanoApp lo dice e non aggiunge nulla.

NanoApp non copia la cartella; la usa dov'è. Per cambiare il plugin modifichi la cartella.

## Aggiungere da Git {#add-git}

Premi **Aggiungi da Git…**{.ui}. Una finestra, **Aggiungi un plugin da Git**{.ui}, chiede un **Indirizzo**{.ui} (un repository, per
esempio uno su GitHub) e, se vuoi, un **Tag o ramo (facoltativo)**{.ui}. Premi **Aggiungi**{.ui}. NanoApp copia il repository nella
tua cartella dei plugin. Se lasci vuoti tag e ramo, usa il tag più recente.

Serve Git sul computer. Se non c'è, NanoApp lo dice; [Diagnostica](settings.md#doctor) spiega dove prenderlo.

## Il menu di un plugin {#menu}

I tre puntini su una riga (o il clic destro, o il tasto menu) aprono il suo menu. Che cosa offre dipende da dove viene il plugin:

- **Mostra cartella**{.ui}: apre la cartella del plugin nel gestore file. Sempre.
- **Aggiorna**{.ui}: per un plugin da Git. Prende il tag più recente (o la punta del ramo).
- **Prepara di nuovo**{.ui}: costruisce di nuovo il suo ambiente. Usalo quando lo stato è **Da preparare** o **Non si è potuto
  preparare**, o quando qualcosa ha rotto l'ambiente.
- **Nascondi**{.ui} e **Mostra**{.ui}: per un plugin che arriva con l'app. Un plugin nascosto resta fuori dagli esperimenti e
  dagli strumenti che puoi aggiungere; la riga dice **Nascosto**{.ui}.
- **Rimuovi**{.ui}: per un plugin da Git. Esce dall'elenco e la sua cartella va nel cestino, come dice il messaggio.
- **Dimentica**{.ui}: per un plugin da una cartella. Esce dall'elenco; la sua cartella non viene toccata.

## Cercare aggiornamenti {#updates}

**Cerca aggiornamenti**{.ui} chiede a ogni plugin Git se ha un tag più nuovo. La pagina dice quanti si possono aggiornare,
oppure **Ogni plugin da Git è aggiornato.** Un plugin con un aggiornamento mostra **aggiornamento: <versione>** e
**Aggiorna**{.ui}.

## Mentre una misura usa un plugin {#in-use}

NanoApp non cambia un plugin che una misura o la coda sta usando. Se ci provi (per aggiornarlo, rimuoverlo, prepararlo di nuovo),
dice **Una misura o la coda sta usando questo plugin. Riprova quando finisce.** Lo stesso vale quando si sta ancora facendo
altro: aspetta che il segnale di attività si fermi.

## Dove stanno gli ambienti {#environments}

Ogni plugin gira in un ambiente suo, costruito dal suo file di blocco, così due plugin non si disturbano mai e il Python del tuo
computer non viene mai toccato. Dove sta dipende dal plugin:

- Un plugin da una cartella, da Git o dalla tua cartella dei plugin: una cartella `.venv` dentro la cartella del plugin.
- Un plugin che arriva con l'app: una cartella di NanoApp stessa, così l'installazione non viene mai scritta:
  `%LOCALAPPDATA%\NanoApp\envs` in Windows, `~/Library/Application Support/NanoApp/envs` in macOS, `~/.local/share/nanoapp/envs`
  in Linux. In uno zip gli ambienti sono dentro lo zip, già preparati.

Se un ambiente si perde o si rompe, **Prepara di nuovo**{.ui} lo costruisce un'altra volta.
