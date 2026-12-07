# Tasti

In NanoApp tutto si può fare con il mouse, e quasi tutto anche con la tastiera. La riga di stato in basso nella finestra mostra
sempre i tasti che funzionano nella schermata in cui ti trovi. Premi <kbd>F1</kbd> per vedere la stessa lista in **Aiuto**{.ui}.

Su macOS il tasto <kbd>Ctrl</kbd> è il tasto Comando, e NanoApp lo mostra come <kbd>⌘</kbd>. Questa pagina scrive <kbd>Ctrl</kbd>.
Quando l'app è in italiano scrive i tasti come li trovi sulla tastiera: <kbd>Canc</kbd> per il tasto che in inglese si chiama
Del, e <kbd>Spazio</kbd> per la barra spaziatrice.

## Dappertutto {#everywhere}

| Tasti | Che cosa fanno |
|---|---|
| <kbd>Ctrl K</kbd> | Apre il cercatore: scrivi per trovare un utente, un progetto, una misura o un comando. <kbd>↑</kbd> <kbd>↓</kbd> scelgono, <kbd>↵</kbd> va, <kbd>Esc</kbd> chiude. |
| <kbd>Ctrl ,</kbd> | Apre le **Impostazioni**{.ui}. |
| <kbd>F1</kbd> | Apre **Aiuto**{.ui}, con i tasti della schermata in cui ti trovi. |
| <kbd>Esc</kbd> | Chiude la finestra o il pannello aperto; altrimenti torna indietro di un passo. |
| <kbd>Tab</kbd> | Passa al campo o al pulsante successivo. |
| <kbd>Ctrl .</kbd> | Ferma la misura, quando in alto nella finestra c'è la barra che mostra l'esperimento in corso. |

Se nessun campo ha il cursore e nessuna finestra è aperta, scrivere una lettera o una cifra apre il cercatore con quel carattere
già dentro. Dentro un progetto, le cifre <kbd>1</kbd>, <kbd>2</kbd> e <kbd>3</kbd> sono l'eccezione (vedi sotto), e lo sono anche
le lettere che una schermata usa come tasti, come <kbd>/</kbd>, <kbd>A</kbd> e <kbd>D</kbd> qui sotto.

Dentro un progetto, questi funzionano in ogni sezione:

| Tasti | Che cosa fanno |
|---|---|
| <kbd>1</kbd> <kbd>2</kbd> <kbd>3</kbd> | Vanno a **Banco di misura**{.ui}, **Esperimenti**{.ui} o **Misure**{.ui}. |
| <kbd>Ctrl 1</kbd> <kbd>Ctrl 2</kbd> <kbd>Ctrl 3</kbd> | Lo stesso, e funzionano anche mentre scrivi in un campo, dove una cifra semplice verrebbe scritta. |
| <kbd>Esc</kbd> oppure <kbd>Alt ←</kbd> | Tornano indietro di un livello: dalla pagina di un esperimento alla lista degli esperimenti, da una misura aperta alla lista delle misure; dal Banco di misura e dalle liste, alla Panoramica; dalla Panoramica, fuori dal progetto. |
| <kbd>Ctrl I</kbd> | Aggiunge uno strumento. |

L'ultima riga della barra laterale fa come <kbd>Esc</kbd> da una sezione: dice **Panoramica**{.ui} e porta alla Panoramica. Sulla
Panoramica dice **Tutti i progetti**{.ui} e lascia subito il progetto.

## Schermata per schermata {#by-screen}

### Chi sta misurando {#keys-users}

| Tasti | Che cosa fanno |
|---|---|
| <kbd>←</kbd> <kbd>→</kbd> <kbd>↑</kbd> <kbd>↓</kbd> | Si spostano tra le schede. |
| <kbd>↵</kbd> <kbd>Spazio</kbd> | Sceglie l'utente. |
| <kbd>Ctrl U</kbd> | Nuovo utente. |
| <kbd>Canc</kbd> | Sposta l'utente nel cestino. NanoApp chiede prima conferma. |

