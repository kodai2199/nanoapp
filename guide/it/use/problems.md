# Quando qualcosa va storto

!!! abstract "In breve"
    NanoApp dice che cosa è andato storto con parole semplici, nel punto in cui è successo: sotto un campo, in un avviso, nella riga
    sotto un pulsante. Quando rifiuta qualcosa non cambia nulla. Si cerca il sintomo qui sotto; le frasi esatte sono nei blocchi
    **Dettagli** (`%1` è un nome o un valore che NanoApp inserisce).

- [Il banco non è pronto](#bench-problems): uno strumento manca, un canale o un limite è rifiutato, le uscite non sono a zero.
- [Una misura non parte o è fallita](#run-problems): un rifiuto, un valore sbagliato, una serie, una misura fermata, la coda, il salvataggio.
- [Un plugin non compare o non funziona](#plugin-problems): nessun esperimento nella lista, un plugin che non si apre o non si prepara.
- [Un aggiornamento è fallito](#update-problems).
- [Altri problemi](#other-problems): la cartella dei dati, il file delle impostazioni, i nomi.

## Il banco non è pronto {#bench-problems}

### Uno strumento manca o non risponde {#bench-instruments}

Nessun risultato, **Non raggiungibile**{.ui} e **Non risponde**{.ui} chiedono gli stessi controlli: cavo, alimentazione, indirizzo.
Poi **Cerca di nuovo**{.ui} (**Per indirizzo**{.ui} per GPIB e USB), oppure **Riprova**{.ui} sulla scheda. Uno strumento simulato
manca quando **Strumenti simulati**{.ui} è spento nelle [Impostazioni](settings.md#general). Un elenco o un file del banco
danneggiato viene conservato come copia nella cartella che il messaggio indica.

??? note "Dettagli: i messaggi esatti"
    | NanoApp dice | Causa e rimedio |
    |---|---|
    | "Scrivere prima un nome." / "Scrivere prima un indirizzo." / "Scegliere prima un modello." | Il pannello **Aggiungi strumento**{.ui} lo richiede. Compilare il campo. |
    | "Un nome può usare lettere, cifre, - e _ (al massimo 40)." | Cambiare il nome. |
    | "Esiste già uno strumento chiamato “%1”. Scegliere un altro nome." | I nomi sono unici su un PC. |
    | "%1 ha già questo indirizzo." | Quello strumento è già sul banco. |
    | "Gli strumenti GPIB e USB non si possono cercare: scrivere l’indirizzo" | Usare **Per indirizzo**{.ui}. |
    | "%1: nessun risultato" | La ricerca non ha trovato strumenti. Controllare cavo e alimentazione, poi **Cerca di nuovo**{.ui}, oppure scrivere l'indirizzo. |
    | **Non raggiungibile**{.ui} | Nessuno risponde all'indirizzo; segue il motivo. Controllare cavo, alimentazione e indirizzo, poi **Riprova**{.ui}. |
    | **Non risponde**{.ui} | Lo strumento c'era e ha smesso di rispondere. Controllarlo, poi **Riprova**{.ui}. |
    | "%1 è simulato: gli strumenti simulati sono disattivati nelle Impostazioni" | Riportare **Strumenti simulati**{.ui} su **Attivo**{.ui}, oppure dare al ruolo un canale vero. |
    | "“%1” non c’è più." | Lo strumento è stato rimosso o rinominato nel frattempo. Guardare di nuovo la lista. |
    | "Non è stato possibile leggere l’elenco degli strumenti. Una copia è conservata in %1." | Il file degli strumenti del PC è danneggiato; la copia è in quella cartella. Controllare la lista e aggiungere di nuovo ciò che manca. |
    | "Non è stato possibile leggere il file del banco di misura di questo progetto. Una copia è conservata in %1." | Lo stesso, per i ruoli di un progetto. Controllare canali e limiti. |
    | "Non è stato possibile aprire il banco di misura: %1" | Segue il motivo; controllare gli strumenti e la cartella dei dati. |

### Un canale o un limite è rifiutato {#bench-limits}

Un canale serve un solo ruolo, e un limite si cambia solo con l'uscita a zero. Un numero inutilizzabile è rifiutato sotto il suo
campo; il **Salto massimo**{.ui} deve essere maggiore di zero e l'**Attesa tra i passi**{.ui} al massimo 60 s. Un ruolo senza canale,
senza connessione o senza limiti non è pronto: si fa ciò che la riga dice, sul banco. Vedi [Impostare i limiti di sicurezza](bench.md#limits).

??? note "Dettagli: i messaggi esatti"
    | NanoApp dice | Causa e rimedio |
    |---|---|
    | "Attendere che il canale raggiunga il valore." | Il canale sta ancora andando a un valore. Attendere, oppure premere **Ferma**{.ui}. |
    | "Portare prima le uscite a zero." | Con l'uscita lontana da zero non si cambia il canale né si toglie un limite. Premere **Tutte le uscite a 0 V**{.ui}. |
    | "Sotto il valore attuale del canale (%1)." | La **Tensione massima**{.ui} non può essere più bassa della tensione del canale. Portare prima le uscite a zero. |
    | "Oltre il limite di sicurezza (%1)." | Il valore supera la **Tensione massima**{.ui}. Chiedere meno, oppure alzare il limite. |
    | "Serve un numero." / "Serve un numero finito." / "Zero o più." / "Maggiore di zero." / "Al massimo %1 s." | Il campo contiene qualcosa di inutilizzabile. |
    | "Quel canale è usato da %1." | Scegliere un altro canale, oppure liberarlo dall'altro ruolo. |
    | "Quello strumento non può svolgere questo ruolo." / "Il canale (%1) non esiste." | Scegliere un altro canale. |
    | "%1 ha già dei limiti." | L'avviso sul lavorare senza limiti è solo per i ruoli senza limiti. |
    | "Leggere prima l’avviso." / "Non ancora: attendere il conto alla rovescia." | In "Lavorare senza limiti su gate?" (con il nome del ruolo al posto di `gate`) il pulsante funziona al termine del conto alla rovescia ("Disponibile tra 7 s"). |
    | "Scegliere prima un canale per %1." / "%1 non è connesso." / "Impostare prima i limiti di %1." | Il ruolo non è pronto. |
    | "%1 non ha nulla da impostare." | Quel ruolo non ha una tensione da impostare a mano. |
    | "Gli esperimenti non concordano su quanti canali prende %1 (da %2 a %3). Cambiare uno dei due." | Due esperimenti del progetto danno al ruolo elenchi di lunghezza diversa. |
    | "%1 è un canale in un esperimento e un elenco in un altro. Cambiare uno dei due." | Stesso ruolo, due forme: cambiare uno degli esperimenti. |

### Il banco è occupato {#bench-busy}

Strumenti, canali e limiti non cambiano mentre le uscite vanno a zero o una misura usa il banco: attendere la fine, oppure fermare
la misura. Se il file del banco non si può scrivere, controllare lo spazio libero e i permessi della cartella dei dati.

??? note "Dettagli: i messaggi esatti"
    | NanoApp dice | Causa e rimedio |
    |---|---|
    | "Le uscite stanno andando a zero. Riprovare tra un momento." | Attendere che le uscite arrivino. |
    | "Il banco di misura è in pausa per una misura." / "Una misura è in corso: attendere che finisca." / "Una misura sta usando %1: attendere che finisca." | Attendere, oppure fermare la misura. |
    | "Il banco di misura non è aperto." | NanoApp sta aprendo o chiudendo il banco. Attendere un momento. |
    | "Non è stato modificato nulla: non è stato possibile scrivere il file (%1)." / "Il sistema ha segnalato un problema: %1. Non è stato modificato nulla." | NanoApp non ha potuto scrivere il file del banco. Guardare il motivo, lo spazio libero e i permessi della cartella dei dati. |

### Un’uscita non è a zero {#not-at-zero}

Un canale che può portare ancora una tensione è segnato **NON in sicurezza**{.ui}, in un avviso in ogni sezione del progetto.
Guardare lo strumento, spegnerne l'uscita se si può, poi premere **Tutte le uscite a 0 V**{.ui}; l'avviso sparisce quando i canali
sono confermati a zero. Lasciando un progetto con le uscite lontane da zero si apre **Alcune uscite non sono a zero**{.ui}:
**Resta**{.ui} torna al banco, **Riprova**{.ui} chiede di nuovo, **Esci comunque**{.ui} lascia andare gli strumenti dopo un ultimo
tentativo di andare a zero. Vedi [Portare le uscite a zero](bench.md#zero).

??? note "Dettagli: i messaggi esatti"
    - "%1 non ha raggiunto lo zero in tempo", "Non è stato possibile portare %1 a zero", "Non è stato possibile portare le uscite a zero";
    - "NanoApp non ha potuto confermare che questi canali siano a zero: %1. Controllare gli strumenti.";
    - "Il banco di misura non si è chiuso bene: controllare gli strumenti." e "Il banco di misura si stava ancora chiudendo. Controllare gli strumenti.";
    - "Contatto con %1 perso: %2 era a %3 %4. Controllare lo strumento": il valore a cui era impostato il canale quando lo strumento ha smesso di rispondere;
    - "Portare le uscite a zero per toglierlo.": sotto l'avviso.

## Una misura non parte o è fallita {#run-problems}

### La misura non parte {#no-start}

La riga sotto **Avvia**{.ui} dice perché e spesso offre il pulsante che risolve. Le sue frasi sono quelle della
[lista degli esperimenti](experiments.md#choose): nessun canale, uno strumento non connesso, limiti mancanti o incompleti, un'uscita
non a zero, una misura già in corso, un plugin non preparato, il banco occupato. Un canale lasciato dalla misura precedente si
azzera prima dal banco; la coda aspetta per lo stesso motivo (vedi [Un canale lasciato acceso](bench.md#kept)).

??? note "Dettagli: gli altri rifiuti"
    | NanoApp dice | Causa e rimedio |
    |---|---|
    | "%1 richiede questo tipo di strumento: %2 (non %3)" | Il canale dato a un ruolo appartiene a un altro tipo di strumento; sceglierne un altro sul [banco di misura](bench.md#roles). |
    | "Non è stato possibile avviare: una misura è in corso" | Va una misura sola alla volta. Attendere, oppure fermarla. |
    | "Il modulo non si può cambiare mentre una misura è in corso" | Attendere la fine. Le note restano modificabili. |
    | "Questo esperimento non c’è più" / "Quell'esperimento non c'è più: aggiornare" | Il plugin è stato spostato o rimosso. **Aggiorna**{.ui} nella lista degli esperimenti. |
    | "Il progetto si sta chiudendo" | Il progetto sta per essere lasciato. |
    | "Non è stato possibile avviare: qualcosa è andato storto dentro NanoApp" | Un errore di NanoApp, non del modulo. Riprovare; se si ripete, copiare il messaggio per chi si occupa di NanoApp. |
    | "Non è stato possibile avviare: %1" | Segue il motivo. |
    | "Sources 1 lasciato acceso a 0.500 V: azzerarlo dal banco" | Una misura precedente ha lasciato acceso il canale e questa non lo usa. **Azzera**{.ui} sul banco, poi avviare di nuovo. |
    | "Non è stato possibile preparare il riepilogo: %1" / "Il riepilogo si è fermato con un errore: %1" | Il programma dell'esperimento non è riuscito a scrivere il riepilogo di **Prima di questa misura**{.ui}; non è partito nulla. Mostrare il motivo a chi ha scritto l'esperimento. |
    | "Il modulo è cambiato mentre si preparava il riepilogo: ricominciare" | Premere di nuovo **Avvia**{.ui}. |

### Un valore del modulo è sbagliato {#wrong-value}

Il messaggio è sotto il campo, e **Avvia**{.ui} resta spento finché ogni campo non è a posto. Si corregge il valore, si sceglie un
altro file, o si riempie il canale che manca alla scheda **Canali**{.ui} (vedi [La scheda Canali](experiments.md#roles-card)).

??? note "Dettagli: i messaggi esatti"
    - "inserire un valore", "non è un numero", "un numero intero", "almeno %1", "al massimo %1", "scegliere uno della lista": il valore
      non va bene per il campo.
    - "%1 non è valido": il controllo dell'esperimento ha rifiutato il valore, e dice perché.
    - "scegliere un file", "deve essere un file .csv", "più grande di 512 kB", "non si può leggere: %1": il campo del file non può prendere
      quel file (tipo e dimensione sono esempi: dipendono dal campo). "cambiato sul disco: rileggerlo": il file è cambiato dopo la scelta;
      premere **Rileggi**{.ui}.
    - "scegliere un canale", "questo canale è già usato", "sceglierne almeno %1", "sceglierne al massimo %1": un canale manca o è usato due
      volte, oppure un elenco ne ha troppo pochi o troppi.

### Una serie è sbagliata {#wrong-series}

La riga sotto **Valori**{.ui} in **Aggiungi una serie**{.ui} dice che cosa non va: un elenco si scrive `0.1, 0.2, 0.5` (con il punto
decimale) e un intervallo `0.1:0.5:0.1` (da:a:passo). Una serie fa al massimo 200 misure.

??? note "Dettagli: i messaggi esatti"
    - "Scrivere un elenco (0.1, 0.2, 0.5) o un intervallo (0.1:0.5:0.1)";
    - "Un intervallo è fatto di tre numeri, da:a:passo, per esempio 0.1:0.5:0.1", "Il passo non può essere zero",
      "Il passo si allontana dalla fine dell’intervallo";
    - "Sono %1 misure: troppe per una sola serie";
    - "%1 è sotto il valore minimo, %2" e "%1 è sopra il valore massimo, %2": l'esperimento non lo accetta;
    - "%1 non è tra: %2" e "%1 non è un numero intero".

### Una misura si è fermata da sola {#stopped}

Premere **Dettagli**{.ui} sulla misura e leggere prima il messaggio (vedi [Una misura che fallisce](run.md#failed)).

- **Fallita**{.ui}, con un limite di sicurezza nominato: l'esperimento ha chiesto più del limite. Alzare il limite sul
  [banco di misura](bench.md#limits) se lo strumento lo sopporta, oppure cambiare il valore nel modulo.
- **Fallita**{.ui}, con uno strumento che ha smesso di rispondere: controllare lo strumento e il cavo.
- **Fallita**{.ui}, con un file e una riga del codice dell'esperimento: è un errore nel codice; messaggio, file e riga vanno al suo autore.
- **Interrotta**{.ui}: NanoApp o il computer si sono chiusi durante la misura. Guardare gli strumenti: un'uscita può essere rimasta dov'era.

??? note "Dettagli: i messaggi esatti"
    - "gate: 30.0 V is beyond the limit of 25.0 V (max_voltage)": un limite di sicurezza, come esempio (il messaggio resta in inglese).
    - "Il progetto è stato chiuso e la misura %1 è stata abbandonata.": il progetto è stato lasciato con **Esci comunque**{.ui} durante una misura.
    - "Il programma della misura non si è fermato." con "Strumenti prestati alla misura e non restituiti: %1.": il programma non si è
      fermato quando richiesto. Guardare gli strumenti e portarli a zero.

### La coda non va avanti {#queue-waits}

La scheda **Coda**{.ui} dice perché, e non viene scartato nulla: vedi [Quando la coda aspetta](run.md#hold). Per "Non è stato
possibile aggiungere alla coda: si sta lasciando il progetto" e "Non si può modificare durante una misura: il modulo è bloccato"
basta attendere e riprovare. "La voce non si è potuta rimettere nella coda ed è andata persa" vuol dire che una voce tolta per
modificarla non si è potuta rimettere; va aggiunta di nuovo.

### Salvare, esportare e spostare le misure {#saving}

La cartella di una misura resta anche quando il suo file non si legge: **Mostra nel gestore file**{.ui} la apre. Per permessi e
spazio libero della cartella dei dati, vedi [La cartella dei dati](settings.md#data-folder).

??? note "Dettagli: i messaggi esatti"
    | NanoApp dice | Causa e rimedio |
    |---|---|
    | "I dati della misura non si possono leggere." | Il file della misura è danneggiato. Aprire la cartella con **Mostra nel gestore file**{.ui}. |
    | "La misura è stata scritta da un'altra versione di sviluppo di NanoApp." | Aprirla con la versione che l'ha scritta; la cartella resta com'è. |
    | "Nella cartella non si può scrivere." | Controllare permessi e spazio libero della cartella dei dati. |
    | "La misura non è più nell’elenco." | Spostata o rimossa fuori da NanoApp; ora la lista è aggiornata. |
    | "Una misura è in corso: non si può modificare finché non termina." | Attendere. |
    | "Nome e Campione sono una sola riga di al massimo 80 caratteri." | Accorciarli. |
    | "La misura è già in quel progetto." / "Questo progetto non offre l’esperimento di quella misura." / "Quel progetto non esiste più." | Scegliere un altro progetto in **Sposta in un progetto…**{.ui}. |
    | "Questo sistema non ha un cestino dove spostarlo (%1), quindi non è stato rimosso nulla. NanoApp non elimina mai in modo definitivo." | Rimuovere la cartella dal gestore file, se deve sparire. |

## Un plugin non compare o non funziona {#plugin-problems}

### Nessun esperimento, o nessun modello di strumento, nella lista {#no-plugin}

**Nessun esperimento installato**{.ui} nella lista degli esperimenti, o **Nessun modello di strumento tra cui scegliere**{.ui} sul
banco, vuol dire che NanoApp non ha trovato plugin. Entrambe le schermate indicano la cartella in cui cerca: metterci la cartella
del plugin e premere **Aggiorna**{.ui} (**Apri la cartella**{.ui} la mostra). Le cartelle sono elencate anche sotto
**I plugin si cercano in**{.ui}; se non ne esiste nessuna, NanoApp dice "La cartella dei plugin non esiste ancora": va creata.

Anche il source meter simulato è un plugin e compare solo con **Strumenti simulati**{.ui} su **Attivo**{.ui} nelle
[Impostazioni](settings.md#general). Se anche così non c'è nessun modello, il plugin è nascosto o non è pronto: vedi
[I plugin nelle Impostazioni](plugins.md#list).

### Un plugin non si può aprire {#damaged}

Una scheda con l'etichetta **Non si può aprire**{.ui} appartiene a un plugin danneggiato, o che non dichiara un esperimento
(**Non elencato come esperimento**{.ui}). **Dettagli**{.ui} (oppure <kbd>D</kbd>) dice perché. Riguarda chi ha scritto il plugin;
vedi [Scrivere un plugin](../write/index.md).

### Un plugin non si può preparare {#not-prepared}

Il primo uso costruisce l'ambiente del plugin (**Prepara**{.ui}; vedi [Perché un plugin va preparato](plugins.md#environments)).
Se non riesce, la scheda o la pagina Plugin dice perché. Il rimedio è `uv` installato (la Diagnostica spiega come), un lock file
fatto dall'autore del plugin (`uv lock` nella sua cartella), oppure Git installato per un plugin da Git.

??? note "Dettagli: i messaggi esatti"
    | NanoApp dice | Che cosa fare |
    |---|---|
    | "Il plugin non si può preparare: uv non è installato" (scheda) | Installare `uv`, poi **Prepara**{.ui} di nuovo. |
    | "uv non è installato e NanoApp ne ha bisogno per preparare un plugin. La pagina Diagnostica spiega come installarlo." (pagina Plugin) | Lo stesso. |
    | "Git non è installato. Installarlo (la pagina Diagnostica spiega come), poi riprovare." | Installare Git: serve ad aggiungere o aggiornare un plugin da Git. |
    | "Il plugin non si può preparare: il suo lock file non è aggiornato" / "Il file di blocco del plugin non è aggiornato. Chiederne uno nuovo al suo autore, oppure eseguire “uv lock” nella sua cartella, poi prepararlo di nuovo." | L'autore aggiorna il lock file. |
    | "Il plugin non si può preparare: non ha un lock file" / "Il plugin non ha un file di blocco. Chiederlo al suo autore, oppure eseguire “uv lock” nella sua cartella, poi prepararlo di nuovo." | Lo stesso: il lock file manca. |
    | "Non è stato possibile preparare il plugin: %1" | Segue il motivo: leggerlo. |
    | "La preparazione è stata interrotta." | Preparare di nuovo. |
    | "Si sta ancora facendo altro. Riprovare quando finisce." / "Una misura o la coda sta usando questo plugin. Riprovare quando finisce." | Attendere che il segnale di attività si fermi. |

## Un aggiornamento è fallito {#update-problems}

Se un aggiornamento fallisce, NanoApp rimette la versione precedente e lo dice; **Mostra il registro**{.ui} apre che cosa è
successo, e la stessa riga di installazione, rieseguita, ripara. Vedi [Installare e aggiornare](install.md#updating). La pagina
Aggiornamenti delle Impostazioni mostra una riga rossa per un rifiuto.

??? note "Dettagli: i messaggi esatti"
    | NanoApp dice | Causa e rimedio |
    |---|---|
    | "Una misura o la coda è in corso. Aggiornare quando finisce." | L'aggiornamento chiude misure e coda. Attendere. |
    | "Non c’è una nuova versione a cui aggiornare." | Non è uscito nulla di più nuovo. |
    | "NanoApp qui non può aggiornarsi da solo. Usare il comando o la pagina indicati." | Installato con un gestore di pacchetti o da uno zip: usare il comando o la pagina della versione. |
    | "Nessun aggiornamento era pronto a partire. Riprovare ad aggiornare." | Premere di nuovo **Aggiorna**{.ui}. |
    | "NanoApp non ha potuto ottenere ciò che serve per aggiornarsi in sicurezza: %1" | Segue il motivo; la versione installata resta com'è. |
    | "Il sistema ha rifiutato: %1" / "Si è verificato un errore: %1" | Segue il motivo; controllare permessi e spazio su disco. |

## Altri problemi {#other-problems}

??? note "Dettagli: i messaggi esatti"
    | NanoApp dice | Causa e rimedio |
    |---|---|
    | "NanoApp non può usare la cartella dei dati. Scegliere un’altra cartella nelle Impostazioni o cambiare i permessi della cartella." | NanoApp non può scrivere dove conserva il lavoro. Vedi [La cartella dei dati](settings.md#data-folder). |
    | "NanoApp non può scrivere lì (%1)." | La cartella scelta è di sola lettura. Sceglierne un'altra. |
    | "Il file delle impostazioni %1 non si può leggere, quindi la scelta non è stata salvata. Riparare o rimuovere quel file." / "Non è stato possibile leggere il file delle impostazioni, quindi NanoApp è partito con le impostazioni predefinite. Una copia del file è conservata in %1." | Il file delle impostazioni è danneggiato e le scelte sono state azzerate; il vecchio file è conservato come copia. |
    | "“%1” esiste già qui. Scegliere un altro nome." | Esiste già un utente o un progetto con quel nome. |
    | "Questo progetto è aperto. Uscire prima dal progetto, poi rinominarlo." / "Una misura sta scrivendo in questo progetto. Attendere che finisca, poi rinominarlo." | Un progetto si rinomina solo da chiuso e senza misure in corso. |
    | "Un nome non può contenere una barra o una barra rovesciata." | Scegliere un altro nome. |
    | "Il numero di misure è cambiato mentre si decideva (ora %1). Non è stato rimosso nulla: controllare di nuovo e confermare ancora." | Nel frattempo una misura è stata fatta o rimossa; confermare di nuovo. |
    | "Si è verificato un errore: %1" / "Si è verificato un errore. Non è stato modificato nulla." | Un errore dentro NanoApp. Riprovare; se si ripete, dire a chi si occupa di NanoApp che cosa si è fatto e che cosa dice il messaggio. |
