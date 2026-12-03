# Impostazioni e lingue

## Impostazioni {#settings}

Premi **Impostazioni**{.ui} nella barra laterale, oppure premi <kbd>Ctrl ,</kbd>. Un pannello si apre sopra la finestra. Una scelta
vale subito; non c'è niente da salvare. Premi **Chiudi**{.ui} (oppure <kbd>Esc</kbd>) quando hai finito. Premere <kbd>F1</kbd> su
questo pannello apre la guida a questa pagina.

![Il pannello Impostazioni](../assets/pictures/settings.png)

| Impostazione | Che cosa fa |
|---|---|
| **Lingua**{.ui} | La lingua dell'app. Vedi [Lingue](#languages). |
| **Aspetto**{.ui} | **Sistema**{.ui} segue il tuo computer; **Chiaro**{.ui} e **Scuro**{.ui} restano come li scegli. Conservato per ogni utente. |
| **Carattere**{.ui} | **Inter**{.ui} è il carattere che arriva con NanoApp e ha lo stesso aspetto su ogni computer. **Sistema**{.ui} usa quello del tuo computer. |
| **Strumenti simulati**{.ui} | **Attivo**{.ui} ti lascia aggiungere il source meter simulato, per allenarti e per provare un esperimento prima di toccare un campione. Tutto quello che fai con lui porta l'etichetta **Simulato**{.ui}. **Disattivo**{.ui} lo nasconde. |
| **Dopo ogni misura scrivi anche**{.ui} | Due interruttori, **CSV**{.ui} e **PNG**{.ui}, entrambi accesi per un utente nuovo. Quando sono accesi, NanoApp scrive quel file da solo ogni volta che una misura finisce, nella cartella `exports` della misura. Conservato per ogni utente. |
| **Coda**{.ui} | **Avvisami quando la coda si mette in attesa o finisce**{.ui}, acceso all’inizio. Manda una notifica quando la coda aspetta o finisce (vedi [Quando non sei davanti alla finestra](run.md#queue-tells)). Spento, il titolo della finestra e la barra delle applicazioni cambiano lo stesso. |
| **Cartella dei dati**{.ui} | Dove NanoApp conserva tutto quello che fai. Vedi [La cartella dei dati](#data-folder). |

L'interruttore con il sole e la luna in fondo alla barra laterale è una scorciatoia per **Chiaro**{.ui} e **Scuro**{.ui}. Anche
il cercatore (<kbd>Ctrl K</kbd>) ha i comandi per tutti e tre gli aspetti.

**Strumenti simulati** appartiene al computer, non a un utente né a un progetto. Cambiarlo riapre il banco di un progetto aperto.
Se uno strumento è lontano da zero volt, NanoApp lo porta prima a zero.

### La cartella dei dati {#data-folder}

**Cartella dei dati**{.ui} mostra il percorso. NanoApp conserva lì i tuoi utenti, i progetti e le misure. Per impostazione
predefinita è una cartella nella tua area utente; la pagina mostra dove.

Dentro c'è questa struttura: `<cartella dei dati>/<utente>/<progetto>/<cartella della misura>/`, e ogni cartella di misura ha una
cartella `exports` per i file che esporti.

- **Mostra cartella**{.ui} la apre nel gestore file.
- **Cambia…**{.ui} apre una finestra per scegliere un'altra cartella, **Scegli la cartella dei dati**{.ui}. NanoApp deve avere il
  permesso di scrivere lì.
- **Predefinita**{.ui} torna alla cartella solita. È spento quando la stai già usando.

Una cartella nuova parte con i suoi utenti e i suoi progetti. NanoApp non copia né sposta quello che c'è in quella vecchia, che
resta dov'era; sceglila di nuovo per vederla. Se cambi cartella mentre un progetto è aperto, il banco si chiude prima, e NanoApp
porta le uscite a zero.

Se la cartella non si può usare, un avviso nella schermata iniziale lo dice e offre **Impostazioni**{.ui}; non puoi creare utenti
né progetti finché non scegli una cartella in cui si può scrivere. Vedi [Quando qualcosa va storto](problems.md#bench-problems).

## Lingue {#languages}

NanoApp parla inglese e italiano, e anche questa guida. **Lingua**{.ui} nelle [Impostazioni](#settings) è un elenco a discesa di
tutte le lingue che l'app ha, ciascuna scritta con il suo nome. Scegline una e tutta la finestra cambia subito. La scelta è
conservata per l'utente che l'ha fatta, quindi ogni utente può avere una lingua sua.

Anche la barra laterale ha un interruttore **Lingua**{.ui}, in fondo. Contiene due lingue: **EN**{.ui} e l'ultima altra lingua che
hai scelto. Prima che tu ne abbia scelta una contiene **IT**{.ui} oppure, se non c'è l'italiano, la prima altra lingua che l'app
ha. Premine una per cambiare lingua. Se l'app ha solo l'inglese, l'interruttore contiene solo **EN**{.ui}.

Scegliere una lingua nelle Impostazioni, o con il cercatore (<kbd>Ctrl K</kbd>, poi **Lingua: Italiano**, per esempio), la mette
sull'interruttore. Con tre o più lingue l'interruttore ne mostra comunque due; scegli le altre nelle Impostazioni.

Quando premi **Apri la guida**{.ui} in **Aiuto**{.ui}, la guida si apre nella lingua dell'app. Se la guida non ha una pagina in
quella lingua, si apre in inglese.
