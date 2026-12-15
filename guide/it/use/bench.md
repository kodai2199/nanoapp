# Il banco di misura

!!! abstract "In breve"
    Gli **strumenti** appartengono al computer e sono a disposizione di tutti i progetti, mentre i **ruoli** appartengono al
    progetto. A ciascun ruolo richiesto da un esperimento (come `gate` e `drain`) si assegnano un canale di uno strumento e i
    limiti di sicurezza di quel canale. Un esperimento può partire solo quando tutti i suoi ruoli hanno un canale connesso e
    dei limiti.

```mermaid
flowchart LR
  subgraph PC["Questo PC · smu1"]
    a["canale a"]:::hw
    b["canale b"]:::hw
    c["canale c"]:::hw
  end
  subgraph PR["Questo progetto"]
    g["gate · max 25 V"]:::project
    d["drain · max 1 V"]:::project
  end
  a --> g
  b --> d
  classDef hw fill:#12926a26,stroke:#12926a
  classDef project fill:#2563eb1f,stroke:#2563eb
```

Il **Banco di misura**{.ui} è diviso in due parti:

- **Strumenti · questo PC**: gli strumenti collegati a questo computer.
- **Ruoli · questo progetto**: per ogni ruolo, il canale che lo svolge in questo progetto e i suoi limiti. Il ruolo è il
  nome con cui un esperimento chiama qualcosa di cui ha bisogno.

Sotto il titolo il banco indica che cosa fare adesso (ad esempio **Prossimo passo: aggiungere uno strumento.**), e il pulsante
grande in alto a destra esegue proprio quel passaggio; quando si chiama **Connetti**{.ui}, connette tutti gli strumenti.
Finché il banco è vuoto, i passaggi compaiono come tre schede numerate (**Aggiungi uno strumento**{.ui},
**Scegli i canali**{.ui}, **Imposta limiti**{.ui}); dopo aver aggiunto uno strumento diventano tre pulsanti,
**Strumenti**{.ui}, **Ruoli**{.ui} e **Limiti di sicurezza**{.ui}, che portano alla parte corrispondente e mostrano una
spunta quando quella parte è completa. Quando lo sono tutte e tre, i pulsanti scompaiono.

![Un banco di misura pronto](../assets/pictures/bench.png)

## Provare con gli strumenti simulati {#simulated}

Insieme a NanoApp arriva un **source meter simulato** che risponde come uno vero. Dei suoi canali, `a` e `b` fanno da gate e da
drain di un transistor immaginario, mentre `c` è un diodo. Tutto quello che produce è contrassegnato come **Simulato**{.ui}.

