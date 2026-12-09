# Quando qualcosa va storto

NanoApp dice che cosa è andato storto con parole semplici, nel punto in cui è successo: sotto un campo, in un avviso in alto in
una schermata, o nella riga sotto un pulsante. Questa pagina elenca le frasi che incontri più spesso e che cosa fare. Nelle
frasi, `%1` sta per un nome o un valore che NanoApp inserisce.

NanoApp non cambia niente quando rifiuta qualcosa. Dove una frase dice "Non è stato modificato nulla", il file o lo strumento è
come era prima.

## Problemi del banco di misura {#bench-problems}

### Strumenti {#bench-instruments}

| NanoApp dice | Che cosa significa e che cosa fare |
|---|---|
| "Scrivi prima un nome." / "Scrivi prima un indirizzo." / "Scegli prima un modello." | Il pannello **Aggiungi strumento**{.ui} lo richiede. Compila il campo. |
| "Un nome può usare lettere, cifre, - e _ (al massimo 40)." | Cambia il nome dello strumento. |
| "Esiste già uno strumento chiamato “%1”. Scegli un altro nome." | I nomi sono unici su un PC. |
| "%1 ha già questo indirizzo." | Quello strumento è già sul banco. |
| "Gli strumenti GPIB e USB non si possono cercare: scrivi l’indirizzo" | Usa **Per indirizzo**{.ui} nel pannello **Aggiungi strumento**{.ui}. |
| "%1: nessun risultato" | La ricerca è finita senza trovare strumenti. Controlla il cavo e l'alimentazione, poi **Cerca di nuovo**{.ui}, oppure scrivi l'indirizzo. |
| **Non raggiungibile**{.ui} | Nessuno risponde all'indirizzo. Segue il motivo. Controlla il cavo, l'alimentazione e l'indirizzo, poi **Riprova**{.ui}. |
| **Non risponde**{.ui} | Lo strumento c'era e ha smesso di rispondere. Controllalo, poi **Riprova**{.ui}. |
| "%1 è simulato: gli strumenti simulati sono disattivati nelle Impostazioni" | Lo strumento è simulato e hai spento **Strumenti simulati**{.ui}. Rimettilo su **Attivo**{.ui}, oppure dai al ruolo un canale vero. |
| "“%1” non c’è più." | Lo strumento è stato rimosso o rinominato nel frattempo. Guarda di nuovo la lista. |
| "Non è stato possibile leggere l’elenco degli strumenti. Una copia è conservata in %1." | Il file che contiene gli strumenti del PC è danneggiato. NanoApp conserva in quella cartella una copia del file danneggiato, così puoi guardarla. Controlla la lista degli strumenti e aggiungi di nuovo quello che manca. |
| "Non è stato possibile leggere il file del banco di misura di questo progetto. Una copia è conservata in %1." | Lo stesso, per i ruoli di un progetto. Controlla i canali e i limiti. |

### Canali e limiti {#bench-limits}

| NanoApp dice | Che cosa significa e che cosa fare |
|---|---|
| "Aspetta che il canale raggiunga il valore." | Il canale sta ancora andando a un valore. Aspetta, oppure premi **Ferma**{.ui}. |
| "Porta prima le uscite a zero." | Non puoi cambiare il canale né togliere un limite mentre l'uscita è lontana da zero. Premi **Tutte le uscite a 0 V**{.ui}. |
| "Sotto il valore attuale del canale (%1)." | La **Tensione massima**{.ui} non può essere più bassa della tensione che il canale ha adesso. Porta prima le uscite a zero. |
| "Oltre il limite di sicurezza (%1)." | Hai chiesto più della **Tensione massima**{.ui}. Chiedi meno, oppure alza il limite. |
| "Serve un numero." / "Serve un numero finito." / "Zero o più." / "Maggiore di zero." / "Al massimo %1 s." | Un campo dei limiti contiene qualcosa che non si può usare. Il **Salto massimo**{.ui} deve essere maggiore di zero, l'**Attesa tra i passi**{.ui} al massimo 60 s. |
| "Quel canale è usato da %1." | Un canale serve un solo ruolo. Scegline un altro, oppure liberalo prima dall'altro ruolo. |
| "Quello strumento non può svolgere questo ruolo." / "Il canale (%1) non esiste." | Scegli un altro canale. |
| "%1 ha già dei limiti." | L'avviso sul lavorare senza limiti è per i ruoli senza limiti. |
| "Leggi prima l’avviso." / "Non ancora: aspetta il conto alla rovescia." | Nella finestra con il titolo "Lavorare senza limiti su gate?" (con il nome del ruolo al posto di `gate`), il pulsante funziona dopo 10 secondi. |
| "Scegli prima un canale per %1." / "%1 non è connesso." / "Imposta prima i limiti di %1." | Il ruolo non è pronto. Fai quello che dice, sul banco. |
| "%1 non ha nulla da impostare." | Quel ruolo non ha una tensione da impostare a mano. |

