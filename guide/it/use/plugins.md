# I plugin nelle Impostazioni

In NanoApp ogni modello di strumento, ogni esperimento e ogni analisi proviene da un plugin. La sezione **Plugin**{.ui} delle
[Impostazioni](settings.md#settings) (<kbd>Ctrl ,</kbd>) elenca tutti i plugin che NanoApp conosce, indicando per ciascuno da
dove viene e se è pronto, e permette di aggiungerli, aggiornarli, nasconderli e rimuoverli. Per scrivere un plugin si veda la
[guida per chi scrive plugin](../write/index.md#folder).

![La sezione Plugin delle Impostazioni](../assets/pictures/settings-plugins.png)

## Perché un plugin va preparato {#environments}

Ogni plugin gira in un ambiente separato, costruito a partire dal suo file di blocco, e il suo codice viene eseguito in un processo
worker a parte che comunica con NanoApp. In questo modo due plugin non si disturbano mai a vicenda e il Python del computer
resta intatto. L’ambiente viene costruito al primo utilizzo: per questo un plugin va **preparato** prima di poterlo usare, e la
prima volta serve la rete.

```mermaid
flowchart LR
  P["Cartella del plugin"] -->|Prepara| E["Ambiente dedicato"]
  E --> W["Processo worker"]
  W --> A["NanoApp"]
```

??? note "Dettagli: dove si trovano gli ambienti"
    - Per un plugin aggiunto da una cartella, da Git o dalla cartella dei plugin: una cartella `.venv` dentro quella del plugin.
    - Per un plugin fornito con l’app: una cartella riservata a NanoApp, così da non scrivere mai nella cartella di
      installazione. È `%LOCALAPPDATA%\NanoApp\envs` in Windows, `~/Library/Application Support/NanoApp/envs` in macOS e
      `~/.local/share/nanoapp/envs` in Linux. Nello zip, invece, gli ambienti si trovano dentro lo zip stesso, già preparati
      (si veda [Lo zip portatile](install.md#zip)).

    Se un ambiente va perso o si danneggia, **Prepara di nuovo**{.ui} lo ricostruisce.

## Leggere l’elenco {#list}

La prima riga indica quanti plugin ci sono. Ogni plugin ha poi una voce con il nome, una riga che ne indica la provenienza e un
pallino con una parola che ne descrive lo stato. La riga della provenienza riporta l’origine, poi la versione e, se il plugin ne
indica meno di tre, i sistemi per cui è fatto.

| Origine | Significato |
|---|---|
| **Incluso in NanoApp**{.ui} | Fornito con l’app: la curva di trasferimento, la curva di uscita, la mappa gate–drain, le analisi FET, il source meter simulato, il lock-in simulato e il criostato simulato. È in sola lettura e si aggiorna insieme all’app; si può nascondere, ma non rimuovere. |
| **Git**{.ui} | Aggiunto da un indirizzo Git. NanoApp ne conserva una copia nella cartella dei plugin e ne mostra il tag o il ramo. |
| **Cartella**{.ui} | Aggiunto da una cartella e usato lì dove si trova, così chi lo scrive può modificarlo direttamente. La riga ne mostra il percorso. |
| **Cartella dei plugin dell’utente**{.ui} | Copiato a mano nella cartella `plugins` dentro la cartella delle impostazioni di NanoApp. |
| **Nella copia del progetto**{.ui} | Compare solo quando NanoApp viene eseguito da una copia del suo repository, e indica i plugin presenti in quella copia. |

| Stato | Significato |
|---|---|
| **Pronto**{.ui} | L’ambiente è costruito, quindi esperimenti e strumenti del plugin si possono usare. |
| **Da preparare**{.ui} | L’ambiente non è ancora stato costruito. Lo costruisce **Prepara di nuovo**{.ui} nel menu del plugin, oppure l’apertura di uno dei suoi esperimenti (nel frattempo la scheda mostra **Preparazione…**{.ui}). |
| **Non si è potuto preparare**{.ui} | La costruzione dell’ambiente non è riuscita, e la riga sotto il nome ne spiega il motivo. Si veda [Un plugin non si può preparare](problems.md#not-prepared). |
| **Non fatto per Linux** (o **Windows**, **macOS**) | Il plugin dichiara di essere fatto per altri sistemi. Resta nell’elenco, ma su questo computer potrebbe non funzionare. |
| **Non si riesce a leggere il suo manifesto**{.ui} | Il `pyproject.toml` del plugin contiene un errore; la riga sotto il nome riporta, tra virgolette, quanto ha detto il lettore del manifesto. |
| **Non generato**{.ui} | Nel manifesto manca qualcosa che il codice dichiara; la riga sotto il nome dice che cosa, e di eseguire `python -m nanoapp_sdk sync` nella cartella. |
| **Ignorato: stesso nome di un altro**{.ui} | Un’altra cartella fornisce già un plugin con questo nome; la riga sotto il nome la indica. |
| **Non utilizzabile**{.ui} | Un altro problema, che la riga sotto il nome spiega. |

Quando per un plugin è uscito un aggiornamento, compaiono **aggiornamento: v0.3.0** (il tag più recente) e il pulsante
**Aggiorna**{.ui}.

## Aggiungere da una cartella {#add-folder}

Premere **Aggiungi da una cartella…**{.ui} e scegliere la cartella del plugin nella finestra
**Scegliere la cartella del plugin**{.ui}. La cartella deve contenere un plugin, cioè un `pyproject.toml` con una tabella
`[tool.nanoapp]`; se non lo contiene, NanoApp lo segnala e non aggiunge nulla. La cartella non viene copiata: per modificare il
plugin si lavora direttamente lì.

## Aggiungere da Git {#add-git}

Premere **Aggiungi da Git…**{.ui}. Nella finestra **Aggiungi un plugin da Git**{.ui} si inserisce l’**Indirizzo**{.ui} di un
repository (ad esempio su GitHub) e, se serve, **Tag o ramo (facoltativo)**{.ui}; se quest’ultimo resta vuoto, NanoApp prende il
tag più recente. Il repository viene copiato nella cartella dei plugin.

Sul computer deve essere installato Git: se manca, NanoApp lo segnala e la [Diagnostica](settings.md#doctor) spiega dove
trovarlo. Per scegliere da un elenco invece di scrivere un indirizzo si veda [Sfogliare](#browse).

## Sfogliare l’elenco dei plugin {#browse}

Premere **Sfoglia…**{.ui} per vedere i plugin che il progetto NanoApp elenca e installarne uno senza conoscerne l’indirizzo. La
finestra **Sfoglia i plugin**{.ui} indica il nome di ciascuno, dice con una parola se è **Ufficiale**{.ui} (fatto con NanoApp) o della
**Comunità**{.ui} (fatto da altri) e lo descrive in una riga.

![La finestra Sfoglia i plugin: un plugin ufficiale da installare, uno già installato, uno della comunità con il suo avviso, uno che richiede un NanoApp più recente](../assets/pictures/settings-browse.png)

| Cosa mostra la voce | Significato |
|---|---|
| **Installa**{.ui} | Non è ancora su questo computer. Il pulsante fa quello che fa **Aggiungi da Git…**{.ui} con l’ultimo tag, con lo stesso avanzamento e gli stessi rifiuti. |
| **Installato**{.ui} | Un plugin con quel nome è già nell’elenco dei Plugin. |
| **Integrato**{.ui} | Viene fornito con NanoApp. Non c’è nulla da installare; se la sua voce dice **Nascosto**{.ui}, **Mostra**{.ui} nel [menu](#menu) lo riporta. |
| **Richiede NanoApp 0.2.0** | Richiede un NanoApp più recente di questo. Prima si aggiorna NanoApp (si veda [Aggiornamenti](settings.md#updates)); non c’è nessun pulsante. |

Un plugin della **Comunità**{.ui} ha una riga sopra **Installa**{.ui}: «Il suo codice viene eseguito su questo computer con i permessi
di chi lo usa. Installarlo solo se ci si fida del suo autore.» Un plugin è codice e gira con gli stessi permessi di chi lo usa: prima di
premere **Installa**{.ui} conviene leggere che cosa fa, o chiederlo all’autore. Un plugin **Ufficiale**{.ui} non ha questa riga.

La riga in alto dice da dove viene l’elenco. NanoApp lo legge dal progetto al massimo una volta al giorno: la prima volta che si apre
**Sfoglia…**{.ui} in una giornata lo chiede e scrive «Elenco del 14 dic». Senza connessione mostra la copia che si era tenuta, «Elenco del 9 dic,
senza connessione», e se non ne ha quella fornita con questa versione, «Elenco fornito con questa versione, senza connessione».

## Usare il menu di un plugin {#menu}

Il menu di un plugin si apre con i tre puntini sulla sua riga, con il clic destro o con il tasto menu, e propone le voci adatte
all’origine del plugin:

- **Mostra cartella**{.ui} apre la cartella del plugin nel gestore di file, ed è sempre presente.
- **Aggiorna**{.ui}, per i plugin da Git, passa al tag più recente o all’ultimo commit del ramo.
- **Prepara di nuovo**{.ui} ricostruisce l’ambiente. Serve quando lo stato è **Da preparare** o **Non si è potuto preparare**,
  oppure quando l’ambiente si è danneggiato.
- **Nascondi**{.ui} e **Mostra**{.ui}, per i plugin inclusi nell’app: un plugin nascosto non compare tra gli esperimenti e gli
  strumenti che si possono aggiungere, e la sua riga indica **Nascosto**{.ui}.
- **Rimuovi**{.ui}, per i plugin da Git, toglie il plugin dall’elenco e ne sposta la cartella nel cestino.
- **Dimentica**{.ui}, per i plugin da una cartella, toglie il plugin dall’elenco senza toccare la cartella.

## Cercare aggiornamenti {#updates}

**Cerca aggiornamenti**{.ui} controlla, per ogni plugin da Git, se esiste un tag più recente. La pagina indica poi quanti plugin
si possono aggiornare, oppure che **Ogni plugin da Git è aggiornato.** I plugin aggiornabili mostrano
**aggiornamento: <versione>** e il pulsante **Aggiorna**{.ui}.

## Quando una misura usa il plugin {#in-use}

Un plugin usato da una misura, dalla coda, da un’analisi o da uno strumento non si può modificare: se si prova ad aggiornarlo, rimuoverlo o prepararlo di
nuovo, NanoApp risponde **Una misura, la coda, un’analisi o uno strumento sta usando questo plugin. Riprovare quando finisce.** Lo stesso vale mentre è
ancora in corso un’altra operazione: in quel caso basta aspettare che l’indicatore di attività si fermi.

??? note "Dettagli: i messaggi di errore della sezione Plugin"
    | Messaggio di NanoApp | Causa |
    |---|---|
    | "Quella cartella non contiene un plugin di NanoApp: il suo pyproject.toml non ha la tabella [tool.nanoapp]." | La cartella non contiene un plugin. |
    | "Non si riesce a leggere il manifesto del plugin: %1" | Un errore nel `pyproject.toml`, di cui segue il motivo. |
    | "Quel plugin è già nell’elenco." | Il plugin è stato aggiunto due volte. |
    | "Git non è installato. Installarlo (la pagina Stato spiega come), poi riprovare." | Git non è installato. |
    | "uv non è installato e NanoApp ne ha bisogno per preparare un plugin. La pagina Stato spiega come installarlo." | uv non è installato. |
    | "Un plugin incluso in NanoApp non si può rimuovere. Nasconderlo." | **Rimuovi**{.ui} su un plugin incluso in NanoApp. |

    Gli altri messaggi sono descritti in [Un plugin non si può preparare](problems.md#not-prepared) e in
    [Altri problemi](problems.md#other-problems).
