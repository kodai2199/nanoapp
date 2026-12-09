# Impostazioni e lingue

## Impostazioni {#settings}

Premi **Impostazioni**{.ui} nella barra laterale, oppure premi <kbd>Ctrl ,</kbd>. Un pannello si apre sopra la finestra. Una scelta
vale subito; non c'è niente da salvare. Premi **Chiudi**{.ui} (oppure <kbd>Esc</kbd>) quando hai finito. Premere <kbd>F1</kbd> su
questo pannello apre la guida a questa pagina.

Il pannello ha cinque sezioni, che scegli con i pulsanti in alto: **Generale**{.ui}, **Cartella dei dati**{.ui}, **Plugin**{.ui},
**Diagnostica**{.ui} e **Aggiornamenti**{.ui}. Si apre sempre su **Generale**{.ui}.

![Il pannello Impostazioni](../assets/pictures/settings.png)

### Generale {#general}

| Impostazione | Che cosa fa |
|---|---|
| **Lingua**{.ui} | La lingua dell'app. Vedi [Lingue](#languages). |
| **Aspetto**{.ui} | **Sistema**{.ui} segue il tuo computer; **Chiaro**{.ui} e **Scuro**{.ui} restano come li scegli. Conservato per ogni utente. |
| **Quando si apre un progetto**{.ui} | Dove si apre un progetto: **Panoramica**{.ui}, **Banco di misura**{.ui}, **Esperimenti**{.ui}, **Misure**{.ui} oppure **La sezione lasciata**{.ui}, quella in cui eri l'ultima volta che hai lasciato un progetto, finché NanoApp resta aperto (dopo un riavvio si apre sulla Panoramica). La stessa scelta è nella barra laterale: fai clic destro su **Banco di misura**{.ui}, **Esperimenti**{.ui} o **Misure**{.ui} e scegli **Aprire questa sezione all'apertura di un progetto**{.ui}. Conservato per ogni utente. |
| **Carattere**{.ui} | **Inter**{.ui} è il carattere che arriva con NanoApp e ha lo stesso aspetto su ogni computer. **Sistema**{.ui} usa quello del tuo computer. |
| **Strumenti simulati**{.ui} | **Attivo**{.ui} ti lascia aggiungere il source meter simulato, per allenarti e per provare un esperimento prima di toccare un campione. Tutto quello che fai con lui porta l'etichetta **Simulato**{.ui}. **Disattivo**{.ui} lo nasconde. |
| **Dopo ogni misura si scrive anche**{.ui} | Due interruttori, **CSV**{.ui} e **PNG**{.ui}, entrambi accesi per un utente nuovo. Quando sono accesi, NanoApp scrive quel file da solo ogni volta che una misura finisce, nella cartella `exports` della misura. Conservato per ogni utente. |
| **Coda**{.ui} | **Avviso quando la coda si mette in attesa o finisce**{.ui}, acceso all’inizio. Manda una notifica quando la coda aspetta o finisce (vedi [Quando non sei davanti alla finestra](run.md#queue-tells)). Spento, il titolo della finestra e la barra delle applicazioni cambiano lo stesso. |

L'interruttore con il sole e la luna in fondo alla barra laterale è una scorciatoia per **Chiaro**{.ui} e **Scuro**{.ui}. Anche
il cercatore (<kbd>Ctrl F</kbd>) ha i comandi per tutti e tre gli aspetti.

**Strumenti simulati** appartiene al computer, non a un utente né a un progetto. Cambiarlo riapre il banco di un progetto aperto.
Se uno strumento è lontano da zero volt, NanoApp lo porta prima a zero.

### Cartella dei dati {#data-folder}

La sezione **Cartella dei dati**{.ui} è dove NanoApp conserva tutto quello che fai.

Mostra il percorso. NanoApp conserva lì i tuoi utenti, i progetti e le misure. Per impostazione
predefinita è una cartella nella tua area utente; la pagina mostra dove.

Dentro c'è questa struttura: `<cartella dei dati>/<utente>/<progetto>/<cartella della misura>/`, e ogni cartella di misura ha una
cartella `exports` per i file che esporti.

- **Mostra cartella**{.ui} la apre nel gestore file.
- **Cambia…**{.ui} apre una finestra per scegliere un'altra cartella, **Scegliere la cartella dei dati**{.ui}. NanoApp deve avere il
  permesso di scrivere lì.
- **Predefinita**{.ui} torna alla cartella solita. È spento quando la stai già usando.

Una cartella nuova parte con i suoi utenti e i suoi progetti. NanoApp non copia né sposta quello che c'è in quella vecchia, che
resta dov'era; sceglila di nuovo per vederla. Se cambi cartella mentre un progetto è aperto, il banco si chiude prima, e NanoApp
porta le uscite a zero.

Se la cartella non si può usare, un avviso nella schermata iniziale lo dice e offre **Impostazioni**{.ui}; non puoi creare utenti
né progetti finché non scegli una cartella in cui si può scrivere. Vedi [Quando qualcosa va storto](problems.md#bench-problems).

### Plugin {#plugins-section}

**Plugin**{.ui} elenca i plugin che NanoApp conosce, da dove viene ciascuno e se è pronto, e li aggiunge, aggiorna, nasconde e
rimuove. Ha una pagina sua: [I plugin nelle Impostazioni](plugins.md).

## Diagnostica {#doctor}

**Diagnostica**{.ui} dice che cosa manca al computer per NanoApp e i suoi plugin, una riga per ogni controllo, e che cosa fare.
Esegue i controlli ogni volta che la apri, e di nuovo quando premi **Controlla di nuovo**{.ui}. La prima riga dice la versione e il
sistema, per esempio **NanoApp 0.7.0 · Windows**.

![La pagina Diagnostica](../assets/pictures/settings-doctor.png)

Ogni riga ha un segno, una parola e una frase:

| Segno | Parola | Significato |
|---|---|---|
| ✓ | **Va bene**{.ui} | Controllato, e tutto è a posto. |
| ! | **Attenzione**{.ui} | Funziona, ma guarda: per esempio un plugin che non dice di essere fatto per questo sistema. |
| ✗ | **Problema**{.ui} | Manca qualcosa e un plugin o l'app non funzionerà senza. |
| ? | **Da verificare a mano**{.ui} | NanoApp non può controllarlo. La riga dice che cosa guardare e ha **Apri la pagina**{.ui} quando c'è una pagina da leggere. |

La parola è sempre scritta, quindi i segni non dipendono dal colore. Le righe controllano:

- **uv**: che sia installato e la sua versione. NanoApp ne ha bisogno per costruire gli ambienti dei plugin. Se manca, la riga ha
  **Come installarlo**{.ui}.
- La **Cartella dei dati**, la **Cartella delle impostazioni** e la **Cartella del registro**: che NanoApp possa scriverci.
- Ogni plugin: se il suo ambiente è pronto e se dice di essere fatto per questo sistema.
- Quello che un plugin dice di richiedere sul computer (un driver VISA, il software di un produttore): una riga da controllare a
  mano, con la sua pagina.
- **Git**, quando un plugin viene da Git, e se GitHub si raggiunge. Contano per i plugin da Git e per la ricerca di
  aggiornamenti, e solo per quelli.

**Copia il resoconto**{.ui} mette tutto negli appunti come testo semplice, da incollare in un messaggio a chi ti aiuta. Il
resoconto contiene la versione di NanoApp, il sistema, ogni plugin con la sua origine e il suo stato, e ogni controllo con i suoi
dettagli, compresi i percorsi delle cartelle. Non contiene nulla dei tuoi dati: né utenti, né progetti, né misure, né valori. La
pagina dice **Il resoconto è stato copiato.**

La pagina ha anche **Icone**{.ui}, con **Crea le icone**{.ui}: crea la voce del menu Start, l'icona sul desktop o la voce del menu
delle applicazioni che avvia NanoApp (vedi [Le icone](install.md#icons)). Una copia estratta da uno zip non crea icone, e la
pagina lo dice.

## Aggiornamenti {#updates}

**Aggiornamenti**{.ui} mostra la versione che hai, per esempio **NanoApp 0.7.0**, e un interruttore,
**Cercare una nuova versione una volta al giorno**{.ui}. Acceso all'inizio. Quando è acceso, NanoApp chiede a GitHub una volta al giorno e non dice nulla se non
riesce; non installa mai niente senza un tuo clic. Sotto, una riga dice che cosa si sa: **Cerco una nuova versione…**{.ui},
**NanoApp è aggiornato.**{.ui}, **Non cerco nuove versioni.**{.ui}, oppure **È uscito NanoApp 0.8.0. Hai la versione 0.7.0.**

Quando ne è uscita una più nuova, la pagina offre quello che va bene per come hai installato NanoApp:

- **Aggiorna alla 0.8.0**: NanoApp si chiude, la installa e riparte. Spento finché una misura è in corso o ci sono voci in attesa
  nella coda.
- **Apri la pagina della versione**{.ui}: per uno zip, che sostituisci con il nuovo.
- Un comando da copiare, **Aggiornare NanoApp con questo comando:**{.ui}, per winget, Homebrew e AUR.

Vedi [Installare e aggiornare](install.md#updating). Anche **Aiuto**{.ui} (il pulsante **?** nella barra laterale) mostra la
versione.

## Lingue {#languages}

NanoApp parla inglese e italiano, e anche questa guida. **Lingua**{.ui} nelle [Impostazioni](#settings) è un elenco a discesa di
tutte le lingue che l'app ha, ciascuna scritta con il suo nome. Scegline una e tutta la finestra cambia subito. La scelta è
conservata per l'utente che l'ha fatta, quindi ogni utente può avere una lingua sua.

Anche la barra laterale ha un interruttore **Lingua**{.ui}, in fondo. Contiene due lingue: **EN**{.ui} e l'ultima altra lingua che
hai scelto. Prima che tu ne abbia scelta una contiene **IT**{.ui} oppure, se non c'è l'italiano, la prima altra lingua che l'app
ha. Premine una per cambiare lingua. Se l'app ha solo l'inglese, l'interruttore contiene solo **EN**{.ui}.

Scegliere una lingua nelle Impostazioni, o con il cercatore (<kbd>Ctrl F</kbd>, poi **Lingua: Italiano**, per esempio), la mette
sull'interruttore. Con tre o più lingue l'interruttore ne mostra comunque due; scegli le altre nelle Impostazioni.

Quando premi **Apri la guida**{.ui} in **Aiuto**{.ui}, la guida si apre nella lingua dell'app. Se la guida non ha una pagina in
quella lingua, si apre in inglese.
