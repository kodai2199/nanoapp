# I plugin nelle Impostazioni

Ogni modello di strumento, esperimento e analisi di NanoApp viene da un plugin. **Plugin**{.ui} nelle
[Impostazioni](settings.md#settings) (<kbd>Ctrl ,</kbd>) elenca i plugin che NanoApp conosce, da dove viene ciascuno e se è pronto,
e li aggiunge, aggiorna, nasconde e rimuove. Per scriverne uno, vedi [Un plugin è una cartella](../write/index.md#folder).

![La pagina Plugin delle Impostazioni](../assets/pictures/settings-plugins.png)

## Perché un plugin va preparato {#environments}

Un plugin gira in un ambiente suo, costruito dal suo lock file, e il suo codice si esegue in un processo worker separato che
dialoga con NanoApp. Due plugin non si disturbano mai e il Python del computer non viene toccato. L'ambiente si costruisce al primo
uso: per questo un plugin va **preparato** prima di funzionare, e la prima volta serve la rete.

```mermaid
flowchart LR
  P["Cartella del plugin"] -->|Prepara| E["Ambiente proprio"]
  E --> W["Processo worker"]
  W --> A["NanoApp"]
```

??? note "Dettagli: dove stanno gli ambienti"
    - Plugin da una cartella, da Git o dalla cartella dei plugin: una cartella `.venv` dentro la cartella del plugin.
    - Plugin incluso nell'app: una cartella di NanoApp stessa, così l'installazione non viene mai scritta:
      `%LOCALAPPDATA%\NanoApp\envs` in Windows, `~/Library/Application Support/NanoApp/envs` in macOS,
      `~/.local/share/nanoapp/envs` in Linux. In uno zip gli ambienti sono dentro lo zip (vedi [Lo zip](install.md#zip)), già
      preparati.

    Se un ambiente si perde o si rompe, **Prepara di nuovo**{.ui} lo ricostruisce.

## Leggere l'elenco {#list}

La prima riga conta i plugin. Ogni plugin ha una riga: il nome, una riga che dice da dove viene, e un puntino con una parola per lo
stato. La riga indica l'origine, poi la versione e i sistemi, quando il plugin ne nomina meno di tre.

| Origine | Significato |
|---|---|
| **Incluso in NanoApp**{.ui} | Arriva con l'app: la curva di trasferimento, la curva di uscita, la curva I-V, le analisi FET, il source meter simulato e il lock-in simulato. Sola lettura, si aggiorna con l'app. Si può nascondere, non rimuovere. |
| **Git**{.ui} | Aggiunto da un indirizzo Git. NanoApp ne tiene una copia nella cartella dei plugin e mostra il tag o il ramo. |
| **Cartella**{.ui} | Aggiunto da una cartella e usato dov'è, così l'autore può modificarlo sul posto. La riga mostra il percorso. |
| **Cartella dei plugin dell’utente**{.ui} | Messo a mano nella cartella `plugins` della cartella delle impostazioni di NanoApp. |
| **Nella copia del progetto**{.ui} | Solo quando NanoApp parte da una copia del suo repository: i plugin di quella copia. |

| Stato | Significato |
|---|---|
| **Pronto**{.ui} | L'ambiente è costruito; esperimenti e strumenti si possono usare. |
| **Da preparare**{.ui} | Non ancora costruito. Lo costruisce **Prepara di nuovo**{.ui} nel menu, e anche l'apertura di un suo esperimento (la scheda dice **Preparazione…**{.ui}). |
| **Non si è potuto preparare**{.ui} | La costruzione non è riuscita; la riga sotto dice perché. Vedi [Un plugin non si può preparare](problems.md#not-prepared). |
| **Non fatto per Linux** (oppure **Windows**, **macOS**) | Il plugin dice di essere fatto per altri sistemi. Resta nell'elenco e qui può non funzionare. |
| **Non si riesce a leggere il suo manifesto** | Il `pyproject.toml` del plugin ha un errore; la riga sotto dice quale. |

Un plugin con un aggiornamento disponibile mostra **aggiornamento: v0.3.0** (il tag più recente) e un pulsante **Aggiorna**{.ui}.

## Aggiungere da una cartella {#add-folder}

Premere **Aggiungi da una cartella…**{.ui} e scegliere la cartella del plugin in **Scegliere la cartella del plugin**{.ui}. La cartella
deve contenere un plugin: un `pyproject.toml` con una tabella `[tool.nanoapp]`; altrimenti NanoApp lo dice e non aggiunge nulla. La
cartella non viene copiata: per cambiare il plugin si modifica quella.

## Aggiungere da Git {#add-git}

Premere **Aggiungi da Git…**{.ui}. **Aggiungi un plugin da Git**{.ui} chiede un **Indirizzo**{.ui} (un repository, per esempio su
GitHub) e, facoltativamente, un **Tag o ramo (facoltativo)**{.ui}. Con entrambi vuoti NanoApp prende il tag più recente. Copia il
repository nella cartella dei plugin.

Serve Git sul computer; se manca, NanoApp lo dice e la [Diagnostica](settings.md#doctor) spiega dove prenderlo.

## Usare il menu di un plugin {#menu}

I tre puntini su una riga (o il clic destro, o il tasto menu) aprono il menu, che offre ciò che si addice all'origine:

- **Mostra cartella**{.ui}: apre la cartella del plugin nel gestore file. Sempre.
- **Aggiorna**{.ui}: per un plugin da Git. Prende il tag più recente, o la punta del ramo.
- **Prepara di nuovo**{.ui}: ricostruisce l'ambiente. Per **Da preparare**, **Non si è potuto preparare**, o un ambiente rotto.
- **Nascondi**{.ui} e **Mostra**{.ui}: per un plugin incluso nell'app. Un plugin nascosto resta fuori dagli esperimenti e dagli
  strumenti che si possono aggiungere; la riga dice **Nascosto**{.ui}.
- **Rimuovi**{.ui}: per un plugin da Git. Esce dall'elenco e la sua cartella va nel cestino.
- **Dimentica**{.ui}: per un plugin da una cartella. Esce dall'elenco; la cartella non viene toccata.

## Cercare aggiornamenti {#updates}

**Cerca aggiornamenti**{.ui} chiede a ogni plugin Git se esiste un tag più nuovo. La pagina dice quanti si possono aggiornare,
oppure **Ogni plugin da Git è aggiornato.** Un plugin con un aggiornamento mostra **aggiornamento: <versione>** e **Aggiorna**{.ui}.

## Mentre una misura usa un plugin {#in-use}

Un plugin usato da una misura o dalla coda non viene cambiato: aggiornarlo, rimuoverlo o prepararlo di nuovo dà
**Una misura o la coda sta usando questo plugin. Riprovare quando finisce.** Lo stesso quando si sta ancora facendo altro: attendere
che il segnale di attività si fermi.

??? note "Dettagli: rifiuti e guasti della pagina Plugin"
    | NanoApp dice | Causa |
    |---|---|
    | "Quella cartella non contiene un plugin di NanoApp: il suo pyproject.toml non ha la tabella [tool.nanoapp]." | La cartella non è un plugin. |
    | "Non si riesce a leggere il manifesto del plugin: %1" | Un errore nel `pyproject.toml`; segue il motivo. |
    | "Quel plugin è già nell’elenco." | Aggiunto due volte. |
    | "Git non è installato. Installarlo (la pagina Diagnostica spiega come), poi riprovare." | Manca Git. |
    | "uv non è installato e NanoApp ne ha bisogno per preparare un plugin. La pagina Diagnostica spiega come installarlo." | Manca uv. |
    | "Un plugin incluso in NanoApp non si può rimuovere. Nasconderlo." | **Rimuovi**{.ui} su un plugin incluso. |

    Gli altri sono in [Un plugin non si può preparare](problems.md#not-prepared) e in [Altri problemi](problems.md#other-problems).