### I progetti {#keys-start}

| Tasti | Che cosa fanno |
|---|---|
| <kbd>Ctrl U</kbd> | Nuovo utente. |
| <kbd>Ctrl N</kbd> | Nuovo progetto. |
| <kbd>←</kbd> <kbd>→</kbd> <kbd>↑</kbd> <kbd>↓</kbd> | Si spostano tra le schede. |
| <kbd>↵</kbd> | Apre il progetto. Su un utente nella barra laterale, mostra i suoi progetti. |
| <kbd>/</kbd> | Va a **Cerca un progetto**{.ui}. |
| <kbd>Esc</kbd> | Toglie il filtro; senza filtro, cambia utente (torna a **Chi sta misurando?**{.ui}). |
| <kbd>F2</kbd> | Rinomina il progetto (non deve essere aperto). |
| <kbd>Canc</kbd> | Sposta nel cestino il progetto, o l'utente nella barra laterale. NanoApp chiede prima conferma. |

### La panoramica {#keys-overview}

| Tasti | Che cosa fanno |
|---|---|
| <kbd>←</kbd> <kbd>→</kbd> | Si spostano tra le schede (<kbd>↑</kbd> <kbd>↓</kbd> quando sono in colonna in una finestra stretta). |
| <kbd>↵</kbd> | Il passo successivo, per esempio **Esegui di nuovo Transfer curve**. |
| <kbd>1</kbd> <kbd>2</kbd> <kbd>3</kbd> | Vanno a **Banco di misura**{.ui}, **Esperimenti**{.ui} o **Misure**{.ui}. |
| <kbd>Esc</kbd> | Lascia il progetto, torna ai suoi progetti. |

### Il banco di misura {#keys-bench}

| Tasti | Che cosa fanno |
|---|---|
| <kbd>Ctrl I</kbd> | Aggiunge uno strumento. |
| <kbd>←</kbd> <kbd>→</kbd> <kbd>↑</kbd> <kbd>↓</kbd> | Si spostano tra le schede degli strumenti. |
| <kbd>↵</kbd> | Sul posto vuoto, aggiunge uno strumento. Su uno strumento che risponde, il suo menu. Su uno che non risponde, lo connette. |
| <kbd>Canc</kbd> | Rimuove lo strumento da questo PC. |
| <kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd> | Su un canale nella lista di un ruolo, lo spostano in su o in giù. |
| <kbd>Tab</kbd> | Campo successivo, nelle schede dei ruoli e nei pannelli. |
| <kbd>↵</kbd> | In un campo, salva il valore. Su un pulsante, lo preme. |
| <kbd>Esc</kbd> | Ferma un canale che sta andando a un valore. Altrimenti chiude il pannello, o va alla Panoramica. |

Nel pannello **Aggiungi strumento**{.ui}, <kbd>↑</kbd> <kbd>↓</kbd> scorrono la lista, <kbd>↵</kbd> sceglie ed <kbd>Esc</kbd> chiude.
Nella lista dei canali di un ruolo è lo stesso.

### Gli esperimenti {#keys-experiments}

| Tasti | Che cosa fanno |
|---|---|
| <kbd>↑</kbd> <kbd>↓</kbd> | Si spostano tra le schede. |
| <kbd>↵</kbd> | Apre l'esperimento, o prepara il suo plugin la prima volta. |
| <kbd>D</kbd> | I dettagli di un plugin che non si può aprire. |

### Una misura {#keys-run}

