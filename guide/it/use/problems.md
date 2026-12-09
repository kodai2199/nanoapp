# Quando qualcosa va storto

!!! abstract "In breve"
    NanoApp spiega con parole semplici che cosa non ha funzionato, proprio nel punto in cui è successo: sotto un campo, in un
    avviso o nella riga sotto un pulsante. Se rifiuta un’operazione, lascia tutto com’era. Basta cercare qui sotto il sintomo;
    le frasi esatte dell’app sono raccolte nei riquadri **Dettagli** (`%1` sta per un nome o un valore che NanoApp inserisce
    al momento).

- [Il banco non è pronto](#bench-problems): uno strumento non si trova, un canale o un limite vengono rifiutati, le uscite non
  sono a zero.
- [Una misura non parte o non va a buon fine](#run-problems): un rifiuto, un valore sbagliato, una serie, una misura che si è
  fermata, la coda, il salvataggio.
- [Un plugin non compare o non funziona](#plugin-problems): nessun esperimento nell’elenco, un plugin che non si apre o che non
  si riesce a preparare.
- [Un aggiornamento è fallito](#update-problems).
- [Altri problemi](#other-problems): la cartella dei dati, il file delle impostazioni, i nomi.

## Il banco non è pronto {#bench-problems}

### Uno strumento non si trova o non risponde {#bench-instruments}

Che la ricerca non trovi nulla o che la scheda indichi **Non raggiungibile**{.ui} o **Non risponde**{.ui}, i controlli da fare
sono gli stessi: il cavo, l’alimentazione e l’indirizzo. Dopo di che si ripete la ricerca con **Cerca di nuovo**{.ui} (per GPIB
e USB si passa invece da **Per indirizzo**{.ui}), oppure si preme **Riprova**{.ui} sulla scheda. Uno strumento simulato non
compare quando nelle [Impostazioni](settings.md#general) l’opzione **Strumenti simulati**{.ui} è disattivata. Se l’elenco degli
strumenti o il file del banco risultano danneggiati, NanoApp ne conserva una copia nella cartella indicata dal messaggio.

??? note "Dettagli: i messaggi esatti"
    | Messaggio | Causa e rimedio |
    |---|---|
    | "Scrivere prima un nome." / "Scrivere prima un indirizzo." / "Scegliere prima un modello." | Il campo è obbligatorio nel pannello **Aggiungi strumento**{.ui}: compilarlo. |
    | "Un nome può usare lettere, cifre, - e _ (al massimo 40)." | Correggere il nome. |
    | "Esiste già uno strumento chiamato “%1”. Scegliere un altro nome." | Sullo stesso PC due strumenti non possono avere lo stesso nome. |
    | "%1 ha già questo indirizzo." | Lo strumento è già sul banco. |
    | "Gli strumenti GPIB e USB non si possono cercare: scrivere l’indirizzo" | Usare **Per indirizzo**{.ui}. |
    | "%1: nessun risultato" | La ricerca non ha trovato alcuno strumento. Controllare cavo e alimentazione e premere **Cerca di nuovo**{.ui}, oppure inserire l’indirizzo. |
    | **Non raggiungibile**{.ui} | All’indirizzo non risponde nulla; subito dopo è indicato il motivo. Controllare cavo, alimentazione e indirizzo, poi premere **Riprova**{.ui}. |
    | **Non risponde**{.ui} | Lo strumento c’era, ma a un certo punto ha smesso di rispondere. Controllarlo e premere **Riprova**{.ui}. |
    | "%1 è simulato: gli strumenti simulati sono disattivati nelle Impostazioni" | Riportare **Strumenti simulati**{.ui} su **Attivo**{.ui}, oppure assegnare al ruolo un canale reale. |
    | "“%1” non c’è più." | Nel frattempo lo strumento è stato rimosso o rinominato. Ricontrollare l’elenco. |
    | "Non è stato possibile leggere l’elenco degli strumenti. Una copia è conservata in %1." | Il file con gli strumenti del PC è danneggiato e la copia si trova in quella cartella. Controllare l’elenco e aggiungere di nuovo gli strumenti che mancano. |
    | "Non è stato possibile leggere il file del banco di misura di questo progetto. Una copia è conservata in %1." | Lo stesso problema, per i ruoli di un singolo progetto. Ricontrollare canali e limiti. |
    | "Non è stato possibile aprire il banco di misura: %1" | Il motivo è dopo i due punti; controllare gli strumenti e la cartella dei dati. |

### NanoApp rifiuta un canale o un limite {#bench-limits}

Ogni canale può servire un solo ruolo, e i limiti si cambiano soltanto con l’uscita a zero. Se un numero non è accettabile,
il messaggio compare sotto il suo campo: il **Salto massimo**{.ui} deve essere maggiore di zero e l’**Attesa tra i passi**{.ui}
non può superare 60 s. Un ruolo a cui manca il canale, la connessione o i limiti non è pronto; in questo caso basta seguire,
sul banco, l’indicazione della riga. Come si impostano i limiti è spiegato in
[Impostare i limiti di sicurezza](bench.md#limits).

??? note "Dettagli: i messaggi esatti"
    | Messaggio | Causa e rimedio |
    |---|---|
    | "Attendere che il canale raggiunga il valore." | Il canale si sta ancora portando al valore richiesto. Attendere, oppure premere **Ferma**{.ui}. |
    | "Portare prima le uscite a zero." | Finché l’uscita non è a zero non si può cambiare il canale né togliere un limite. Premere **Tutte le uscite a 0 V**{.ui}. |
    | "Sotto il valore attuale del canale (%1)." | La **Tensione massima**{.ui} non può essere inferiore alla tensione a cui si trova il canale. Portare prima le uscite a zero. |
    | "Oltre il limite di sicurezza (%1)." | Il valore supera la **Tensione massima**{.ui}: chiedere un valore più basso, oppure alzare il limite. |
    | "Serve un numero." / "Serve un numero finito." / "Zero o più." / "Maggiore di zero." / "Al massimo %1 s." | Il contenuto del campo non è utilizzabile. |
    | "Quel canale è usato da %1." | Scegliere un altro canale, oppure toglierlo all’altro ruolo. |
    | "Quello strumento non può svolgere questo ruolo." / "Il canale (%1) non esiste." | Scegliere un altro canale. |
    | "%1 ha già dei limiti." | L’avviso per lavorare senza limiti riguarda solo i ruoli che non ne hanno. |
    | "Leggere prima l’avviso." / "Non ancora: attendere il conto alla rovescia." | Nella finestra "Lavorare senza limiti su gate?" (con il nome del ruolo al posto di `gate`) il pulsante si attiva solo alla fine del conto alla rovescia ("Disponibile tra 7 s"). |
    | "Scegliere prima un canale per %1." / "%1 non è connesso." / "Impostare prima i limiti di %1." | Il ruolo non è ancora pronto. |
    | "%1 non ha nulla da impostare." | Per quel ruolo non c’è una tensione da impostare a mano. |
    | "Gli esperimenti non concordano su quanti canali prende %1 (da %2 a %3). Cambiare uno dei due." | Due esperimenti del progetto prevedono per lo stesso ruolo elenchi di lunghezza diversa. |
    | "%1 è un canale in un esperimento e un elenco in un altro. Cambiare uno dei due." | Lo stesso ruolo ha due forme diverse: va modificato uno dei due esperimenti. |

### Il banco è occupato {#bench-busy}

Mentre le uscite stanno andando a zero, o mentre una misura usa il banco, strumenti, canali e limiti non si possono cambiare:
bisogna aspettare che la misura finisca, oppure fermarla. Se invece non si riesce a scrivere il file del banco, conviene
controllare lo spazio libero e i permessi della cartella dei dati.

??? note "Dettagli: i messaggi esatti"
    | Messaggio | Causa e rimedio |
    |---|---|
    | "Le uscite stanno andando a zero. Riprovare tra un momento." | Attendere che le uscite arrivino a zero. |
    | "Il banco di misura è in pausa per una misura." / "Una misura è in corso: attendere che finisca." / "Una misura sta usando %1: attendere che finisca." | Attendere la fine della misura, oppure fermarla. |
    | "Il banco di misura non è aperto." | NanoApp sta aprendo o chiudendo il banco: basta attendere un momento. |
    | "Non è stato modificato nulla: non è stato possibile scrivere il file (%1)." / "Il sistema ha segnalato un problema: %1. Non è stato modificato nulla." | NanoApp non è riuscito a scrivere il file del banco. Controllare il motivo indicato, lo spazio libero e i permessi della cartella dei dati. |

### Un’uscita non è a zero {#not-at-zero}

Se un canale potrebbe avere ancora una tensione in uscita, in ogni sezione del progetto compare un avviso che lo segnala come
**NON in sicurezza**{.ui}. In questo caso si controlla lo strumento, se possibile se ne spegne l’uscita e poi si preme
**Tutte le uscite a 0 V**{.ui}: l’avviso scompare non appena NanoApp conferma che i canali sono a zero.

Se si esce dal progetto con qualche uscita ancora lontana da zero, si apre la finestra **Alcune uscite non sono a zero**{.ui}.
**Resta**{.ui} riporta al banco e **Riprova**{.ui} ripete la richiesta, mentre **Esci comunque**{.ui} rilascia gli strumenti
dopo un ultimo tentativo di portarli a zero. Maggiori dettagli in [Tutte le uscite a 0 V](bench.md#zero).

??? note "Dettagli: i messaggi esatti"
    - "%1 non ha raggiunto lo zero in tempo", "Non è stato possibile portare %1 a zero" e "Non è stato possibile portare le
      uscite a zero".
    - "NanoApp non ha potuto confermare che questi canali siano a zero: %1. Controllare gli strumenti."
    - "Il banco di misura non si è chiuso bene: controllare gli strumenti." e "Il banco di misura si stava ancora chiudendo.
      Controllare gli strumenti."
    - "Contatto con %1 perso: %2 era a %3 %4. Controllare lo strumento": riporta il valore a cui era impostato il canale nel
      momento in cui lo strumento ha smesso di rispondere.
    - "Portare le uscite a zero per toglierlo.": compare sotto l’avviso.

## Una misura non parte o non va a buon fine {#run-problems}

### La misura non parte {#no-start}

La riga sotto **Avvia**{.ui} spiega il motivo e spesso propone anche il pulsante che lo risolve. Sono le stesse frasi
dell’[elenco degli esperimenti](experiments.md#choose): manca un canale, uno strumento non è connesso, i limiti mancano o sono
incompleti, un’uscita non è a zero, c’è già una misura in corso, un plugin non è preparato oppure il banco è occupato. Se una
misura precedente ha lasciato acceso un canale, prima di avviare bisogna azzerarlo dal banco; per lo stesso motivo resta in
attesa anche la coda, come spiegato in [Un canale lasciato acceso](bench.md#kept).

??? note "Dettagli: gli altri motivi di rifiuto"
    | Messaggio | Causa e rimedio |
    |---|---|
    | "%1 richiede questo tipo di strumento: %2 (non %3)" | Il canale assegnato al ruolo appartiene a un altro tipo di strumento: sceglierne un altro sul [banco di misura](bench.md#roles). |
    | "Non è stato possibile avviare: una misura è in corso" | Si può eseguire una sola misura alla volta. Attendere che finisca, oppure fermarla. |
    | "Il modulo non si può cambiare mentre una misura è in corso" | Attendere la fine della misura. Le note, invece, restano modificabili. |
    | "Questo esperimento non c’è più" / "Quell'esperimento non c'è più: aggiornare" | Il plugin è stato spostato o rimosso: premere **Aggiorna**{.ui} nell’elenco degli esperimenti. |
    | "Il progetto si sta chiudendo" | Si sta uscendo dal progetto. |
    | "Non è stato possibile avviare: qualcosa è andato storto dentro NanoApp" | Il problema è in NanoApp, non nel modulo. Riprovare; se si ripete, copiare il messaggio e passarlo a chi si occupa di NanoApp. |
    | "Non è stato possibile avviare: %1" | Il motivo è dopo i due punti. |
    | "Sources 1 lasciato acceso a 0.500 V: azzerarlo dal banco" | Una misura precedente ha lasciato acceso il canale, che questa misura non usa. Premere **Azzera**{.ui} sul banco e poi avviare di nuovo. |
    | "Non è stato possibile preparare il riepilogo: %1" / "Il riepilogo si è fermato con un errore: %1" | Il programma dell’esperimento non è riuscito a preparare il riepilogo di **Prima di questa misura**{.ui}, quindi non è partito nulla. Il motivo va mostrato a chi ha scritto l’esperimento. |
    | "Il modulo è cambiato mentre si preparava il riepilogo: ricominciare" | Premere di nuovo **Avvia**{.ui}. |

### Un valore del modulo non è valido {#wrong-value}

Il messaggio compare sotto il campo, e finché tutti i campi non sono a posto **Avvia**{.ui} resta disattivato. Per rimediare si
corregge il valore, si sceglie un altro file oppure si assegna il canale che manca nella scheda **Canali**{.ui} (si veda
[Scegliere i canali](experiments.md#roles-card)).

??? note "Dettagli: i messaggi esatti"
    - "inserire un valore", "non è un numero", "un numero intero", "almeno %1", "al massimo %1", "scegliere uno della lista":
      il valore non è adatto al campo.
    - "%1 non è valido": il valore è stato rifiutato dal controllo proprio dell’esperimento, che ne spiega anche il motivo.
    - "scegliere un file", "deve essere un file .csv", "più grande di 512 kB", "non si può leggere: %1": il campo non accetta
      quel file (tipo e dimensione sono solo esempi, perché cambiano da campo a campo). "cambiato sul disco: rileggerlo" indica
      invece che il file è stato modificato dopo essere stato scelto: premere **Rileggi**{.ui}.
    - "scegliere un canale", "questo canale è già usato", "sceglierne almeno %1", "sceglierne al massimo %1": manca un canale o
      lo stesso canale è usato due volte, oppure un elenco ne contiene troppo pochi o troppi.

### Una serie non è valida {#wrong-series}

Che cosa non va lo dice la riga sotto **Valori**{.ui}, in **Aggiungi una serie**{.ui}. Un elenco si scrive `0.1, 0.2, 0.5`
(con il punto decimale), un intervallo `0.1:0.5:0.1` (da:a:passo). Una serie può contenere al massimo 200 misure.

??? note "Dettagli: i messaggi esatti"
    - "Scrivere un elenco (0.1, 0.2, 0.5) o un intervallo (0.1:0.5:0.1)".
    - "Un intervallo è fatto di tre numeri, da:a:passo, per esempio 0.1:0.5:0.1", "Il passo non può essere zero" e "Il passo
      si allontana dalla fine dell’intervallo".
    - "Sono %1 misure: troppe per una sola serie".
    - "%1 è sotto il valore minimo, %2" e "%1 è sopra il valore massimo, %2": l’esperimento non accetta quel valore.
    - "%1 non è tra: %2" e "%1 non è un numero intero".

### Una misura si è fermata da sola {#stopped}

Per prima cosa si apre la misura con **Dettagli**{.ui} e se ne legge il messaggio, come spiegato in
[Se una misura non va a buon fine](run.md#failed). A seconda dell’esito e del messaggio:

- **Fallita**{.ui}, e il messaggio nomina un limite di sicurezza: l’esperimento ha chiesto più di quanto il limite consente. Se
  lo strumento lo sopporta si può alzare il limite sul [banco di misura](bench.md#limits), oppure si cambia il valore nel
  modulo.
- **Fallita**{.ui}, e il messaggio parla di uno strumento che ha smesso di rispondere: controllare lo strumento e il cavo.
- **Fallita**{.ui}, con l’indicazione di un file e di una riga del codice dell’esperimento: si tratta di un errore nel codice, e
  messaggio, file e riga vanno inviati a chi l’ha scritto.
- **Interrotta**{.ui}: NanoApp o il computer si sono chiusi durante la misura. Conviene controllare gli strumenti, perché
  un’uscita potrebbe essere rimasta al valore che aveva.

??? note "Dettagli: i messaggi esatti"
    - "gate: 30.0 V is beyond the limit of 25.0 V (max_voltage)": un esempio di limite di sicurezza superato (il messaggio resta
      in inglese).
    - "Il progetto è stato chiuso e la misura %1 è stata abbandonata.": si è usciti dal progetto con **Esci comunque**{.ui}
      mentre la misura era in corso.
    - "Il programma della misura non si è fermato." insieme a "Strumenti prestati alla misura e non restituiti: %1.": il
      programma non si è fermato quando gli è stato chiesto. Controllare gli strumenti e portarli a zero.

### La coda non va avanti {#queue-waits}

Il motivo è indicato nella scheda **Coda**{.ui}, e non viene scartato nulla: i vari casi sono descritti in
[Quando la coda aspetta](run.md#hold). Se compare "Non è stato possibile aggiungere alla coda: si sta lasciando il progetto"
oppure "Non si può modificare durante una misura: il modulo è bloccato", basta aspettare e riprovare. Il messaggio "La voce
non si è potuta rimettere nella coda ed è andata persa" significa invece che una voce tolta dalla coda per modificarla non è
stata rimessa al suo posto: va aggiunta di nuovo.

### Salvare, esportare e spostare le misure {#saving}

Anche quando i dati di una misura non si riescono a leggere, la cartella della misura resta dov’è e si può aprire con
**Mostra nel gestore file**{.ui}. Per i permessi e lo spazio libero della cartella dei dati si veda
[Cartella dei dati](settings.md#data-folder).

??? note "Dettagli: i messaggi esatti"
    | Messaggio | Causa e rimedio |
    |---|---|
    | "I dati della misura non si possono leggere." | Il file della misura è danneggiato. La cartella si apre con **Mostra nel gestore file**{.ui}. |
    | "La misura è stata scritta da un'altra versione di sviluppo di NanoApp." | Va aperta con la versione che l’ha scritta; la cartella resta com’è. |
    | "Nella cartella non si può scrivere." | Controllare i permessi e lo spazio libero della cartella dei dati. |
    | "La misura non è più nell’elenco." | È stata spostata o rimossa fuori da NanoApp; adesso l’elenco è aggiornato. |
    | "Una misura è in corso: non si può modificare finché non termina." | Attendere la fine della misura. |
    | "Nome e Campione sono una sola riga di al massimo 80 caratteri." | Accorciarli. |
    | "La misura è già in quel progetto." / "Questo progetto non offre l’esperimento di quella misura." / "Quel progetto non esiste più." | Scegliere un altro progetto in **Sposta in un progetto…**{.ui}. |
    | "Questo sistema non ha un cestino dove spostarlo (%1), quindi non è stato rimosso nulla. NanoApp non elimina mai in modo definitivo." | Se la misura deve sparire davvero, rimuoverne la cartella dal gestore file. |

## Un plugin non compare o non funziona {#plugin-problems}

### L’elenco non mostra esperimenti o modelli di strumento {#no-plugin}

Quando l’elenco degli esperimenti mostra **Nessun esperimento installato**{.ui}, o il banco mostra
**Nessun modello di strumento tra cui scegliere**{.ui}, NanoApp non ha trovato alcun plugin. Entrambe le schermate indicano la
cartella in cui l’app cerca i plugin: basta mettervi la cartella del plugin e premere **Aggiorna**{.ui} (**Apri la cartella**{.ui} la mostra).
Le stesse cartelle sono elencate anche in **I plugin si cercano in**{.ui}; se non ne esiste ancora nessuna, NanoApp lo segnala con "La cartella dei plugin non esiste ancora", e a quel punto la cartella va creata.

Anche il source meter simulato è un plugin, e compare solo se nelle [Impostazioni](settings.md#general) 
**Strumenti simulati**{.ui} è su **Attivo**{.ui}. Se l’opzione è attiva e il modello continua a mancare, il plugin è nascosto oppure non è
pronto: si veda [I plugin nelle Impostazioni](plugins.md#list).

### Un plugin non si può aprire {#damaged}

Una scheda con l’etichetta **Non si può aprire**{.ui} appartiene a un plugin danneggiato oppure a un plugin che non dichiara
alcun esperimento (**Non elencato come esperimento**{.ui}). Il motivo si legge con **Dettagli**{.ui} (o con il tasto
<kbd>D</kbd>). Sistemarlo spetta a chi ha scritto il plugin; si veda [Scrivere un plugin](../write/index.md).

### Un plugin non si può preparare {#not-prepared}

La prima volta che si usa un plugin, NanoApp gli costruisce un ambiente dedicato (**Prepara**{.ui}); il perché è spiegato in
[Perché un plugin va preparato](plugins.md#environments). Se la preparazione non riesce, la scheda o la pagina Plugin dicono
il motivo. Il rimedio è uno di questi: installare `uv` (la pagina Diagnostica spiega come), avere un lock file preparato
dall’autore del plugin (con `uv lock` nella cartella del plugin) oppure, per un plugin preso da Git, installare Git.

??? note "Dettagli: i messaggi esatti"
    | Messaggio | Che cosa fare |
    |---|---|
    | "Il plugin non si può preparare: uv non è installato" (scheda) | Installare `uv` e premere di nuovo **Prepara**{.ui}. |
    | "uv non è installato e NanoApp ne ha bisogno per preparare un plugin. La pagina Diagnostica spiega come installarlo." (pagina Plugin) | Come sopra. |
    | "Git non è installato. Installarlo (la pagina Diagnostica spiega come), poi riprovare." | Installare Git, che serve per aggiungere o aggiornare un plugin da Git. |
    | "Il plugin non si può preparare: il suo lock file non è aggiornato" / "Il file di blocco del plugin non è aggiornato. Chiederne uno nuovo al suo autore, oppure eseguire “uv lock” nella sua cartella, poi prepararlo di nuovo." | Il lock file va aggiornato dall’autore del plugin. |
    | "Il plugin non si può preparare: non ha un lock file" / "Il plugin non ha un file di blocco. Chiederlo al suo autore, oppure eseguire “uv lock” nella sua cartella, poi prepararlo di nuovo." | Come sopra, ma qui il lock file manca del tutto. |
    | "Non è stato possibile preparare il plugin: %1" / "Non si è potuto costruire l’ambiente del plugin: %1" | Il motivo è dopo i due punti. |
    | "La preparazione è stata interrotta." | Preparare di nuovo il plugin. |
    | "Si sta ancora facendo altro. Riprovare quando finisce." / "Una misura o la coda sta usando questo plugin. Riprovare quando finisce." | Attendere che l’indicatore di attività si fermi. |

## Un aggiornamento è fallito {#update-problems}

Se un aggiornamento non va a buon fine, NanoApp ripristina la versione precedente e lo segnala. Con
**Mostra il registro**{.ui} si legge che cosa è successo; per riparare basta eseguire di nuovo la stessa riga di installazione, come
spiegato in [Aggiornare](install.md#updating). Se invece l’aggiornamento viene rifiutato, la pagina Aggiornamenti delle
Impostazioni lo segnala con una riga rossa.

??? note "Dettagli: i messaggi esatti"
    | Messaggio | Causa e rimedio |
    |---|---|
    | "Una misura o la coda è in corso. Aggiornare quando finisce." | L’aggiornamento chiuderebbe misure e coda: attendere che finiscano. |
    | "Non c’è una nuova versione a cui aggiornare." | Non è uscita nessuna versione più recente. |
    | "NanoApp qui non può aggiornarsi da solo. Usare il comando o la pagina indicati." | NanoApp è stato installato con un gestore di pacchetti o da un file zip: usare il comando indicato o la pagina della versione. |
    | "Nessun aggiornamento era pronto a partire. Riprovare ad aggiornare." | Premere di nuovo **Aggiorna**{.ui}. |
    | "NanoApp non ha potuto ottenere ciò che serve per aggiornarsi in sicurezza: %1" | Il motivo è dopo i due punti; la versione installata resta com’è. |
    | "Il sistema ha rifiutato: %1" / "Si è verificato un errore: %1" | Il motivo è dopo i due punti; controllare i permessi e lo spazio su disco. |

## Altri problemi {#other-problems}

??? note "Dettagli: i messaggi esatti"
    | Messaggio | Causa e rimedio |
    |---|---|
    | "NanoApp non può usare la cartella dei dati. Scegliere un’altra cartella nelle Impostazioni o cambiare i permessi della cartella." | NanoApp non riesce a scrivere nella cartella in cui conserva il lavoro. Si veda [Cartella dei dati](settings.md#data-folder). |
    | "NanoApp non può scrivere lì (%1)." | La cartella scelta è di sola lettura: sceglierne un’altra. |
    | "Il file delle impostazioni %1 non si può leggere, quindi la scelta non è stata salvata. Riparare o rimuovere quel file." / "Non è stato possibile leggere il file delle impostazioni, quindi NanoApp è partito con le impostazioni predefinite. Una copia del file è conservata in %1." | Il file delle impostazioni è danneggiato e le scelte sono tornate ai valori predefiniti; il vecchio file è conservato come copia. |
    | "“%1” esiste già qui. Scegliere un altro nome." | Esiste già un utente o un progetto con quel nome. |
    | "Questo progetto è aperto. Uscire prima dal progetto, poi rinominarlo." / "Una misura sta scrivendo in questo progetto. Attendere che finisca, poi rinominarlo." | Un progetto si può rinominare solo quando è chiuso e non ci sono misure in corso. |
    | "Un nome non può contenere una barra o una barra rovesciata." | Scegliere un altro nome. |
    | "Il numero di misure è cambiato mentre si decideva (ora %1). Non è stato rimosso nulla: controllare di nuovo e confermare ancora." | Nel frattempo una misura è stata creata o rimossa: confermare di nuovo. |
    | "Si è verificato un errore: %1" / "Si è verificato un errore. Non è stato modificato nulla." | È un errore interno di NanoApp. Riprovare; se si ripete, riferire a chi si occupa di NanoApp che cosa si stava facendo e che cosa dice il messaggio. |