### Il banco è occupato {#bench-busy}

| NanoApp dice | Che cosa significa e che cosa fare |
|---|---|
| "Le uscite stanno andando a zero. Riprova tra un momento." | Aspetta che le uscite arrivino, poi riprova. |
| "Il banco di misura è in pausa per una misura." / "Una misura è in corso: aspetta che finisca." / "Una misura sta usando %1: aspetta che finisca." | Non puoi cambiare strumenti, canali o limiti durante una misura. Aspetta, oppure ferma la misura. |
| "Il banco di misura non è aperto." | NanoApp sta aprendo o chiudendo il banco. Aspetta un momento. |
| "Non è stato modificato nulla: non è stato possibile scrivere il file (%1)." / "Il sistema ha segnalato un problema: %1. Non è stato modificato nulla." | NanoApp non ha potuto scrivere il file del banco. Guarda il motivo, e lo spazio libero e i permessi della cartella dei dati. |

### Uno strumento non va a zero {#not-at-zero}

Se NanoApp non è riuscito a mettere in sicurezza un canale, lo dice e non lo nasconde. Incontri una di queste frasi:

- "%1 non ha raggiunto lo zero in tempo", "Non è stato possibile portare %1 a zero", "Non è stato possibile portare le uscite a
  zero";
- "NanoApp non ha potuto confermare che questi canali siano a zero: %1. Controlla gli strumenti.";
- "Il banco di misura non si è chiuso bene: controlla gli strumenti." e "Il banco di misura si stava ancora chiudendo. Controlla
  gli strumenti.";
- "Contatto con %1 perso: %2 era a %3 %4. Controlla lo strumento", che dice a quale valore era impostato il canale quando lo
  strumento ha smesso di rispondere.

Un canale che può portare ancora una tensione è segnato **NON in sicurezza**{.ui}, in un avviso in ogni sezione del progetto,
finché non è di nuovo a zero. Guarda lo strumento stesso, spegni la sua uscita se puoi, poi premi **Tutte le uscite a 0 V**{.ui}.
L'avviso sparisce quando i canali sono confermati a zero ("Porta le uscite a zero per toglierlo.").

Quando lasci un progetto con le uscite lontane da zero, il pannello **Alcune uscite non sono a zero**{.ui} le riporta prima a
zero. Se non ci riesce, **Resta**{.ui} torna al banco, **Riprova**{.ui} chiede di nuovo, ed **Esci comunque**{.ui} lascia andare gli
strumenti. Ogni strumento fa allora un ultimo tentativo di andare a zero. Usa **Esci comunque**{.ui} solo dopo aver guardato gli
strumenti.

## Problemi di una misura {#run-problems}

### La misura non parte {#no-start}

