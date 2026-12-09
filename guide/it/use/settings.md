# Impostazioni e lingue

## Impostazioni {#settings}

!!! abstract "In breve"
    **Impostazioni**{.ui} (<kbd>Ctrl ,</kbd>) apre un pannello diviso in cinque sezioni: **Generale**{.ui},
    **Cartella dei dati**{.ui}, **Plugin**{.ui}, **Diagnostica**{.ui} e **Aggiornamenti**{.ui}. Ogni scelta ha effetto subito,
    senza bisogno di salvare. Alcune impostazioni valgono solo per l’utente che le ha scelte, altre per tutto il computer.

Il pannello si apre dalla voce **Impostazioni**{.ui} della barra laterale o con <kbd>Ctrl ,</kbd>, e si chiude con
**Chiudi**{.ui} o <kbd>Esc</kbd>; premendo <kbd>F1</kbd> mentre è aperto si arriva a questa pagina. Si apre sempre su
**Generale**{.ui}, e le altre sezioni si scelgono con i pulsanti in alto.

![Il pannello delle Impostazioni](../assets/pictures/settings.png)

### Generale {#general}

| Impostazione | Effetto |
|---|---|
| **Lingua**{.ui} | La lingua dell’app, come spiegato in [Lingue](#languages). |
| **Aspetto**{.ui} | Con **Sistema**{.ui} l’app segue il computer, mentre **Chiaro**{.ui} e **Scuro**{.ui} restano fissi. Vale per il singolo utente. |
| **Quando si apre un progetto**{.ui} | La sezione da cui parte un progetto appena aperto: **Panoramica**{.ui}, **Banco di misura**{.ui}, **Esperimenti**{.ui}, **Misure**{.ui} oppure **La sezione lasciata**{.ui}. Vale per il singolo utente; la riga compare solo dopo aver scelto un utente. |
| **Carattere**{.ui} | **Inter**{.ui} viene installato insieme a NanoApp e appare identico su ogni computer; **Sistema**{.ui} usa il carattere del computer. |
| **Strumenti simulati**{.ui} | Con **Attivo**{.ui} si può aggiungere al banco il source meter simulato, utile per fare pratica o per provare un esperimento prima di toccare un campione; tutto ciò che si fa con questo strumento porta l’etichetta **Simulato**{.ui}. **Disattivo**{.ui} lo nasconde. |
| **Dopo ogni misura si scrive anche**{.ui} | **CSV**{.ui} e **PNG**{.ui}, entrambi attivi per un nuovo utente. Per ogni formato attivo, al termine di ogni misura il file corrispondente viene scritto nella cartella `exports` della misura. Vale per il singolo utente. |
| **Coda**{.ui} | **Avviso quando la coda si mette in attesa o finisce**{.ui}, attivo all’inizio, manda una notifica quando la coda si ferma ad aspettare o arriva alla fine, ma solo se la finestra di NanoApp non è quella in primo piano (si veda [Accorgersi che la coda si è fermata](run.md#queue-tells)). Se lo si spegne, il titolo della finestra e la barra delle applicazioni cambiano comunque. |

??? note "Dettagli: sezione di apertura, tema e strumenti simulati"
    - **La sezione lasciata**{.ui} è quella in cui ci si trovava l’ultima volta che si è lasciato il progetto, purché NanoApp sia
      rimasto aperto: dopo un riavvio il progetto si apre sulla Panoramica. La stessa scelta si fa dalla barra laterale, con un
      clic destro su **Banco di misura**{.ui}, **Esperimenti**{.ui} o **Misure**{.ui} e poi
      **Aprire questa sezione all'apertura di un progetto**{.ui}; la stessa voce, scelta sulla sezione già impostata, riporta
      alla Panoramica.
    - L’interruttore con il sole e la luna, in fondo alla barra laterale, è una scorciatoia per passare da **Chiaro**{.ui} a
      **Scuro**{.ui}; nel campo di ricerca (<kbd>Ctrl F</kbd>) c’è inoltre un comando per ciascun aspetto.
    - **Strumenti simulati** è un’impostazione del computer, non di un utente o di un progetto. Se la si cambia mentre un progetto
      è aperto, il banco di misura viene riaperto, dopo aver riportato a zero volt gli strumenti che non lo erano. Se un’uscita non si riesce a portare a zero, un pannello
      (**Alcune uscite non sono a zero**{.ui}) chiede se **Resta**{.ui}, **Riprova**{.ui} o **Esci comunque**{.ui}, e la modifica
      aspetta la risposta.

### Cartella dei dati {#data-folder}

La sezione **Cartella dei dati**{.ui} indica dove NanoApp conserva utenti, progetti e misure, organizzati come
`<cartella dei dati>/<utente>/<progetto>/<cartella della misura>/`. In ogni cartella di misura la cartella `exports`
per i file esportati nasce quando se ne scrive il primo. Normalmente la cartella dei dati è `NanoApp` dentro la cartella
Documenti dell’utente.

- **Mostra cartella**{.ui} la apre nel gestore di file, creandola prima se non esiste.
- **Cambia…**{.ui} apre **Scegliere la cartella dei dati**{.ui}. NanoApp crea la cartella, se manca, e prova a scrivervi un file
  nascosto: se non ci riesce, una riga rossa nel pannello ne spiega il motivo e non cambia nulla. Scegliendo la cartella già in
  uso non cambia nulla.
- **Predefinita**{.ui} torna alla cartella consueta ed è disattivato quando quella cartella è già in uso.

In una nuova cartella si trovano solo gli utenti e i progetti che contiene: quella vecchia non viene né copiata né spostata, e
per ritrovarne il contenuto basta sceglierla di nuovo. Dopo il cambio NanoApp esce dall’utente corrente e mostra la schermata
iniziale, dove si sceglie di nuovo l’utente. Se si cambia cartella con un progetto aperto, NanoApp porta prima le uscite a zero
e chiude il banco di misura; se un’uscita non si riesce a portare a zero, il pannello **Alcune uscite non sono a zero**{.ui}
chiede se **Resta**{.ui}, **Riprova**{.ui} o **Esci comunque**{.ui}, e il cambio aspetta la risposta.

??? note "Dettagli: se la cartella non si può usare"
    In questo caso un avviso nella schermata iniziale lo segnala e offre **Impostazioni**{.ui}. Finché non si sceglie una
    cartella in cui sia possibile scrivere, non si possono creare utenti né progetti. Maggiori dettagli in
    [Altri problemi](problems.md#other-problems).

### Plugin {#plugins-section}

In **Plugin**{.ui} si trovano tutti i plugin che NanoApp conosce, con la loro origine e il loro stato, e da qui si aggiungono,
si aggiornano, si nascondono e si rimuovono. La sezione è descritta in [I plugin nelle Impostazioni](plugins.md).

### Diagnostica {#doctor}

**Diagnostica**{.ui} controlla, una riga alla volta, ciò che serve sul computer a NanoApp e ai plugin, e per ogni controllo dice
che cosa fare. I controlli partono quando si apre la sezione e si ripetono con **Controlla di nuovo**{.ui}. La prima riga riporta
la versione e il sistema, ad esempio **NanoApp 0.7.0 · Windows**.

![La sezione Diagnostica](../assets/pictures/settings-doctor.png)

Ogni riga ha un simbolo, una parola e una frase. La parola è sempre scritta, così il significato non dipende dal colore del
simbolo.

??? note "Dettagli: simboli e controlli"
    | Simbolo | Parola | Significato |
    |---|---|---|
    | ✓ | **Va bene**{.ui} | Controllo superato, tutto a posto. |
    | ! | **Attenzione**{.ui} | Funziona, ma conviene dare un’occhiata: una cartella in cui NanoApp non può scrivere, l’ambiente di un plugin non ancora preparato, un plugin che non dichiara di essere fatto per questo sistema, GitHub non raggiungibile. |
    | ✗ | **Problema**{.ui} | Manca qualcosa, e senza di esso un plugin o l’app non funzioneranno: uv assente o che non parte, Git quando un plugin viene da Git, l’ambiente di un plugin che non si è potuto costruire. |
    | ? | **Da verificare a mano**{.ui} | NanoApp non è in grado di controllarlo. La riga indica che cosa verificare e, se c’è una pagina da leggere, offre **Apri la pagina**{.ui}. |

    Le righe controllano:

    - **uv**: se è installato e in quale versione. NanoApp lo usa per costruire gli ambienti dei plugin; se manca, la riga offre
      **Come installarlo**{.ui}.
    - La **Cartella dei dati**, la **Cartella delle impostazioni** e la **Cartella del registro**: che NanoApp possa scriverci. Il controllo crea e rimuove un file di prova nella cartella, o nella
      più vicina cartella superiore che esiste; se fallisce, la riga è un’**Attenzione**{.ui} e non un **Problema**{.ui}.
    - Ogni plugin: se il suo ambiente è pronto e se il plugin dichiara di essere fatto per questo sistema (compare
      un’**Attenzione**{.ui} solo quando non lo dichiara).
    - Ciò che un plugin dichiara di richiedere sul computer (un driver VISA, il software di un produttore): una riga da
      verificare a mano, con la relativa pagina.
    - **Git**, solo se c’è un plugin che viene da Git, e la raggiungibilità di GitHub, che si controlla sempre. Servono ai plugin da
      Git e alla ricerca di aggiornamenti.

**Copia il resoconto**{.ui} copia negli appunti il contenuto della Diagnostica come testo semplice, da incollare in un messaggio
a chi sta dando assistenza. Il resoconto riporta la versione di NanoApp, il sistema, ogni plugin con origine (shipped, folder, git o checkout) e
stato, e tutti i controlli con i loro dettagli, compresi i percorsi delle cartelle. Ogni controllo vi compare come codice e
dettagli, ad esempio `[ok] uv: uv-found (0.5.1; /path/uv)`, e non con la frase mostrata nella pagina. Dei dati, invece, non
contiene nulla: né utenti, né progetti, né misure, né parametri. Il pulsante è disattivato finché i controlli non sono stati
eseguiti; dopo il clic compare "Il resoconto è stato copiato."

Sotto **Icone**{.ui}, il pulsante **Crea le icone**{.ui} crea ciò che avvia NanoApp: su Windows la voce del menu Start e l’icona
sul desktop, su Linux la voce nel menu delle applicazioni, su macOS quella in `~/Applications`; a operazione riuscita compare "Le
icone sono state create." (si veda [Le icone](install.md#icons)). Una copia che parte da dove è stata estratta (uno zip, oppure
un AppImage estratto e non avviato dal suo file `.AppImage`) non crea icone e lo segnala: "Questa copia di NanoApp parte da dove
è stata estratta, quindi non crea icone. Avviarla da lì."

### Aggiornamenti {#updates}

**Aggiornamenti**{.ui} mostra la versione installata (ad esempio **NanoApp 0.7.0**) e l’interruttore
**Cercare una nuova versione una volta al giorno**{.ui}, che all’inizio è attivo. NanoApp interroga GitHub all’avvio e quando si
attiva l’interruttore, al massimo una volta al giorno (a programma aperto non c’è alcun timer, e una versione di sviluppo non
cerca mai). Se GitHub non risponde non segnala nulla, e non installa mai niente senza un clic. Sotto l’interruttore, una riga
riporta quello che si sa: **Cerco una nuova versione…**{.ui}, **NanoApp è aggiornato.**{.ui}, **Non cerco nuove versioni.**{.ui}
(interruttore spento) oppure **È uscito NanoApp 0.8.0. La versione in uso è la 0.7.0.** **NanoApp è aggiornato.**{.ui} significa
soltanto che non si conosce una versione più recente: compare anche se la ricerca è fallita, era offline o non è ancora partita.

Quando è uscita una versione più recente, la pagina propone l’azione adatta al modo in cui NanoApp è stato installato:

| Installato con | La pagina mostra |
|---|---|
| La riga di installazione o l’installer | **Aggiorna alla 0.8.0**: durante la **Preparazione**{.ui} si scaricano i file (serve la rete), poi NanoApp pone la consueta domanda sull’uscita (uscite a zero, canali lasciati accesi, misura o coda in corso), quindi si chiude, installa la nuova versione e riparte. Se è in corso una misura o la coda ha voci in attesa, il comando viene rifiutato con una riga rossa: “Una misura o la coda è in corso. Aggiornare quando finisce.” |
| Uno zip o un file AppImage | **Apri la pagina della versione**{.ui}, da cui scaricare la nuova versione e usare quella d’ora in poi. |
| winget, Homebrew o AUR | **Aggiornare NanoApp con questo comando:**{.ui} seguito dal comando da copiare. |

??? note "Dettagli: se l’aggiornamento non parte o non riesce"
    Se l’aggiornamento è stato rifiutato o i file non si sono potuti preparare, una riga rossa sotto lo stato ne indica il motivo;
    il significato di ciascun messaggio è spiegato in [Un aggiornamento non è riuscito](problems.md#update-problems). Un errore
    dopo la chiusura di NanoApp non compare qui: lo riporta la schermata iniziale al riavvio, con **Mostra il registro**{.ui}.
    [Installare e aggiornare](install.md#updating) descrive invece il caso in cui l’aggiornamento fallisce e NanoApp torna alla
    versione precedente.

Anche **Aiuto**{.ui} (il pulsante **?** nella barra laterale) mostra la versione.

## Lingue {#languages}

NanoApp e questa guida sono disponibili in inglese e in italiano. **Lingua**{.ui}, nella sezione [Generale](#general), elenca
tutte le lingue dell’app, ciascuna con il proprio nome nella propria lingua, e quando se ne sceglie una l’intera finestra cambia
subito. La scelta vale per il singolo utente.

L’interruttore in fondo alla barra laterale mostra due lingue: **EN**{.ui} e l’ultima altra lingua scelta. Finché non si è scelto
nulla, la seconda è **IT**{.ui} oppure, se l’app non avesse l’italiano, la prima altra lingua disponibile. Una lingua scelta
nelle Impostazioni o dal campo di ricerca (<kbd>Ctrl F</kbd>, poi **Lingua: Italiano**) finisce sull’interruttore. Anche con tre
o più lingue l’interruttore ne mostra solo due, e le altre si scelgono nelle Impostazioni.

**Apri la guida**{.ui} in **Aiuto**{.ui} apre nel browser di sistema la pagina della guida relativa alla schermata in uso, nella
lingua dell’app oppure in inglese se quella pagina non è disponibile. Se non c’è alcuna guida installata, il pulsante non compare.
