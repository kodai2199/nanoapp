# Impostazioni e lingue

## Impostazioni {#settings}

!!! abstract "In breve"
    **Impostazioni**{.ui} (<kbd>Ctrl ,</kbd>) apre un pannello con cinque sezioni: **Generale**{.ui}, **Cartella dei dati**{.ui},
    **Plugin**{.ui}, **Diagnostica**{.ui} e **Aggiornamenti**{.ui}. Una scelta vale subito, senza salvare. Alcune impostazioni
    appartengono all'utente che le ha fatte, altre al computer.

Il pannello si apre con **Impostazioni**{.ui} nella barra laterale o con <kbd>Ctrl ,</kbd> e si chiude con **Chiudi**{.ui} o
<kbd>Esc</kbd>. <kbd>F1</kbd> sul pannello apre questa pagina. Le sezioni si scelgono con i pulsanti in alto; il pannello si apre
su **Generale**{.ui}.

![Il pannello Impostazioni](../assets/pictures/settings.png)

### Generale {#general}

| Impostazione | Che cosa fa |
|---|---|
| **Lingua**{.ui} | La lingua dell'app; vedi [Lingue](#languages). |
| **Aspetto**{.ui} | **Sistema**{.ui} segue il computer; **Chiaro**{.ui} e **Scuro**{.ui} restano come scelti. Per utente. |
| **Quando si apre un progetto**{.ui} | La sezione su cui si apre un progetto: **Panoramica**{.ui}, **Banco di misura**{.ui}, **Esperimenti**{.ui}, **Misure**{.ui} oppure **La sezione lasciata**{.ui}. Per utente. |
| **Carattere**{.ui} | **Inter**{.ui} arriva con NanoApp e ha lo stesso aspetto su ogni computer; **Sistema**{.ui} usa quello del computer. |
| **Strumenti simulati**{.ui} | **Attivo**{.ui} permette di aggiungere al banco il source meter simulato, per esercitarsi o per provare un esperimento prima di toccare un campione. Tutto ciò che si fa con lui porta l'etichetta **Simulato**{.ui}. **Disattivo**{.ui} lo nasconde. |
| **Dopo ogni misura si scrive anche**{.ui} | **CSV**{.ui} e **PNG**{.ui}, entrambi accesi per un utente nuovo. Se accesi, ogni misura che finisce ottiene quel file nella sua cartella `exports`. Per utente. |
| **Coda**{.ui} | **Avviso quando la coda si mette in attesa o finisce**{.ui}, acceso all’inizio: una notifica quando la coda aspetta o finisce (vedi [Quando non si è davanti alla finestra](run.md#queue-tells)). Spento, il titolo della finestra e la barra delle applicazioni cambiano lo stesso. |

??? note "Dettagli: sezione di apertura, interruttore del tema, strumenti simulati"
    - **La sezione lasciata**{.ui} è quella in cui si era l'ultima volta che si è lasciato un progetto, finché NanoApp resta aperto;
      dopo un riavvio il progetto si apre sulla Panoramica. La stessa scelta è nella barra laterale: clic destro su
      **Banco di misura**{.ui}, **Esperimenti**{.ui} o **Misure**{.ui}, poi **Aprire questa sezione all'apertura di un progetto**{.ui}.
    - L'interruttore con il sole e la luna in fondo alla barra laterale è una scorciatoia per **Chiaro**{.ui} e **Scuro**{.ui}; il
      cercatore (<kbd>Ctrl F</kbd>) ha un comando per ogni aspetto.
    - **Strumenti simulati** appartiene al computer, non a un utente né a un progetto. Cambiarlo riapre il banco di un progetto
      aperto, dopo aver portato a zero gli strumenti lontani da zero volt.

### Cartella dei dati {#data-folder}

La sezione **Cartella dei dati**{.ui} mostra dove NanoApp conserva utenti, progetti e misure, nella forma
`<cartella dei dati>/<utente>/<progetto>/<cartella della misura>/`; ogni cartella di misura ha una cartella `exports` per i file
esportati. Per impostazione predefinita è una cartella nell'area dell'utente.

- **Mostra cartella**{.ui} la apre nel gestore file.
- **Cambia…**{.ui} apre **Scegliere la cartella dei dati**{.ui}. NanoApp deve poterci scrivere.
- **Predefinita**{.ui} torna alla cartella solita; è spento mentre questa è già in uso.

Una cartella nuova parte con utenti e progetti suoi. La vecchia non viene copiata né spostata: scegliendola di nuovo si rivedono i
suoi dati. Cambiare cartella con un progetto aperto chiude prima il banco, dopo aver portato le uscite a zero.

??? note "Dettagli: una cartella che non si può usare"
    Un avviso nella schermata iniziale lo dice e offre **Impostazioni**{.ui}. Finché non si sceglie una cartella in cui si può
    scrivere, non si creano utenti né progetti. Vedi [Quando qualcosa va storto](problems.md#other-problems).

### Plugin {#plugins-section}

**Plugin**{.ui} elenca i plugin che NanoApp conosce, da dove viene ciascuno e se è pronto, e li aggiunge, aggiorna, nasconde e
rimuove. Vedi [I plugin nelle Impostazioni](plugins.md).

### Diagnostica {#doctor}

**Diagnostica**{.ui} esegue un controllo per riga su ciò che serve al computer per NanoApp e i suoi plugin, e dice che cosa fare.
Parte all'apertura e di nuovo con **Controlla di nuovo**{.ui}. La prima riga indica versione e sistema, per esempio
**NanoApp 0.7.0 · Windows**.

![La pagina Diagnostica](../assets/pictures/settings-doctor.png)

Ogni riga ha un segno, una parola e una frase. La parola c'è sempre, così i segni non dipendono dal colore.

??? note "Dettagli: i segni e i controlli"
    | Segno | Parola | Significato |
    |---|---|---|
    | ✓ | **Va bene**{.ui} | Controllato, tutto a posto. |
    | ! | **Attenzione**{.ui} | Funziona, ma da guardare: per esempio un plugin che non dice di essere fatto per questo sistema. |
    | ✗ | **Problema**{.ui} | Manca qualcosa e un plugin o l'app non funzionerà senza. |
    | ? | **Da verificare a mano**{.ui} | NanoApp non può controllarlo. La riga dice che cosa guardare e ha **Apri la pagina**{.ui} se c'è una pagina da leggere. |

    Le righe controllano:

    - **uv**: che sia installato, e la versione. NanoApp lo usa per costruire gli ambienti dei plugin; se manca, la riga ha
      **Come installarlo**{.ui}.
    - La **Cartella dei dati**, la **Cartella delle impostazioni** e la **Cartella del registro**: che NanoApp possa scriverci.
    - Ogni plugin: se il suo ambiente è pronto e se dice di essere fatto per questo sistema.
    - Ciò che un plugin dice di richiedere sul computer (un driver VISA, il software di un produttore): una riga da controllare a
      mano, con la sua pagina.
    - **Git**, se un plugin viene da Git, e se GitHub è raggiungibile. Servono solo ai plugin da Git e alla ricerca di
      aggiornamenti.

**Copia il resoconto**{.ui} mette la Diagnostica negli appunti come testo semplice, da incollare in un messaggio a chi aiuta. Il
resoconto contiene la versione di NanoApp, il sistema, ogni plugin con origine e stato, e ogni controllo con i suoi dettagli,
percorsi delle cartelle compresi. Non contiene nulla dei dati: né utenti, né progetti, né misure, né valori.

**Icone**{.ui} ha **Crea le icone**{.ui}: crea la voce del menu Start, l'icona sul desktop o la voce del menu delle applicazioni
che avvia NanoApp (vedi [Le icone](install.md#icons)). Una copia estratta da uno zip non ne crea, e lo dice.

### Aggiornamenti {#updates}

**Aggiornamenti**{.ui} mostra la versione installata, per esempio **NanoApp 0.7.0**, e l'interruttore
**Cercare una nuova versione una volta al giorno**{.ui}, acceso all'inizio. NanoApp interroga GitHub una volta al giorno, tace se non
riceve risposta e non installa mai senza un clic. Una riga sotto l'interruttore dice che cosa si sa:
**Cerco una nuova versione…**{.ui}, **NanoApp è aggiornato.**{.ui}, **Non cerco nuove versioni.**{.ui} oppure
**È uscito NanoApp 0.8.0. La versione in uso è la 0.7.0.**

Quando è uscita una versione più nuova, la pagina offre ciò che si addice al modo in cui NanoApp è stato installato:

| Installato con | La pagina mostra |
|---|---|
| La riga di installazione o l'installer | **Aggiorna alla 0.8.0**: NanoApp si chiude, installa e riparte. Spento finché una misura è in corso o ci sono voci in attesa nella coda. |
| Uno zip o un AppImage | **Apri la pagina della versione**{.ui}: scaricare la nuova e usare quella da lì in poi. |
| winget, Homebrew o AUR | **Aggiornare NanoApp con questo comando:**{.ui} e un comando da copiare. |

??? note "Dettagli: quando un aggiornamento non parte o fallisce"
    Una riga rossa sotto lo stato dice perché. Le frasi sono in [Un aggiornamento è fallito](problems.md#update-problems); il
    guasto che rimette la versione precedente è in [Installare e aggiornare](install.md#updating).

Anche **Aiuto**{.ui} (il pulsante **?** nella barra laterale) mostra la versione.

## Lingue {#languages}

NanoApp e questa guida parlano inglese e italiano. **Lingua**{.ui} in [Generale](#general) elenca tutte le lingue dell'app, ciascuna
col suo nome, e tutta la finestra cambia subito. La scelta vale per l'utente che l'ha fatta.

L'interruttore in fondo alla barra laterale contiene due lingue: **EN**{.ui} e l'ultima altra scelta (**IT**{.ui} prima di ogni
scelta o, senza l'italiano, la prima altra lingua dell'app). Scegliere una lingua nelle Impostazioni, o con il cercatore
(<kbd>Ctrl F</kbd>, poi **Lingua: Italiano**), la mette sull'interruttore. Con tre o più lingue l'interruttore ne mostra comunque
due; le altre si scelgono nelle Impostazioni.

**Apri la guida**{.ui} in **Aiuto**{.ui} apre la guida nella lingua dell'app, in inglese se la guida non ha quella lingua.
