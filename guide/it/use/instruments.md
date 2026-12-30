# Gli strumenti

!!! abstract "In breve"
    **Strumenti** è il passo 1 di NanoApp: i dispositivi collegati a questo computer, con i canali di ciascuno. Ogni strumento
    si connette da solo all’apertura dell’app. Su ogni canale si scrive a che cosa è **collegato** («gate posteriore») e si
    impostano i limiti di sicurezza, una volta per tutte. Poi l’esperimento propone i canali con quella parola e ne mostra i
    limiti (si veda [Collegamenti](experiments.md#connections)).


```mermaid
flowchart LR
  subgraph PC["Questo PC · smu1"]
    a["canale a · collegato a gate posteriore · max 25 V"]:::hw
    b["canale b · collegato a contatto drain · max 1 V"]:::hw
    c["canale c"]:::hw
  end
  subgraph EX["Esperimento · Curva di trasferimento · Collegamenti"]
    g["gate"]:::project
    d["drain"]:::project
  end
  a --> g
  b --> d
  classDef hw fill:#12926a26,stroke:#12926a
  classDef project fill:#2563eb1f,stroke:#2563eb
```

Gli strumenti appartengono al computer e valgono per ogni utente e progetto. Niente in questa pagina dipende da un
esperimento: installare un esperimento non vi aggiunge nulla.

## La pagina {#page}

La riga del titolo contiene il titolo della pagina, lo stato (**Pronto**{.ui}, oppure **Non pronto**{.ui} seguito da tutti i
motivi, separati da " · ") e tre pulsanti: **Tutte le uscite a 0 V**{.ui} ([più avanti](#zero)), **Vai agli esperimenti**{.ui}
(quello bianco, il passo 2) e **Aggiungi strumento**{.ui} (<kbd>Ctrl I</kbd>). Sotto il titolo una riga dice che cosa fare
adesso, ad esempio **Prossimo passo: aggiungere uno strumento.**

Segue un’unica sezione, **Strumenti**{.ui}, con una riga che conta («Strumenti · 2 connessi · 3 canali»), un promemoria su
che cosa è **Collegato a**{.ui} e **una scheda a tutta larghezza per ogni strumento**. La scheda mostra il nome, il modello e
l’indirizzo dello strumento, che cosa sta facendo adesso ([gli stati](#states)) e una riga per ciascuno dei suoi canali. Le
righe ci sono sia che lo strumento sia connesso sia che no, perché è il driver a dichiarare i canali.

![La pagina degli strumenti: una scheda per strumento, ogni canale con la sua parola «Collegato a» e i suoi limiti](../assets/pictures/instruments.png)

??? note "Dettagli: che cosa c’è in una riga di canale"
    La riga comincia con il nome del canale (`a`, `b`) e con ciò che sa fare (il suo **tipo**, ad esempio sorgente DC o
    voltmetro). Su uno strumento connesso la lettura dal vivo chiude la riga («ora 0.000 V»). Sotto ci sono la casella
    **Collegato a**{.ui} e i limiti; entrambi si possono sempre modificare, tranne mentre una misura usa lo strumento (la
    scheda dice allora **In una misura**). La riga di stato in alto dice «Apertura degli strumenti…» finché ogni scheda non ha
    provato a connettersi.

## Provare con gli strumenti simulati {#simulated}

Insieme a NanoApp arriva un **source meter simulato** che risponde come uno vero. Dei suoi canali, `a` e `b` fanno da gate e da
drain di un transistor immaginario, mentre `c` è un diodo. Ha un solo indirizzo, `SIM::1`, quindi si aggiunge una volta sola. Un **lock-in simulato**
fa da [SR830 e 34401A](#sr830) a `SIM830::1` e `SIM830::2`. Tutto quello che producono è contrassegnato come **Simulato**{.ui}.

Il simulatore all’inizio è spento. Se la pagina mostra **Nessun modello di strumento tra cui scegliere**{.ui}, quella
schermata ha il pulsante **Mostra gli strumenti simulati**{.ui}; altrimenti si aprono le **Impostazioni**{.ui} con
<kbd>Ctrl ,</kbd> e si mette **Strumenti simulati**{.ui} su **Attivo**{.ui}. Poiché l’impostazione vale per il computer e
non per un singolo progetto, e in più riapre gli strumenti, conviene farlo prima di ogni altra cosa; si veda
[Impostazioni](settings.md#settings).

Se anche così la pagina non elenca nessun modello, vuol dire che mancano dei plugin. In questo caso mostra le cartelle in
cui NanoApp li cerca, e **Aggiorna**{.ui} ripete la ricerca. Maggiori dettagli in
[Un plugin non compare](problems.md#plugin-problems).

## Aggiungere uno strumento {#add-instrument}

Finché non c’è alcuno strumento, la pagina mostra una scheda vuota, **Ancora nessuno strumento**{.ui}, che spiega che cos’è
uno strumento e ha due pulsanti: **Aggiungi strumento**{.ui} e **Cerca strumenti**{.ui}.

1. Premere **Aggiungi strumento**{.ui} (<kbd>Ctrl I</kbd>). Il pannello comincia subito a cercare e mostra sotto
   **Trovati**{.ui} solo ciò che i driver hanno trovato, non ogni modello installato; il source meter simulato è `SIM::1`. Se non
   trova nulla dice **Nessuno strumento trovato**{.ui}: si aggiunge allora lo strumento **Per indirizzo**{.ui} (Dettagli qui sotto).
2. Selezionare uno strumento: il pannello compila da solo **Modello**{.ui}, **Indirizzo**{.ui} e **Nome**{.ui} (`smu1` per il
   primo source meter).
3. Se serve, modificare il nome e premere **Aggiungi**{.ui} (<kbd>↵</kbd>).

![Il pannello Aggiungi strumento, seconda aggiunta: SIM::1 è già nella pagina e il nome suggerito è smu2](../assets/pictures/instruments-add.png)

Il nuovo strumento comincia subito a connettersi. Il menu della scheda (i tre puntini, oppure il tasto <kbd>Menu</kbd>) ha
anche **Connetti**{.ui} o **Disconnetti**{.ui}, **Rinomina…**{.ui}, **Cambia indirizzo…**{.ui} e **Rimuovi da questo PC**{.ui}.
Rimuovere non cancella alcun dato; gli esperimenti che usavano lo strumento chiedono di nuovo un canale. Finché una misura
usa gli strumenti non si può cambiare nulla.

??? note "Dettagli: l’indirizzo, e che cosa non può fare la ricerca"
    Un modello che non sa cercare lo dice («Gli strumenti GPIB e USB non si possono cercare: scrivere l’indirizzo», come
    avviene di solito per GPIB e USB); lo strumento si aggiunge allora **Per indirizzo**{.ui}: si sceglie il **Modello**{.ui}, si
    scrive l’**Indirizzo**{.ui} nella forma dello standard dello strumento (ad esempio `GPIB0::24::INSTR`), si scrive un
    **Nome**{.ui} e si preme **Aggiungi**{.ui}. Il nome accetta lettere, cifre, - e _, al massimo 40 caratteri, ed è unico
    sul PC senza distinguere maiuscole e minuscole. Lo stesso indirizzo può essere usato da strumenti di modelli diversi, ma
    non due volte dallo stesso modello.
    Se ne connette uno solo alla volta: uno strumento elencato con due nomi, o aperto in un altro NanoApp, la seconda volta
    viene rifiutato. NanoApp non può trattenere altri programmi (LabVIEW, console VISA), un altro PC, un altro account utente
    né una seconda scrittura dello stesso indirizzo (`GPIB0::24` e `GPIB0::24::INSTR`).

    Uno strumento già presente nella pagina è segnato **già presente**{.ui} nel pannello; **Cerca di nuovo**{.ui} ripete la
    ricerca. **Dettagli della ricerca**{.ui}, a ricerca finita, apre **Cosa ha trovato ogni driver**{.ui}: ogni driver con la sua
    risposta, cioè gli indirizzi trovati, **Nessun risultato**{.ui}, **Non cercato**{.ui} (per GPIB e USB, con il consiglio di scrivere
    l’indirizzo) oppure **Ricerca non riuscita**{.ui} con il motivo. Sotto l’elenco, se una ricerca è fallita, una riga come «2 driver non
    hanno potuto cercare» rimanda lì.

    ![Il dialogo Dettagli della ricerca: ogni driver con quello che ha trovato](../assets/pictures/search-details.png)

    Quando un driver richiede un software sul computer (ad esempio NI-VISA), la scheda aggiunge una riga, «Richiede
    NI-VISA: …», con il motivo e un collegamento.

## L’SR830 e il 34401A {#sr830}

Il lock-in **SR830** è un solo strumento con molti canali, chiamati come sul suo pannello: `ref` (il lock-in e la sua frequenza di
riferimento), `sine` (SINE OUT), da `aux1` ad `aux4` (gli AUX OUT) e da `in1` a `in4` (gli AUX IN). Il tipo di ciascuno dice che cosa
fa: **Lock-in** e **Sorgente di frequenza**, **Uscita sinusoidale**, **Sorgente DC**, **Voltmetro**. Il multimetro
**HP / Agilent 34401A** ha un solo canale, `in`, un **Multimetro**. Parlano entrambi via GPIB (come il [Keithley](keithley.md#connect)):
la ricerca elenca gli strumenti GPIB che rispondono come un SR830 o un 34401A, e l’indirizzo si può anche scrivere.

Connettersi vuol dire solo chiedere chi è, e uno strumento che non lo è viene rifiutato. Come i Keithley non vengono mai
azzerati con un reset, e un canale lasciato stare non viene mai toccato. Che cosa fa ogni canale in una misura lo decide
l’esperimento: si veda [La misura lock-in](lockin.md).

I limiti seguono il tipo. Il lock-in ha **Frequenza massima**; SINE OUT ha **Salto massimo**{.ui} e **Attesa tra i passi**{.ui} (2 mV e
0,1 s all’inizio); un AUX OUT ha in più **Livello massimo**, e gli stessi due (1 mV e 0,1 s all’inizio). SINE OUT non ha lo zero: la
sua ampiezza minima è 4 mV.

![Il lock-in simulato e il 34401A nella pagina Strumenti, ogni canale con il suo tipo e i suoi limiti](../assets/pictures/instruments-lockin.png)

## Connessione e stati della scheda {#states}

Ogni strumento si connette da solo all’apertura dell’app, e per tutto il tempo la scheda mostra il logo occupato. Connettersi
apre soltanto il collegamento e chiede allo strumento chi è: i driver non azzerano mai uno strumento e non accendono
un’uscita, quindi connettersi all’apertura non cambia nulla sul tavolo di lavoro. Etichette e limiti si possono modificare in
qualsiasi momento, a strumento connesso o no.

| La scheda dice | Che cosa significa | Che cosa si può fare |
|---|---|---|
| «Preparazione (solo la prima volta) · 0:12» | Si sta costruendo l’ambiente del plugin. | Attendere; modificare i canali. |
| **Connessione in corso…**{.ui} | NanoApp sta aprendo il collegamento. | Modificare; **Annulla**{.ui}. |
| **Connesso**{.ui} | Risponde: si vedono modello e indirizzo, e la lettura di ogni canale. | Tutto. |
| **Non raggiungibile**{.ui}, con il motivo a parole («Nessuna risposta a GPIB0::24») | NanoApp non è riuscito a connettersi (nessuna risposta, oppure il plugin o il driver hanno fallito). | **Connetti di nuovo**{.ui}; oppure **Cambia indirizzo…**{.ui} nel menu. |
| **Non risponde**{.ui}, con il motivo | Era connesso e ha smesso di rispondere. | **Connetti di nuovo**{.ui}. |
| **Non connesso**{.ui} | Elencato, e lo si è disconnesso. | **Connetti**{.ui}. |

NanoApp non riprova da solo dopo un errore: si rimuove la causa (cavo, alimentazione, indirizzo) e poi si preme **Connetti di nuovo**{.ui}. La frase intera del motivo è a un passo: basta fermare il puntatore sulla riga, oppure aprire il menu della
scheda. Si veda [Uno strumento non risponde](problems.md#instruments-instruments).

## Aggiornare gli strumenti {#refresh}

**Aggiorna**{.ui}, accanto alla riga che dice se gli strumenti sono pronti, chiude gli strumenti e li riapre, ed elenca i driver
installati da quando erano stati aperti. Un driver installato nel frattempo offre **Aggiorna**{.ui} anche sulla riga del suo
plugin in **Impostazioni**{.ui}, **Plugin**{.ui}. L’aggiornamento non rilegge il codice di alcun plugin: dopo aver modificato
un driver si chiude NanoApp e la si riapre.

Prima porta ogni uscita a 0 V. Se una misura ha lasciato acceso un canale, prima lo chiede
(**Aggiornare ora gli strumenti?**{.ui}, con **Annulla**{.ui} e **Aggiorna**{.ui}). Se un’uscita non si riesce a portare a zero, gli
strumenti restano aperti e non si riconnette nulla: si sceglie **Riprova**{.ui}; oppure **Annulla**{.ui}, si connette di
nuovo lo strumento perso, se ne porta l’uscita a zero e si aggiorna.

L’aggiornamento è rifiutato mentre una misura è in corso, e mentre ci sono misure in coda, perché chiudere gli strumenti le
perderebbe: prima si eseguono o si svuota la coda (il messaggio offre **Apri la coda**{.ui}). Anche attivare o disattivare gli strumenti simulati li riapre, ed è
rifiutato allo stesso modo.

## Dare ai canali una parola e dei limiti {#wired-to}

Ogni riga di canale ha una casella **Collegato a**{.ui}: la parola con cui si indica ciò a cui il canale è collegato, scritta
una volta («gate posteriore», «contatto superiore 3»). Se si lascia vuota, vale il nome del canale. È una casella
combinata: si scrive, oppure si sceglie un suggerimento (i nomi che gli esperimenti usano per i propri canali, come `gate` o
`drain`, e le parole già usate). Per conservare la parola si preme <kbd>↵</kbd>, si sceglie un suggerimento o si esce dalla
casella.

Gli esperimenti propongono i canali con questa parola, tra quelli del tipo giusto. Un canale la cui parola coincide con il nome
di un collegamento dell’esperimento (senza badare alle maiuscole) viene scelto per quel collegamento la prima volta, così la
configurazione più comune si collega da sola.

![Uno strumento con canali di tipi diversi, ciascuno con la sua parola e i suoi limiti](../assets/pictures/instruments-lockin-form.png)

??? note "Dettagli: i tipi di canale"
    I canali di un source meter fanno tutti la stessa cosa; quelli di un lock-in no (uscita di riferimento, uscite
    ausiliarie, ingressi). Ciò che un canale sa fare è il suo **tipo**; il tipo decide quali esperimenti possono usarlo e di
    quali limiti ha bisogno. Quando un driver dichiara i tipi, ogni riga di canale li nomina (**Voltmetro**, **Sorgente
    DC**); senza tipi, come nel source meter simulato, la riga mostra solo il nome. Per scrivere i tipi si veda [Un
    driver](../write/driver.md#channel-kinds).

## Impostare un canale a mano {#set-by-hand}

Ogni canale che si può impostare (un source meter, un generatore di tensione) ha **Valore**{.ui} sotto i suoi campi: si scrive un
valore e si preme **Imposta**{.ui} oppure <kbd>↵</kbd>. Il canale ci va nei suoi limiti, con il suo salto massimo e la sua attesa
tra i passi; la riga dice "va a 1 V · circa 4 s" e **Imposta**{.ui} diventa **Ferma**{.ui}, che riporta il canale a zero (una
temperatura o una frequenza non ha uno zero a cui tornare: resta dov’era arrivata). Un valore
che i limiti rifiutano (oltre la tensione massima, non un numero) è detto a parole sotto il campo e nulla si muove; <kbd>Esc</kbd>
riporta il testo di prima e cancella le parole. I comandi sono spenti mentre una misura usa gli strumenti e mentre lo strumento
non è collegato; fermando il puntatore su di essi si legge il motivo. Un canale che legge soltanto non li ha.

## Impostare i limiti di sicurezza {#limits}

NanoApp invia a un canale al massimo ciò che i suoi limiti consentono, qualunque cosa chieda l’esperimento, e rifiuta un
esperimento che chiede di più. I limiti appartengono al canale, perché proteggono ciò che vi è collegato, e **dipendono dal
tipo di canale**. Una sorgente di tensione ne ha tre; un source meter ne ha altri due, il limite di corrente e il salto diretto massimo:

| Campo | Significato |
|---|---|
| **Tensione massima**{.ui} | La tensione più grande, positiva o negativa. |
| **Salto massimo**{.ui} | La variazione più grande in un colpo solo, maggiore di zero. Una variazione maggiore viene fatta a passi non più grandi di questo valore. |
| **Attesa tra i passi**{.ui} | La pausa tra due passi, in secondi, al massimo 60. Un valore più lungo, scritto a mano nel file, non viene usato: le uscite scendono comunque, con l’ultima attesa valida o quella del driver (60 s se non ne ha), e un’attesa digitata allora vale dal passo successivo. |
| **Limite di corrente (compliance)**{.ui} | La corrente più grande che il source meter lascia passare, in ampere, di qualunque segno. Solo per i source meter. |
| **Salto diretto massimo** | La variazione più grande che una misura può fare con un solo comando, come un fronte d’impulso. Solo per i source meter. All’inizio è vuoto: il canale non ammette allora salti diretti, e il campo dice «Nessun salto diretto su questo canale». Un campo vuoto non ferma mai un esperimento che non usa salti diretti. |

Un controllore di temperatura ne ha due, in K e K/min: **Temperatura massima**{.ui}, il setpoint più alto, e **Velocità massima**{.ui}, con quanta rapidità il setpoint viene portato verso un obiettivo lontano (si veda [Una serie sulla
temperatura](run.md#series-temperature)).

Il salto diretto massimo non può superare la **Tensione massima**{.ui}: «Al massimo 60 V, la tensione massima del canale». E la tensione massima non può essere inferiore al salto diretto massimo: «Almeno 5 V, il salto diretto massimo». Lo leggono gli esperimenti che inviano un impulso ([Impulsi](pulses.md#edges)).

Un canale che si limita a leggere (un misuratore, un ingresso del lock-in) non ne ha bisogno e non blocca mai un esperimento.

I numeri piccoli si leggono con i prefissi SI: un limite di corrente appare come **1 µA**, mai 0.000001 A. Si possono anche
scrivere così: `1 µA`, `1u`, `5 mV` o `10 ms` (un numero, un prefisso facoltativo e l’unità del campo; un’unità diversa da
quella del campo viene rifiutata).
Un numero da solo prende l’unità mostrata nella casella: in una che mostra µA, `10 mA` va scritto con l’unità.

Si scrivono i valori e si preme **Conferma i limiti**{.ui}, che invia in una volta tutti i campi di quel canale; <kbd>↵</kbd>
o uscire da un campo invia solo quel campo, e <kbd>Esc</kbd> ripristina l’ultimo valore accettato. Un campo vuoto (un trattino
ambra) è un limite mancante: un esperimento che usa il canale non parte finché non sono impostati tutti, oppure finché non si
accetta di lavorare senza limiti ([più avanti](#no-limits)).

### Il limite di corrente {#current-limit}

Un source meter mantiene la tensione in uscita e lascia che la corrente la segua, fino al **limite di corrente** (sul
pannello di un Keithley si chiama compliance). Oltre quel valore lo strumento tiene ferma la corrente e la tensione cala, così
la lettura si ferma al limite invece di continuare a salire. Il limite viene inviato allo strumento prima della prima tensione di
ogni misura, quindi una misura non parte mai senza.

Due limiti hanno un valore predefinito, mostrato in grigio nella casella vuota e usato finché non se ne scrive uno:
**Tensione massima**{.ui} è 200 V e **Limite di corrente (compliance)**{.ui} è **1 µA**. Un dispositivo che assorbe più di
1 µA, come un diodo o un transistor in conduzione, mostra una linea piatta a 1 µA finché il limite non viene alzato. Un
Keithley rifiuta un valore fuori da ciò che il suo modello consente ([Keithley](keithley.md#models)).

Valori che funzionano con il source meter simulato e la curva di trasferimento: `gate` 25 V, 1 V, 0.01 s; `drain` 1 V,
0.1 V, 0.01 s (massimo, salto, attesa).

Un esperimento che chiede più di un limite finisce **Fallita**{.ui} e l’errore nomina il limite. La curva di trasferimento
fa variare per impostazione predefinita il gate da -20 V a 20 V, quindi una **Tensione massima**{.ui} del gate sotto i 20 V la
fa fallire. Si veda [Una misura è fallita](problems.md#stopped).

??? note "Dettagli: quando un limite viene rifiutato"
    La **Tensione massima**{.ui} non può scendere sotto il valore a cui si trova il canale in quel momento, e un limite non
    può essere cancellato mentre il canale è lontano da zero. Durante una misura i limiti sono bloccati. In un campo numerico
    non si può salvare ciò che non è un numero, e la frase sotto il campo dice che cosa accetta («Serve un numero.», «Non sotto
    zero.», «Al massimo 60 s.»). Le altre frasi:

    | Messaggio | Che cosa è successo | Che cosa fare |
    |---|---|---|
    | Sotto il valore a cui si trova il canale (x). | **Tensione massima**{.ui} sotto l’uscita attuale del canale. | Portare prima il canale a zero o abbassarlo, oppure scrivere un massimo più alto. |
    | Portare prima le uscite a zero. | Si cancella un limite, oppure si disconnette, sostituisce o rimuove lo strumento, mentre un canale è lontano da zero. Negli ultimi tre casi, anche mentre un SINE OUT impostato a mano è sopra 4 mV. | Premere **Tutte le uscite a 0 V**{.ui} e ripetere l’azione. |
    | Attendere che il canale arrivi. | Il canale si sta ancora muovendo (è in corso un azzeramento), oppure lo strumento si sta connettendo. | Attendere che sia arrivato e ripetere l’azione. |

### Lavorare senza limiti {#no-limits}

Un canale senza limiti fa sì che un esperimento si rifiuti di partire. Nella pagina dell’esperimento la riga del canale, in
**Collegamenti**, lo dice e offre **Lavora senza limiti…**{.ui}: un avviso che NanoApp invierà al canale qualsiasi tensione
l’esperimento chieda, in un solo salto. **Annulla**{.ui} torna indietro; un pulsante grigio fa il conto alla rovescia
(«Disponibile tra 7 s») e poi diventa **Lavora senza limiti**{.ui}.

Il canale riporta allora «Si lavora senza limiti.», la riga di stato lo mostra in ambra («gate: senza limiti (accettato)») e
ogni misura fatta così è contrassegnata **Senza limiti**{.ui} nell’elenco delle misure.

??? note "Dettagli: quando finisce l’eccezione"
    L’eccezione finisce quando tutti i limiti sono impostati e quando il progetto si chiude. Va poi accettata di nuovo.

## Un canale lasciato acceso {#kept}

Di norma una misura termina con ogni sorgente di nuovo a 0 V. Un esperimento può però essere scritto in modo da **lasciare
acceso** una sorgente, cioè dove si trova e con l’uscita attiva (si veda [Ruoli e impostazioni](../write/roles.md#at-end)),
ad esempio per guardare un campione sotto un campo applicato. L’uscita resta così quando la misura finisce o viene fermata;
una misura fallita cerca di portare a zero ogni canale, anche quelli lasciati accesi.

La riga del canale riporta **lasciato acceso a 0.500 V** in ambra, con un pulsante **Azzera**{.ui} che lo porta a 0 V a passi
non più grandi del **Salto massimo**{.ui} (disattivato durante una misura e mentre un azzeramento è in corso). Un canale che
può solo restare acceso non lo ha.

Un canale lasciato acceso appartiene alla prossima misura che lo sceglie, e parte dal valore a cui era stato lasciato (la
registrazione lo riporta). Ogni altra misura viene rifiutata («Canale Sorgenti 1 lasciato acceso a 0.500 V: azzerarlo negli
strumenti»), e lo stesso vale per la coda, finché il canale non viene azzerato.

## Tutte le uscite a 0 V {#zero}

**Tutte le uscite a 0 V**{.ui} (nella riga del titolo) riporta a zero ogni canale che si può azzerare, a passi non più grandi
del **Salto massimo**{.ui}, con una stima del tempo. Un canale che può solo restare acceso, come il riferimento di un lock-in,
viene saltato. SINE OUT non può andare a 0: impostato a mano, scende a 4 mV, qui e uscendo dal progetto, anche dopo aver
lasciato la pagina da cui è stato impostato. Uno lasciato acceso da una misura resta [acceso](#kept) una volta lasciata la
pagina di quell’esperimento. La coda va in attesa: nessuna misura riaccende le uscite finché non si preme **Continua**{.ui}.

Vale anche per uno strumento che si sta ancora connettendo: il pulsante dice «In attesa che smu1 si connetta», e le
sue uscite vanno a zero appena si connette. Anche uscire dal progetto lo aspetta allo stesso modo; **Esci comunque**{.ui}
è disponibile subito, e lascia le sue uscite come sono.

Non toccare uno strumento durante una misura: l’app potrebbe non accorgersene. Un limite di corrente più alto su un’uscita
ferma al limite lascia salire la tensione. Per spegnere a mano un’uscita, prima portarla a zero dall’app, poi usare il
pannello.

Anche lasciare il progetto fa la stessa cosa (**Uscite a zero in corso…**{.ui}). Se un canale non si riesce a mettere in
sicurezza, il pannello «Alcune uscite non sono a zero» offre **Resta**{.ui}, **Riprova**{.ui} e **Esci comunque**{.ui}, che
lascia andare gli strumenti dopo un ultimo tentativo di azzerarli. Prima conviene guardare gli strumenti. Anche uscire chiede
prima conferma (**Uscire adesso?**{.ui}) quando una misura è in corso, la coda è attiva o ha voci in attesa, quando gira un
lavoro di un plugin o quando un canale è lasciato acceso. Se ci sono solo canali lasciati accesi, **Esci**{.ui} li azzera ed esce; il
pulsante si chiama **Ferma ed esci**{.ui} mentre una misura è in corso ed **Esci comunque**{.ui} per un lavoro di un plugin.

![Uscire da un progetto mentre un canale è lasciato acceso](../assets/pictures/leaving-kept.png)

Finché un canale può essere ancora sotto tensione, un banner **NON in sicurezza** compare in ogni sezione del progetto. Si
veda [Quando qualcosa non va](problems.md#instruments-problems).

Prossimo passo: [scegliere un esperimento](experiments.md).