| Tasti | Che cosa fanno |
|---|---|
| <kbd>Ctrl ↵</kbd> | Avvia. |
| <kbd>Ctrl Shift ↵</kbd> | Aggiunge il modulo alla coda. |
| <kbd>Spazio</kbd> | Pausa, o riprendi. Solo quando nessun campo di testo ha il cursore. |
| <kbd>Ctrl .</kbd> | Ferma. |
| <kbd>Ctrl E</kbd> | Dopo una misura, la esporta. |
| <kbd>Esc</kbd> | Torna alla lista degli esperimenti. |
| <kbd>Alt 1</kbd> fino a <kbd>Alt 9</kbd> | Mostrano dal primo al nono grafico, quando l'esperimento ne ha più di uno. |
| <kbd>←</kbd> <kbd>→</kbd> | Sul grafico, leggono il punto precedente o successivo. <kbd>Home</kbd> e <kbd>End</kbd> vanno al primo e all'ultimo. |
| <kbd>L</kbd> | Sul grafico, scala logaritmica. |
| <kbd>Shift L</kbd> | Su un grafico che lo offre, asse orizzontale logaritmico. |
| <kbd>↑</kbd> <kbd>↓</kbd> | Su un grafico con più curve, spostano la lettura alla curva precedente o successiva. |
| <kbd>←</kbd> <kbd>→</kbd> <kbd>↑</kbd> <kbd>↓</kbd> | Su una mappa, spostano la lettura di cella in cella. <kbd>Home</kbd> e <kbd>End</kbd> vanno alla prima e all'ultima colonna, <kbd>Esc</kbd> la lascia. |
| <kbd>Spazio</kbd> <kbd>↵</kbd> | Sulla legenda, nascondono o mostrano la curva (<kbd>↑</kbd> <kbd>↓</kbd> la scelgono). |
| <kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd> | Nella coda, spostano la voce. <kbd>Canc</kbd> la toglie, <kbd>↵</kbd> la riporta nel modulo. |
| <kbd>H</kbd> | Su una voce della coda, attendi prima di essa: mette un punto di attesa subito sopra, o lo toglie. |
| <kbd>Ctrl H</kbd> | Mentre una coda va, **Attendi dopo questa misura**{.ui}; quando è impostata, **Annulla**{.ui}. |
| <kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd> <kbd>Canc</kbd> | Su un punto di attesa, lo spostano in su o in giù, o lo tolgono. |
| <kbd>Ctrl ↵</kbd> | In **Note**{.ui}, le salva e avvia. |
| <kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd> <kbd>Canc</kbd> | Su un blocco canale di una lista nel modulo, lo spostano in su o in giù, o lo tolgono. |
| <kbd>Ctrl ↵</kbd> | In **Prima di questa misura**{.ui}, avvia la misura. <kbd>↵</kbd> da solo no; <kbd>Esc</kbd> annulla. |
| <kbd>End</kbd> | Nel registro, va all'ultima riga. <kbd>Ctrl C</kbd> copia le righe selezionate, <kbd>Ctrl A</kbd> le seleziona tutte. |

### Le misure {#keys-runs}

| Tasti | Che cosa fanno |
|---|---|
| <kbd>↑</kbd> <kbd>↓</kbd> | Si spostano tra le righe. Con <kbd>Shift</kbd>, ne selezionano più di una. |
| <kbd>↵</kbd> | Apre la misura. |
| <kbd>/</kbd> | Va a **Filtra le misure**{.ui}. |
| <kbd>A</kbd> | Passa da **Questo progetto**{.ui} a **Tutti i progetti**{.ui}. Solo quando nessun campo di testo ha il cursore. |
| <kbd>Ctrl A</kbd> | Seleziona tutte le righe. |
| <kbd>Shift A</kbd> | Analizza le misure selezionate (o la riga su cui sei), o la misura aperta: **Analizza…**{.ui}. Vedi [Confrontare e analizzare le misure](analyse.md#analyse). |
| <kbd>C</kbd> | Confronta le misure selezionate, quando sono due o più. <kbd>Esc</kbd> torna alla lista. Vedi [Confrontare](analyse.md#compare). |
| <kbd>F2</kbd> | Modifica i dettagli della misura. |
| <kbd>Canc</kbd> | Sposta nel cestino la misura, o le misure selezionate. NanoApp chiede prima conferma. |
| <kbd>Ctrl E</kbd> | In una misura aperta, la esporta. |
| <kbd>Esc</kbd> | In una misura aperta, torna alla lista (**Tutte le misure**{.ui}). |