La riga sotto **Avvia**{.ui} dice perché, e spesso offre il pulsante che lo risolve. Le frasi sono quelle della
[lista degli esperimenti](experiments.md#choose): nessun canale scelto, uno strumento non connesso, limiti mancanti o incompleti,
un'uscita non a zero, una misura già in corso, un plugin non preparato, oppure "Il banco di misura è occupato". "%1 richiede
questo tipo di strumento: %2 (non %3)" vuol dire che il canale che hai dato a un ruolo appartiene a un altro tipo di strumento;
scegline un altro sul [banco di misura](bench.md#roles).

Altri rifiuti:

| NanoApp dice | Che cosa significa e che cosa fare |
|---|---|
| "Non è stato possibile avviare: una misura è in corso" | Va una misura sola alla volta. Aspetta, oppure fermala. |
| "Il modulo non si può cambiare mentre una misura è in corso" | Aspetta che la misura finisca. Le note restano modificabili. |
| "Questo esperimento non c’è più" / "Quell'esperimento non c'è più: aggiorna" | Il plugin è stato spostato o rimosso. Premi **Aggiorna**{.ui} nella lista degli esperimenti. |
| "Il progetto si sta chiudendo" | Stai lasciando il progetto. |
| "Non è stato possibile avviare: qualcosa è andato storto dentro NanoApp" | Un errore di NanoApp, non del tuo modulo. Riprova; se continua a succedere, copia il messaggio e dillo a chi si occupa di NanoApp. |
| "Non è stato possibile avviare: %1" | Segue il motivo. |
| "Sources 1 lasciato acceso a 0.500 V: azzerarlo dal banco" | Una misura precedente ha lasciato acceso quel canale, e questa misura non lo usa. Premi **Azzera**{.ui} sul banco, poi avvia di nuovo. Una coda aspetta per lo stesso motivo. Vedi [Un canale lasciato acceso](bench.md#kept). |
| "Non è stato possibile preparare il riepilogo: %1" / "Il riepilogo si è fermato con un errore: %1" | Il programma dell'esperimento non è riuscito a scrivere il riepilogo di **Prima di questa misura**{.ui}. Non è partito niente. Segue il motivo; mostralo a chi ha scritto l'esperimento. |
| "Il modulo è cambiato mentre si preparava il riepilogo: ricomincia" | Hai cambiato un valore mentre si preparava il riepilogo. Premi di nuovo **Avvia**{.ui}. |

### Un valore sbagliato nel modulo {#wrong-value}

Il messaggio è sotto il campo. **Avvia**{.ui} resta spento finché ogni campo non è a posto.

- "inserisci un valore", "non è un numero", "un numero intero", "almeno %1", "al massimo %1", "scegli uno della lista": il valore
  non va bene per il campo. Correggilo.
- "%1 non è valido": il controllo dell'esperimento stesso ha rifiutato il valore, e dice perché.
- "scegli un file", "deve essere un file .csv", "più grande di 512 kB", "non si può leggere: %1": il campo del file non può prendere quel file.
  Scegline un altro. "cambiato sul disco: rileggilo" vuol dire che il file è cambiato dopo che l'hai scelto: premi **Rileggi**{.ui}.
- "scegli un canale", "questo canale è già usato", "scegline almeno %1", "scegline al massimo %1": manca un canale della scheda **Canali**{.ui}, o è
  usato due volte, o in una lista ce ne sono troppo pochi o troppi. Vedi [La scheda Canali](experiments.md#roles-card).

### Una serie sbagliata {#wrong-series}

La riga sotto **Valori**{.ui} nella finestra **Aggiungi una serie**{.ui} dice che cosa non va:

- "Scrivi un elenco (0.1, 0.2, 0.5) o un intervallo (0.1:0.5:0.1)";
- "Un intervallo è fatto di tre numeri, da:a:passo, per esempio 0.1:0.5:0.1", "Il passo non può essere zero",
  "Il passo si allontana dalla fine dell’intervallo";
- "Sono %1 misure: troppe per una sola serie": al massimo 200 misure;
- "%1 è sotto il valore minimo, %2" e "%1 è sopra il valore massimo, %2": l'esperimento non lo accetta;
- "%1 non è tra: %2" e "%1 non è un numero intero".

### Una misura che si è fermata da sola {#stopped}

- **Fallita**{.ui}: l'esperimento si è fermato con un errore, oppure uno strumento ha smesso di rispondere. Premi **Dettagli**{.ui}
  sulla misura e leggi prima il messaggio. Vedi [Una misura che fallisce](run.md#failed).
  - Se nomina un limite di sicurezza (per esempio "gate: 30.0 V is beyond the limit of 25.0 V (max_voltage)"; il messaggio
    resta in inglese), l'hai causato tu: l'esperimento ha chiesto più del limite che hai impostato. Alza il limite sul
    [banco di misura](bench.md#limits) se lo strumento lo sopporta, oppure cambia il valore nel modulo, poi misura di nuovo.
  - Se dice che uno strumento ha smesso di rispondere, guarda lo strumento e il cavo, poi misura di nuovo.
  - Solo quando il messaggio indica un file e una riga del codice dell'esperimento si tratta di un errore nel codice: manda il
    messaggio, il file e la riga a chi ha scritto l'esperimento.
- **Interrotta**{.ui}: NanoApp o il computer si sono chiusi mentre la misura andava. Guarda gli strumenti: un'uscita può essere
  rimasta dov'era.
- "Il progetto è stato chiuso e la misura %1 è stata abbandonata.": hai lasciato il progetto con **Esci comunque**{.ui} mentre una
  misura andava.
- "Il programma della misura non si è fermato." con "Strumenti prestati alla misura e non restituiti: %1.": il programma della
  misura non si è fermato quando è stato richiesto. Guarda gli strumenti e portali a zero.

### La coda non va avanti {#queue-waits}

La scheda **Coda**{.ui} dice perché, e non viene scartato niente: vedi [Quando la coda aspetta](run.md#hold). "Non è stato
possibile aggiungere alla coda: si sta lasciando il progetto" e "Non si può modificare durante una misura: il modulo è bloccato"
riguardano il momento: aspetta, poi riprova. "La voce non si è potuta rimettere nella coda ed è andata persa" vuol dire che hai
tolto una voce per modificarla e non si è potuta rimettere; aggiungila di nuovo.

### Salvare, esportare e spostare le misure {#saving}

| NanoApp dice | Che cosa significa e che cosa fare |
|---|---|
| "I dati della misura non si possono leggere." | Il file della misura è danneggiato. La cartella c'è ancora: aprila con **Mostra nel gestore file**{.ui}. |
| "La misura è stata scritta da un'altra versione di sviluppo di NanoApp." | Questa versione non la legge. Aprila con la versione che l'ha scritta; la sua cartella resta com'è. |
| "Nella cartella non si può scrivere." | Controlla i permessi e lo spazio libero della cartella dei dati. |
| "La misura non è più nell’elenco." | È stata spostata o rimossa fuori da NanoApp. Ora la lista è aggiornata. |
| "Una misura è in corso: non si può modificare finché non termina." | Aspetta che la misura finisca. |
| "Nome e Campione sono una sola riga di al massimo 80 caratteri." | Accorciali. |
| "La misura è già in quel progetto." / "Questo progetto non offre l’esperimento di quella misura." / "Quel progetto non esiste più." | Scegli un altro progetto in **Sposta in un progetto…**{.ui}. |
| "Questo sistema non ha un cestino dove spostarlo (%1), quindi non è stato rimosso nulla. NanoApp non elimina mai in modo definitivo." | Il tuo sistema non ha un cestino. Rimuovi la cartella tu nel gestore file, se vuoi che sparisca. |

## Problemi dei plugin {#plugin-problems}

### Nessun esperimento, o nessun modello di strumento, nella lista {#no-plugin}

Gli esperimenti e i modelli di strumento arrivano nei plugin. Se la lista degli esperimenti dice **Nessun esperimento installato**{.ui},
o il banco dice **Nessun modello di strumento tra cui scegliere**{.ui}, NanoApp non ha trovato nessun plugin. Entrambe le schermate
dicono in quale cartella cerca: metti lì la cartella del plugin e premi **Aggiorna**{.ui}. **Apri la cartella**{.ui} mostra la
cartella nel gestore file. Le cartelle sono elencate anche sotto **I plugin si cercano in**{.ui}. Se non esiste ancora nessuna
cartella, NanoApp lo dice ("La cartella dei plugin non esiste ancora"): creala.

Anche il source meter simulato è un plugin, e compare solo quando **Strumenti simulati**{.ui} è **Attivo**{.ui} nelle
[Impostazioni](settings.md#settings). Se il banco non ha ancora nessun modello con l'interruttore acceso, NanoApp non ha trovato
nessuna cartella dei plugin, oppure il plugin è nascosto o non è pronto: guarda **Impostazioni**{.ui}, **Plugin**{.ui} (vedi [I plugin nelle Impostazioni](plugins.md)).

### Un plugin che non si può aprire {#damaged}

Una scheda con l'etichetta **Non si può aprire**{.ui} appartiene a un plugin danneggiato, o che non dichiara un esperimento
(**Non elencato come esperimento**{.ui}). Premi **Dettagli**{.ui} (oppure <kbd>D</kbd>) per leggere perché. Questo riguarda chi ha
scritto il plugin; vedi [Scrivere un plugin](../write/index.md).

### Un plugin che non si può preparare {#not-prepared}

La prima volta, NanoApp costruisce l'ambiente del plugin (**Prepara**{.ui}). Se non ci riesce, la scheda dice perché:

| NanoApp dice | Che cosa fare |
|---|---|
| "Il plugin non si può preparare: uv non è installato" | Installa `uv`, poi premi di nuovo **Prepara**{.ui}. |
| "Il plugin non si può preparare: il suo lock file non è aggiornato" | L'autore del plugin deve aggiornare il suo lock file (`uv lock` nella cartella del plugin). |
| "Il plugin non si può preparare: non ha un lock file" | Lo stesso: al plugin manca il lock file. |
| "Non è stato possibile preparare il plugin: %1" | Segue il motivo: leggilo. |

## Altri problemi {#other-problems}

| NanoApp dice | Che cosa significa e che cosa fare |
|---|---|
| "NanoApp non può usare la cartella dei dati. Scegli un’altra cartella nelle Impostazioni o cambia i permessi della cartella." | NanoApp non può scrivere dove conserva il tuo lavoro. Vedi [La cartella dei dati](settings.md#data-folder). |
| "NanoApp non può scrivere lì (%1)." | La cartella che hai scelto è di sola lettura. Scegline un'altra. |
| "Il file delle impostazioni %1 non si può leggere, quindi la scelta non è stata salvata. Ripara o rimuovi quel file." | Il tuo file delle impostazioni è danneggiato. |
| "Non è stato possibile leggere il file delle impostazioni, quindi NanoApp è partito con le impostazioni predefinite. Una copia del file è conservata in %1." | Lo stesso: le tue scelte sono state azzerate, e il vecchio file è conservato per te. |
| "“%1” esiste già qui. Scegli un altro nome." | Esiste già un utente o un progetto con quel nome. |
| "Questo progetto è aperto. Esci prima dal progetto, poi rinominalo." / "Una misura sta scrivendo in questo progetto. Aspetta che finisca, poi rinominalo." | Rinomina un progetto solo quando è chiuso e nessuna misura va. |
| "Un nome non può contenere una barra o una barra rovesciata." | Scegli un altro nome. |
| "Il numero di misure è cambiato mentre decidevi (ora %1). Non è stato rimosso nulla: controlla di nuovo e conferma ancora." | Nel frattempo una misura è stata fatta o rimossa. Guarda la lista e conferma di nuovo. |
| "Si è verificato un errore: %1" / "Si è verificato un errore. Non è stato modificato nulla." | Un errore dentro NanoApp. Riprova; se si ripete, dì a chi si occupa di NanoApp che cosa hai fatto e che cosa dice il messaggio. |