Il simulatore all’inizio è spento. Se il banco mostra **Nessun modello di strumento tra cui scegliere**{.ui}, quella
schermata ha il pulsante **Mostra gli strumenti simulati**{.ui}; altrimenti si aprono le **Impostazioni**{.ui} con
<kbd>Ctrl ,</kbd> e si mette **Strumenti simulati**{.ui} su **Attivo**{.ui}. Poiché l’impostazione vale per il computer e
non per un singolo progetto, e in più riapre il banco, conviene farlo prima di ogni altra cosa; si veda
[Impostazioni](settings.md#settings).

Se anche così il banco non elenca nessun modello, vuol dire che mancano dei plugin. In questo caso il banco mostra le cartelle in
cui NanoApp li cerca, e **Aggiorna**{.ui} ripete la ricerca. Maggiori dettagli in
[Un plugin non compare](problems.md#plugin-problems).

## Aggiungere uno strumento {#add-instrument}

1. Premere **Aggiungi strumento**{.ui} (<kbd>Ctrl I</kbd>). Il pannello comincia subito a cercare e mostra sotto
   **Trovati**{.ui} gli strumenti che trova; i source meter simulati vanno da `SIM::1` a `SIM::4`.
2. Selezionare uno strumento: il pannello compila da solo **Modello**{.ui}, **Indirizzo**{.ui} e **Nome**{.ui} (`smu1` per il
   primo source meter).
3. Correggere il nome, se serve, e premere **Aggiungi**{.ui} (<kbd>↵</kbd>).

![Il pannello Aggiungi strumento alla seconda aggiunta: SIM::1 è già sul banco, quindi il nome proposto è smu2](../assets/pictures/bench-add.png)

Uno strumento appena aggiunto resta **Non connesso**{.ui} finché non lo si connette, o dal suo menu con **Connetti**{.ui}, o
assegnando uno dei suoi canali a un ruolo, come spiegato in [Assegnare i canali ai ruoli](#roles). Il menu della scheda si
apre con i tre puntini, oppure con <kbd>↵</kbd> sulla scheda se lo strumento è connesso (su uno non connesso <kbd>↵</kbd>
lo connette); contiene anche **Disconnetti**{.ui}, **Rinomina…**{.ui}, **Cambia indirizzo…**{.ui} e
**Rimuovi da questo PC**{.ui}. La rimozione non cancella nessun dato; i progetti che usavano lo strumento, però,
chiederanno di nuovo un canale. Mentre una misura sta usando gli strumenti non si può modificare niente.

??? note "Dettagli: aggiungere per indirizzo e leggere la scheda di uno strumento"
    Un modello che non sa cercare lo dice con il messaggio "Gli strumenti GPIB e USB non si possono cercare: scrivere
    l’indirizzo", cosa normale con GPIB e USB; lo strumento si aggiunge allora con **Per indirizzo**{.ui}. Scegliere il
    **Modello**{.ui}, scrivere l’**Indirizzo**{.ui} nella forma prevista dallo standard dello strumento (ad esempio
    `GPIB0::24::INSTR`), scrivere un **Nome**{.ui} e premere **Aggiungi**{.ui}. Il nome può contenere lettere, cifre, - e _,
    fino a 40 caratteri, ed è unico su questo PC senza distinguere maiuscole e minuscole. Lo stesso indirizzo può essere usato
    da strumenti di modelli diversi, ma non due volte dallo stesso modello.

    | La scheda dice | Significato |
    |---|---|
    | "Preparazione (solo la prima volta) · 0:12" | NanoApp sta costruendo l’ambiente del plugin. |
    | **Connessione in corso**{.ui} | NanoApp sta aprendo la comunicazione. |
    | **Connesso**{.ui} | Lo strumento risponde (pallino verde). |
    | **Non connesso**{.ui} | Lo strumento è in elenco, ma non è aperto. |
    | **Non raggiungibile**{.ui} | NanoApp non è riuscito a connetterlo (nessuna risposta, oppure il plugin o il driver non ha funzionato); segue il motivo, in poche parole (la frase intera è nel suggerimento e in fondo al menu della scheda). Non ritenta da solo. |
    | **Non risponde**{.ui} | Lo strumento c’era, ma ha smesso di rispondere. |

    Negli ultimi due casi compare anche il pulsante **Riprova**{.ui}, che ripete la connessione. Nel pannello, uno strumento che è già sul banco è
    indicato come **già presente**{.ui}, e **Cerca di nuovo**{.ui} ripete la ricerca. Se il driver ha bisogno di un software
    installato sul computer (NI-VISA, ad esempio), la scheda aggiunge una riga "Richiede NI-VISA: …" con il motivo e un link.

## Che cosa sono i canali di uno strumento {#channels}

In un source meter i canali sono tutti uguali, mentre in un amplificatore lock-in no: c’è l’uscita di riferimento, ci sono le
uscite ausiliarie e gli ingressi. Quello che un canale sa fare si chiama **tipo**, ed è il tipo a stabilire a quali ruoli il
canale può essere assegnato e di quali limiti ha bisogno.

![Uno strumento con canali di tipi diversi e i ruoli che li usano](../assets/pictures/bench-lockin-form.png)

Se il driver dichiara i tipi, ogni canale occupa una riga della scheda con il nome, il tipo (**Voltmetro**, **Sorgente DC**),
il ruolo che lo usa e quello che sta facendo in quel momento. Se invece il driver non li dichiara, come nel source meter
simulato, i canali compaiono come piccole etichette (`a`, `b`). Come si dichiarano i tipi è spiegato in
[Un driver](../write/driver.md#channel-kinds).

## Assegnare i canali ai ruoli {#roles}

Sotto **Ruoli · questo progetto**{.ui} c’è una scheda per ogni ruolo, con il suo tipo (SourceMeter, ad esempio) e
l’esperimento che lo richiede ("Usato da Curva di trasferimento"). La scheda c’è per ogni ruolo dichiarato da almeno un
esperimento installato, anche se non è del progetto.

Il canale si sceglie nell’elenco **Canale**{.ui} del ruolo, che propone solo i canali del banco compatibili con il tipo del
ruolo (`smu1 · canale a · Simulato`). Con **Nessuno**{.ui} il ruolo resta senza canale; un esperimento per cui quel ruolo è
facoltativo parte comunque.

Per la curva di trasferimento si assegna `gate` a `smu1 · canale a` e `drain` a `smu1 · canale b`. La curva di uscita usa gli stessi due ruoli. Ogni canale può svolgere un solo ruolo: se è già preso, nell’elenco riporta il nome
dell’altro ruolo e i tasti freccia lo saltano.

Finché l’uscita del canale non è a zero, o si sta ancora muovendo, il ruolo non può cambiare canale: prima bisogna portarla a
zero, come descritto in [Tutte le uscite a 0 V](#zero).

### Un ruolo con più canali {#list-roles}

Alcuni ruoli accettano un elenco di canali, che può anche essere vuoto. Lo sweep lock-in, ad esempio, ha un ruolo di sorgenti
DC, "Sorgente DC · da 1 a 6", che vuole almeno una sorgente e al massimo sei. Ogni canale dell’elenco ha i propri limiti.

```mermaid
flowchart LR
  subgraph PC["Questo PC · lockin1"]
    x1["aux1"]:::hw
    x2["aux2"]:::hw
    x3["aux3"]:::hw
  end
  subgraph S["Ruolo · Sorgenti (da 1 a 6)"]
    m1["1 · aux1 · 5 V"]:::project
    m2["2 · aux2 · 2 V"]:::project
  end
  x1 --> m1
  x2 --> m2
  classDef hw fill:#12926a26,stroke:#12926a
  classDef project fill:#2563eb1f,stroke:#2563eb
```

![Un ruolo con un elenco di canali: due sorgenti, ciascuna con i propri limiti](../assets/pictures/bench-lists.png)

- **Aggiungere** un canale dalla casella sotto le righe (**Aggiungi: Sorgente DC**), che propone i canali liberi di quel tipo;
  con **×** lo si toglie.
- **Spostare** un canale con <kbd>Alt ↑</kbd> e <kbd>Alt ↓</kbd>: l’esperimento riceve i canali nell’ordine dell’elenco.
- **Modifica limiti**{.ui} apre nella riga i [limiti](#limits) di quel canale, così una seconda sorgente può avere limiti più
  bassi della prima.

??? note "Dettagli: i messaggi dell’elenco"
    Quando l’elenco è pieno compare "Pieno: al massimo 6."; se non resta nessun canale libero la casella dice
    **Nessun canale libero.**{.ui}; se il ruolo richiede almeno un canale e non ne ha, compare "Servono almeno 1.". Ogni riga
    riassume i propri limiti su una sola riga ("5 V · 0.1 V · 0.05 s"). Mentre una misura usa gli strumenti, qui non si può
    cambiare niente.

## Impostare i limiti di sicurezza {#limits}

I limiti fissano il massimo che NanoApp manda a un canale, qualunque cosa chieda l’esperimento: se un esperimento chiede di più,
NanoApp si rifiuta. Sono salvati nel progetto e **dipendono dal tipo del canale**; una sorgente di tensione, ad esempio, ne ha
tre, e un source meter ne ha una quarta, il limite di corrente:

| Campo | Significato |
|---|---|
| **Tensione massima**{.ui} | La tensione più alta, in valore assoluto. |
| **Salto massimo**{.ui} | La variazione più ampia ammessa in un colpo solo, maggiore di zero. Le variazioni più grandi vengono eseguite a passi non più ampi di questo valore. |
| **Attesa tra i passi**{.ui} | La pausa fra un passo e il successivo, in secondi, al massimo 60. |
| **Limite di corrente (compliance)**{.ui} | La corrente più alta che il source meter lascia passare, in ampere, di qualunque segno. Solo per i source meter. |

Un controllore di temperatura ne ha due, in K e in K/min: **Max temperature**, il valore impostato più alto, e **Max rate**, la
velocità con cui il valore impostato viene portato verso un obiettivo lontano (si veda [Imposta la temperatura](experiments.md#set-temperature)).

Un ruolo che si limita a leggere (un voltmetro, un ingresso del lock-in) non ha limiti e non impedisce mai a un esperimento di
partire.

Scrivere i valori e premere **Conferma i limiti**{.ui} per inviarli tutti insieme. Premendo <kbd>↵</kbd>, o uscendo da un
campo, si invia solo quel campo, mentre <kbd>Esc</kbd> ripristina l’ultimo valore accettato. Un campo vuoto (con un trattino
ambra) è un limite che manca: finché non sono impostati tutti, la scheda porta l’etichetta **Senza limiti**{.ui} o
**Limiti incompleti**{.ui}, e gli esperimenti che hanno bisogno di quel ruolo non partono. Quando i limiti sono completi
l’etichetta diventa **Limiti impostati**{.ui}.

### Il limite di corrente {#current-limit}

Un source meter mantiene la tensione in uscita e lascia che la corrente la segua, fino al **limite di corrente** (sul
pannello di un Keithley si chiama compliance). Oltre, lo strumento trattiene la corrente a quel valore e la tensione
cala, così la lettura si ferma al limite invece di salire. Il limite viene inviato allo strumento prima della prima
tensione di ogni misura, che quindi non parte mai senza.

Due limiti hanno un valore predefinito, che compare in grigio nel campo vuoto e vale finché non se ne scrive un altro:
**Tensione massima**{.ui} 200 V e **Limite di corrente (compliance)**{.ui} **1 µA**. Un dispositivo che assorbe più di
1 µA, come un diodo o un transistor acceso, mostra una linea piatta a 1 µA finché il limite non viene alzato. Un
Keithley rifiuta un valore fuori da ciò che il suo modello consente ([Keithley](keithley.md#models)).

Con il source meter simulato e la curva di trasferimento funzionano questi valori (massimo, salto, attesa): `gate` 25 V, 1 V,
0.01 s; `drain` 1 V, 0.1 V, 0.01 s.

Se un esperimento chiede più di quanto un limite consente, la misura risulta **Fallita**{.ui} e il messaggio di errore indica
quale limite è stato superato. La curva di trasferimento, ad esempio, porta il gate da -20 V a 20 V con i valori predefiniti,
quindi fallisce se la **Tensione massima**{.ui} del gate è sotto 20. Maggiori dettagli in [Una misura è fallita](problems.md#stopped).

??? note "Dettagli: quando un limite viene rifiutato"
    La **Tensione massima**{.ui} non può scendere sotto il valore a cui si trova il canale in quel momento, e finché il canale
    non è a zero non si può cancellare nessun limite. Durante una misura i limiti sono bloccati. Un numero che il campo non
    accetta non viene salvato, e la frase sotto il campo dice che cosa serve ("Serve un numero.", "Zero o più.",
    "Al massimo 60 s."). Le altre frasi:

    | Messaggio | Che cosa è successo | Che cosa fare |
    |---|---|---|
    | Sotto il valore attuale del canale (x). | La **Tensione massima**{.ui} è più bassa dell’uscita attuale del canale. | Portare prima il canale a zero o abbassarlo, oppure scrivere un massimo più alto. |
    | Portare prima le uscite a zero. | Mentre il canale non è a zero si sta cancellando un limite, cambiando il canale di un ruolo, togliendo o spostando canali di un elenco, oppure disconnettendo, sostituendo o rimuovendo lo strumento. | Premere **Tutte le uscite a 0 V**{.ui} e ripetere l’azione. |
    | Attendere che il canale raggiunga il valore. | Il canale è ancora in movimento (impostazione a mano, **Ferma**{.ui} o azzeramento), è in corso un azzeramento, oppure uno strumento si sta connettendo. | Attendere che il canale sia arrivato e ripetere l’azione. |

### Lavorare senza limiti {#no-limits}

Sulla scheda di un ruolo, **Lavora senza limiti…**{.ui} apre un avviso: senza limiti, NanoApp manderà al canale qualunque
tensione chieda l’esperimento, e in un unico salto. Con **Annulla**{.ui} o **Imposta limiti**{.ui} si torna indietro; accanto,
un pulsante grigio fa il conto alla rovescia ("Disponibile tra 7 s") e alla fine diventa **Lavora senza limiti**{.ui}.

![L’avviso che compare prima di lavorare senza limiti](../assets/pictures/bench-warning.png)

Da quel momento la scheda porta l’etichetta **Senza limiti (accettato)**{.ui}, la riga di stato lo segnala in ambra e
nell’elenco delle misure ogni misura fatta in queste condizioni è contrassegnata **Senza limiti**{.ui}.

??? note "Dettagli: quando finisce l’eccezione"
    L’eccezione decade quando si impostano tutti i limiti, quando il ruolo passa a un altro canale e quando si chiude il
    progetto. Dopo, se serve, va accettata di nuovo.

## Leggere il monitor {#monitor}

La parte bassa della scheda di un ruolo tiene sotto controllo il suo canale: **imposta** è l’ultima tensione che NanoApp vi ha
applicato, **misurato** è il valore letto dallo strumento. L’intestazione dice se il banco è pronto ("Pronto · limiti
impostati"); se non lo è, mostra **Non pronto**{.ui} seguito da tutti i motivi, separati da " · " ("Non pronto · gate non
ha limiti · smu1 non connesso"; "nessun canale scelto" è un altro motivo). La riga di stato, in fondo alla finestra,
elenca gli strumenti in uso con un colore: verde se sono connessi, ambra se c’è qualcosa da controllare, rosso se c’è un
problema. Segnala in ambra anche i ruoli accettati senza limiti ("gate: senza limiti (accettato)") e i canali che non
sono a zero ("gate a 2.000 V"; in rosso se quel canale non è in sicurezza).

??? note "Dettagli: l’intestazione e gli altri motivi di Non pronto"
    Se un canale non è a zero, l’intestazione lo dice per prima cosa ("Pronto · gate a 2.000 V · limiti impostati"); i canali
    lasciati accesi vengono contati ("Pronto · 1 canale lasciato acceso · limiti impostati"), e i ruoli accettati senza limiti
    compaiono come "senza limiti (accettato)" o "gate senza limiti". Sotto **imposta** e **misurato** una riga indica se il
    valore è **in diretta**, se lo strumento è **non connesso**, se il canale **va a** un valore o se è **impostato a** un
    valore. Gli altri motivi di Non pronto sono "in pausa per una misura", "una misura è in corso", "uscite a zero in corso",
    "gate non è a zero", "2 strumenti non raggiungibili" e "Sources richiede almeno 1".

Un canale si può anche impostare a mano, scrivendo una tensione in **Valore**{.ui} e premendo <kbd>↵</kbd> o
**Imposta**{.ui}. Anche in questo caso i limiti valgono: un valore oltre il massimo viene rifiutato
(**Oltre il limite di sicurezza**) e le variazioni grandi vengono eseguite a passi. Mentre il canale si sta muovendo,
**Ferma**{.ui} (o <kbd>Esc</kbd>, con il focus sulla scheda di quel canale) lo riporta a zero; durante un azzeramento
**Ferma**{.ui} non viene accettato.

## Un canale lasciato acceso {#kept}

Alla fine di un esperimento una sorgente può essere trattata in due modi: con **Azzera**{.ui} torna a 0 V, con
**Lascia acceso**{.ui} resta al valore a cui si trova, con l’uscita accesa, così da poter osservare il campione sotto il campo
applicato (si veda [il modulo](experiments.md#roles-card)). Vale quando la misura si conclude o viene fermata; una misura
che fallisce prova a portare a zero tutti i canali, anche quelli lasciati accesi.

In questo caso la riga del canale riporta in ambra **lasciato acceso a 0.500 V**. Le righe dei canali di strumenti con tipi
dichiarati e quelle dei ruoli con elenco hanno anche un pulsante **Azzera**{.ui}, che riporta il canale a 0 V a passi non
più ampi del **Salto massimo**{.ui}; è disattivato durante una misura e durante un azzeramento, e manca per i canali che
possono soltanto restare accesi. Sulla scheda di un ruolo, e per i canali di strumenti senza tipi come il source meter
simulato, la riga del monitor dice soltanto "lasciato acceso a 0.500 V": si usa [Tutte le uscite a 0 V](#zero).

Un canale lasciato acceso è riservato alla prima misura che lo sceglie, la quale parte dal valore a cui il canale era rimasto
(e lo annota nella registrazione). Qualsiasi altra misura viene rifiutata ("Sources 1 lasciato acceso a 0.500 V: azzerarlo
dal banco"), e lo stesso vale per una coda, finché il canale non viene azzerato. Nel frattempo il ruolo non può cambiare canale.

## Tutte le uscite a 0 V {#zero}

**Tutte le uscite a 0 V**{.ui}, in alto a destra, riporta a zero tutti i canali che si possono azzerare, a passi non più ampi
del **Salto massimo**{.ui}, e indica quanto tempo ci vorrà. I canali che possono soltanto restare accesi, come il riferimento
di un lock-in, vengono saltati.

La stessa cosa succede quando si esce da un progetto (**Uscite a zero in corso…**{.ui}). Se non si riesce a mettere in
sicurezza un canale, compare il pannello "Alcune uscite non sono a zero", con **Resta**{.ui}, **Riprova**{.ui} ed
**Esci comunque**{.ui}; quest’ultimo fa un ultimo tentativo di azzerare le uscite e poi rilascia gli strumenti così come sono,
quindi prima è bene controllare gli strumenti. NanoApp chiede inoltre conferma (**Uscire adesso?**{.ui}) quando è in corso
una misura, quando la coda è attiva o ha voci in attesa, quando gira un lavoro di un plugin o quando un canale è rimasto
acceso. Se restano soltanto canali accesi, **Esci**{.ui} li azzera e poi esce; con una misura in corso il pulsante si
chiama **Ferma ed esci**{.ui}, con un lavoro di un plugin **Esci comunque**{.ui}.

![Uscita da un progetto con un canale lasciato acceso](../assets/pictures/leaving-kept.png)

Finché c’è il rischio che un canale sia ancora sotto tensione, in tutte le sezioni del progetto compare l’avviso
**NON in sicurezza**. Si veda anche [Quando qualcosa va storto](problems.md#bench-problems).

Prossima pagina: [scegliere un esperimento](experiments.md).
