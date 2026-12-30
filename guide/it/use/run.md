# Eseguire una misura

Una misura è una singola prova: un esperimento avviato una volta, con i suoi parametri, i suoi dati, un grafico e un registro,
salvati in una cartella propria. Si fa dalla pagina dell’esperimento; conviene leggere prima [Esperimenti](experiments.md).

!!! abstract "In breve"
    **Avvia**{.ui} fa una misura; **Pausa**{.ui} e **Ferma**{.ui}, nella riga del titolo, agiscono al prossimo punto di controllo. **Aggiungi alla coda delle misure**{.ui}
    mette le misure in fila, e **Ripeti come serie…**{.ui} aggiunge una voce per ogni valore di un parametro. La **Coda misure** è un’unica lista, nella
    riga del titolo e nella barra laterale, qualunque sia la pagina. La coda prosegue quando una misura termina **Completata**
    e si ferma ai punti di attesa, a un problema e a una voce la cui misura è cambiata.

## Dare un nome alla misura {#details}

**Su questa misura**{.ui}, nella scheda dell’impostazione e seguito da **· facoltativo**{.ui}, ha tre campi, tutti facoltativi e tutti utili per le ricerche successive: **Nome**{.ui} (un nome breve, ad esempio
`S12`), **Campione**{.ui} (`chip 4`) e **Note**{.ui} (vengono salvate quando si esce dal campo). Si salvano con la misura e si possono modificare poi in Misure.

**Salvata come**{.ui} mostra il nome che avrà la cartella della misura: data e ora, esperimento, **Nome**{.ui} e i parametri che
l’esperimento inserisce nel nome. Prima dell’avvio data e ora sono scritte `AAAA-MM-GG_hhmmss`, ad esempio
`AAAA-MM-GG_hhmmss_transfer-curve_S12_vds=0.1V`, e la cartella prende il nome quando si preme **Avvia**{.ui}. Su una
misura fatta si vede il nome vero, ad esempio `2026-05-21_140213_transfer-curve_S12_vds=0.1V`, che non cambia più. Se il nome
è già preso, la cartella riceve ` (2)` dopo il nome.

## Avviare, mettere in pausa e fermare {#start-pause-stop}

1. Fare i collegamenti e compilare l’impostazione (si veda [La pagina dell’esperimento](experiments.md#page)). Se la misura non può partire,
   una riga accanto ad **Avvia**{.ui} ne spiega il motivo e può offrire **Vai agli strumenti**{.ui}, **Tutte le uscite a 0 V**{.ui},
   **Vai alla misura**{.ui} o **Prepara**{.ui}. Anche un canale [lasciato acceso](instruments.md#kept) da una misura precedente
   la rifiuta, a meno che l’esperimento non usi proprio quel canale: la misura lo riprende e parte dal valore che ha.
2. Premere **Avvia**{.ui} o <kbd>Ctrl ↵</kbd> (anche dentro **Note**{.ui}). Se l’esperimento ha un riepilogo, prima si apre
   **Prima di questa misura**{.ui} (si veda [Confermare prima della misura](experiments.md#before-run)). Finché la [coda](#queue) è
   attiva **Avvia**{.ui} è nascosto e <kbd>Ctrl ↵</kbd> viene rifiutato.

![Una misura in corso](../assets/pictures/run-running.png)

Mentre la misura va, **Collegamenti** e **Imposta la misura** si ripiegano in righe sottili sotto il titolo (**Bloccato durante la misura**{.ui}; solo le note restano modificabili), e lo stesso vale per gli
strumenti (**In una misura**{.ui}); la barra di stato mostra stato e tempo in ogni sezione ("In corso 00:38"). Un canale che la misura tiene è chiamato con il suo ruolo lì ("Drain a 0.100 V"), non con ciò a cui è collegato. Aperte con **Mostra**{.ui}, **Collegamenti** e **Imposta la misura** mostrano ciò con cui è stata avviata la misura in corso, canali compresi, non quello che hai scelto per la prossima.

In qualunque modo finisca la misura (l’esperimento arriva in fondo, **Ferma**{.ui} o un errore), NanoApp porta poi a zero ogni uscita.
Fa eccezione un canale che l’esperimento è scritto per lasciare acceso (**Lascia acceso**{.ui}): resta acceso, dov’è, dopo **Completata**{.ui}
e dopo **Fermata**{.ui}, e la riga dell’esito lo nomina ("gate lasciato acceso a 1.200 V"). **Tutte le uscite a 0 V**{.ui}
negli strumenti lo azzera in seguito. Dopo **Fallita**{.ui} non ci sono eccezioni: NanoApp cerca di portare a zero ogni
canale, anche quelli lasciati accesi.

La pagina di un altro esperimento resta libera, così si può preparare intanto la misura successiva. Il suo **Avvia**{.ui} diventa **Aggiungi alla coda delle misure**{.ui}:
mette in fila la misura perché segua, con i parametri mostrati.

```mermaid
flowchart LR
  A["Avvio"] --> B["In corso"]
  B <--> C["In pausa"]
  A & B & C -- Ferma --> E["Arresto"]
  A & B & C -- "l'esperimento finisce" --> F["Messa in sicurezza degli strumenti"]
  E --> F
  F --> D["Completata"]
  F --> G["Fermata"]
  F --> H["Fallita"]
```

- **Pausa**{.ui} (o <kbd>Spazio</kbd>, qualunque cosa sia selezionata, tranne un campo di testo o con una finestra o un menu aperti; anche con **Ferma**{.ui} della barra della misura selezionato. <kbd>Spazio</kbd> non preme mai **Avvia**{.ui} né **Ferma**{.ui}: un clic, oppure <kbd>↵</kbd>, tranne in **Prima di questa misura**{.ui}, dove serve <kbd>Ctrl ↵</kbd>) funziona solo mentre la
  misura è in corso. Ferma la misura al prossimo punto di controllo, cioè un punto in cui l’esperimento ha stabilito che si può
  aspettare in sicurezza. Gli strumenti restano dove sono. **Riprendi**{.ui} fa continuare.
- **Ferma**{.ui} (o <kbd>Ctrl .</kbd>) funziona mentre la misura parte, è in corso o è in pausa. Termina la misura al
  prossimo punto di controllo, e le uscite vengono portate a zero come descritto sopra. La misura finisce **Fermata**{.ui}, con i punti
  misurati fino a quel momento.
- **Completata**{.ui}: l’esperimento è arrivato alla fine. Il segnale diventa verde, accanto compaiono **Avvia di nuovo**{.ui} e **Apri in Misure**{.ui}, e le note si aprono alla scrittura; l’impostazione resta com’era, pronta da cambiare per rifare la misura. **Fallita**{.ui}: si veda [Una misura fallisce](#failed). Tutte e tre, come
  **Fermata**{.ui}, arrivano dopo la "Messa in sicurezza degli strumenti".

La misura continua anche se si lascia la pagina. In ogni altra schermata una barra in alto la mostra ("In corso: S12 · Curva di trasferimento", "47 di 81
punti · 00:38"; mentre la coda va, "Misura 2 di 5 · In corso: S12 · Curva di trasferimento"), con **Mostra**{.ui} per tornare e
**Ferma**{.ui}; <kbd>Ctrl .</kbd> la ferma da qualsiasi sezione. Anche il cercatore
(<kbd>Ctrl F</kbd>) elenca i comandi di pausa, arresto, coda ed esportazione.

Uscire dal progetto durante una misura chiede **Ferma ed esci**{.ui} o **Resta**{.ui}; se la misura non si ferma,
**Esci comunque**{.ui} termina la misura, porta a zero le sue uscite e chiude il progetto. Un’uscita che non si riesce a
rileggere può restare com’è: viene segnalata come non sicura.

## Leggere il grafico {#plot}

**In diretta**, il passo 3 della pagina, occupa il resto dell’altezza e non scorre mai. Il grafico disegna la misura punto per punto, con l’avanzamento, il tempo trascorso e, all’incirca, quello che manca. Quando la misura finisce, una riga
dice **Completata**{.ui}, **Fermata**{.ui} oppure, per una misura fallita, **Fermata da un errore**{.ui}. Continua con i punti,
la durata (solo per una misura conclusa), lo stato delle uscite ("uscite a zero", "gate lasciato acceso a 1.200 V", **NON in sicurezza**{.ui}
o "sicurezza non registrata") e quanto è stato esportato ("salvata come CSV e PNG", **Esportazione…**{.ui}). Per una misura fallita la riga indica le uscite
e "N punti salvati".

Sotto il grafico una riga mostra le **letture dal vivo**: per ogni canale in uso, il valore impostato e quello misurato, aggiornati mentre la misura va
("impostato 0.000 V · misurato 1.24 pA").

Puntando la curva, oppure facendo clic sul grafico e usando <kbd>←</kbd> <kbd>→</kbd>, si legge un punto.
**Scala logaritmica**{.ui} (<kbd>L</kbd>) mette l’asse verticale in scala logaritmica, utile per le correnti che coprono più
decadi. Il grafico non ha zoom. Un grafico che segue gli ultimi punti di una misura ha **Ultimi punti**{.ui} e il loro numero: attivo,
disegna solo quegli ultimi punti e scorre. Un grafico con un intervallo fisso lo mantiene anche quando dei punti cadono fuori; **Adatta ai dati**{.ui} (spento all’inizio, così l’intervallo vale) adatta invece l’asse ai dati, e una nota sotto il grafico conta i punti fuori, ad esempio «3 punti fuori dall’intervallo». Gli interruttori cambiano solo ciò che vedi. La griglia, gli assi e le linee dello zero sono disegnati dietro ai dati, quindi nessuna linea taglia mai una curva o un marcatore.

??? note "Dettagli: i tasti del grafico"
    <kbd>Home</kbd> e <kbd>Fine</kbd> vanno al primo e all’ultimo punto; <kbd>Esc</kbd> termina la lettura avviata con i tasti. Il grafico
    offre anche un asse orizzontale logaritmico; i due interruttori si chiamano **Asse y logaritmico**{.ui} e **Asse x logaritmico**{.ui}
    (<kbd>Maiusc L</kbd>).

### Più curve su un grafico {#curves}

Un esperimento può disegnare più curve sugli stessi assi, ad esempio la corrente di drain e quella di gate in funzione della tensione di gate, ciascuna
con il proprio nome nella **legenda** a destra.

![Due curve su un asse logaritmico, con la legenda a destra](../assets/pictures/run-curves.png)

Un clic su un nome (oppure <kbd>↑</kbd> <kbd>↓</kbd> e <kbd>↵</kbd>; anche <kbd>Spazio</kbd>, se nessuna misura è in corso) nasconde la sua curva; un altro clic la mostra di nuovo. Ogni curva viene
comunque misurata e salvata. <kbd>↑</kbd> <kbd>↓</kbd> sul grafico spostano la lettura da una curva all’altra.

### Una famiglia di curve {#families}

Una famiglia è una curva per ogni valore di un’altra colonna: la caratteristica di uscita di un transistor è la corrente di drain in funzione della
tensione di drain, una curva per ogni tensione di gate. NanoApp disegna una curva per ogni valore che incontra e la legenda le nomina
("Vg -10 V", "Vg -5 V", …).

![Una caratteristica di uscita: una curva per ogni tensione di gate, disegnata mentre la misura va](../assets/pictures/run-family.png)

Una famiglia tiene disegnata ogni curva, mentre la misura va e dopo (fino a 200; le altre vengono raccolte in un’unica curva grigia, **Altri**). Oltre le otto curve i colori ritornano, prima più scuri e poi più chiari.

### Una mappa {#maps}

Un esperimento che misura un valore su una griglia, come un segnale lock-in mentre si fanno variare gate e bias, produce una **mappa**: una
cella per ogni coppia di valori, colorata secondo il valore (barra dei colori a destra), che si riempie nell’ordine della misura.

![Una mappa che si riempie: barra dei colori a destra, scala dei colori sopra](../assets/pictures/run-map.png)

La **scala dei colori**: **Lineare**{.ui} divide l’intervallo in parti uguali; **Log**{.ui} va bene per valori su più decadi (le celle a zero o sotto sono
grigie e vengono contate); **Simmetrica**{.ui} mette lo zero a metà della barra, per valori con segno come X, Y o la fase. Puntando una cella,
oppure facendo clic sulla mappa e usando le frecce, la si legge. Una griglia di più di 4 000 000 celle in tutto (2000 × 2000) non viene disegnata («Questa griglia ha troppe celle da disegnare»), ma i dati vengono salvati.
Anche una mappa si esporta con **Esporta come PNG**{.ui}, esattamente come un grafico a linee (si veda [Esportare](runs.md#export)).

### Più grafici, in schede {#tabs}

Un esperimento può disegnare più grafici, ad esempio X, Y, R e fase come quattro mappe, indicati da schede sopra il grafico;
<kbd>Alt 1</kbd> … <kbd>Alt 9</kbd> ne scelgono uno.

## Leggere il registro {#log}

La scheda **Registro**{.ui}, l’ultima della pagina e senza numero, compare quando la misura parte e viene salvata con essa, quindi [Misure](runs.md#open) mostra il registro di una
misura vecchia. Ogni riga ha l’ora, chi ha parlato (`core` è NanoApp, `experiment` il codice proprio della misura) e le parole: ogni
cambio di stato, gli avvisi e gli errori. **Solo avvisi ed errori**{.ui} nasconde le altre righe. <kbd>Fine</kbd> salta in
fondo, <kbd>Ctrl C</kbd> copia le righe selezionate.

??? note "Dettagli: le righe di stato nel registro"
    Le righe di stato di NanoApp sono in inglese: "State: starting", "State: running", "State: paused", "State: stopping", "State: making
    safe", poi "State: done", "State: stopped" o "State: failed". Una misura fermata dall’utente registra "State: stopped", come dice la sua etichetta
    **Fermata**{.ui}.

## Una misura fallisce {#failed}

Una misura fallisce quando l’esperimento solleva un errore, il suo programma si ferma, uno strumento smette di rispondere o i dati non si possono
salvare. Fallisce anche quando un’uscita non si riesce a portare a zero alla fine: allora anche una misura fermata o conclusa è
**Fallita**{.ui} e **NON in sicurezza**{.ui}. NanoApp conserva ogni punto misurato e cerca di portare a zero ogni uscita, anche un canale
impostato su **Lascia acceso**{.ui}. Uno strumento che non riesce a raggiungere viene segnalato **NON in sicurezza**{.ui}. L’etichetta dice **Fallita**{.ui}.

![Una misura fallita](../assets/pictures/run-failed.png)

**Dettagli**{.ui} mostra l’errore, il file e la riga; **Copia i dettagli**{.ui} li mette negli appunti, da passare
a chi ha scritto l’esperimento.

Se un’uscita non si è potuta portare a zero, l’etichetta dice "Fallita · NON in sicurezza" e **NON in sicurezza**{.ui} compare in rosso nella riga
dell’esito, nel banner e negli strumenti. Prima si guarda lo strumento, poi si preme **Tutte le uscite a 0 V**{.ui}; si veda [Quando qualcosa non va](problems.md#run-problems).
Dopo un fallimento o un arresto si cambia l’impostazione e si preme di nuovo **Avvia**{.ui}.

## Dopo la misura {#after}

I dati vengono salvati mentre la misura va. Poi:

- **Esporta come…**{.ui} (<kbd>Ctrl E</kbd>) offre **Esporta come CSV**{.ui}, **Esporta come Feather**{.ui} ed
  **Esporta come PNG**{.ui}, che salva il grafico; i dettagli sono in [Esportare](runs.md#export);
- **Mostra nel gestore file**{.ui} apre la cartella della misura;
- **Apri in Misure**{.ui} la apre nell’[elenco delle misure](runs.md).

??? note "Dettagli: la cartella della misura e le esportazioni automatiche"
    La cartella contiene `run.json` (la registrazione), `points.jsonl`, `log.jsonl`, `inputs/` (una copia di ogni
    [parametro file](experiments.md#file)) e `exports/`.

    Per un nuovo utente **Dopo ogni misura si scrive anche**{.ui} nelle [Impostazioni](settings.md#settings) ha **CSV**{.ui} e **PNG**{.ui}
    attivi: la riga dell’esito dice "salvata come CSV e PNG" e `exports` contiene già `points.csv` e il grafico.
    Se poi si usa di nuovo **Esporta come…**{.ui}, il file scritto è `points (2).csv`, perché NanoApp non sovrascrive mai un file. Se gli interruttori sono spenti,
    non viene scritto nulla finché non si esporta.

## La coda delle misure {#queue}

La coda esegue le misure una dopo l’altra. Ogni voce è una copia dell’impostazione nel momento in cui è stata aggiunta; un punto di
attesa è una riga tra due voci in cui la coda si ferma.

```mermaid
flowchart LR
  subgraph Q["Coda misure · 3 in attesa"]
    A["Voce 1"] --> B["Voce 2"] --> H["Attendi qui"]:::queue --> C["Voce 3"]
  end
  Q --> R["Misura"]
  classDef queue fill:#d9770626,stroke:#c27a0e
```

### Dov’è la coda {#queue-where}

La coda ha un’unica lista, uguale ovunque. Ogni volta che contiene qualcosa la si vede due volte:

- nella **riga del titolo**, un segnale, **Coda misure · 2 di 5 · 3 in attesa**, in ogni pagina;
- nella **barra laterale**, sotto i tre passi, la riga **Coda misure · 2 di 5** (oppure «3 in attesa» prima che parta la prima misura). Sotto i 1100 px circa
  la barra laterale si riduce alle tre icone e la riga diventa solo «2 di 5».

Un clic sul segnale o sulla riga apre la lista, che mostra la misura in corso, quelle fatte e quelle in attesa, ciascuna con i
pulsanti per spostarla e rimuoverla. <kbd>Esc</kbd> la chiude. La lista ha anche **Attendi dopo questa misura**{.ui} e **Aggiungi un'altra misura…**{.ui}.

![La lista della coda delle misure: una misura in corso, due in attesa, un’attesa tra loro](../assets/pictures/queue.png)

### Aggiungere misure alla coda {#queue-add}

1. Fare l’impostazione e premere **Aggiungi alla coda delle misure**{.ui} (<kbd>Ctrl Maiusc ↵</kbd>), in fondo a **Imposta la misura**.
2. Cambiare l’impostazione e aggiungere di nuovo. La lista mostra ogni voce con ciò che la distingue da quella
   prima («vds = 0.2 V») e il conteggio (**3 in attesa**). Una misura in attesa mantiene i canali con cui è stata aggiunta: quando non sono più quelli confermati per il suo esperimento, la sua riga li indica.
3. Premere **Esegui la coda**{.ui}, mostrato quando nessuna misura è in corso.

Dopo ogni misura terminata **Completata**, parte la voce successiva («Misura 2 di 5»). Si possono aggiungere voci anche mentre la coda è attiva.
<kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd> spostano una voce, <kbd>Canc</kbd> la elimina, <kbd>↵</kbd> (o **Modifica**{.ui}) la riporta
nell’impostazione per cambiarla e aggiungerla di nuovo. Mentre una misura è in corso l’impostazione è bloccata, quindi la voce resta dov’è. Un passo di una serie sulla temperatura non si può modificare, perché l’impostazione non contiene una temperatura: rimuoverlo e aggiungere di nuovo la serie. Se l’impostazione rifiuta una voce, non sempre si può rimetterla a posto: «La voce non si è potuta rimettere
in coda ed è andata persa» significa che è sparita e va aggiunta di nuovo dalla pagina.

Il [riepilogo](experiments.md#before-run) di un esperimento viene fatto quando si aggiunge la voce, quindi la coda non si ferma a
chiedere; compare sotto la voce e va nella registrazione della misura. Prima che una voce parta, la coda interroga di nuovo
l’esperimento: si veda [Quando la coda aspetta](#hold).

![Una coda le cui voci conservano i riepiloghi](../assets/pictures/queue-confirm.png)

### Accodare una misura mentre un’altra è in corso {#queue-during}

Non occorre aspettare la fine di una misura per preparare la successiva. Ci sono tre modi:

- **＋ Accoda un'altra misura**{.ui}, sulla riga ripiegata **Imposta la misura** della pagina in corso, apre subito sotto una **copia
  modificabile** della prossima misura. È ambra e mostra «prima …» accanto a ogni valore cambiato. Non viene accodato nulla finché non si preme **＋ Aggiungi alla coda delle misure**{.ui}
  al suo interno; **Annulla**{.ui} la chiude. Se i collegamenti di questa copia non sono confermati, **Apri il pannello della prossima misura**{.ui} porta alla loro scheda e a **Conferma i collegamenti**{.ui}.
- **Aggiungi un'altra misura…**{.ui} nella lista della coda, da qualsiasi pagina, apre un pannello laterale, «Prossima misura · Curva di trasferimento», sulla metà destra della finestra (su tutta
  la pagina in una finestra stretta). Ha una casella per scegliere l’esperimento, la stessa scheda **Collegamenti**{.ui} della pagina, la stessa impostazione e **Aggiungi alla coda delle misure**{.ui}, che aspetta che i collegamenti mostrati lì siano confermati.
- Nella pagina di un altro esperimento, mentre una misura è in corso, il pulsante principale diventa **Aggiungi alla coda delle misure**{.ui} al posto di Avvia.

La misura di un altro esperimento, aggiunta mentre una misura è in corso, parte da sola quando questa termina **Completata**. Aspetta invece
**Esegui la coda**{.ui} se quella in corso viene fermata o non riesce, o se altre misure erano già in attesa. Un’altra misura dell’esperimento
in corso aspetta sempre **Esegui la coda**{.ui}.

### Una voce per ogni valore {#series}

**Ripeti come serie…**{.ui} misura la stessa cosa con più valori di un parametro. Il pulsante è spento se l’esperimento non ha parametri numerici.

```mermaid
flowchart LR
  S["Serie: vds = 0.1, 0.2, 0.5"]:::queue --> A["Voce · vds = 0.1 V"]
  S --> B["Voce · vds = 0.2 V"]
  S --> C["Voce · vds = 0.5 V"]
  classDef queue fill:#d9770626,stroke:#c27a0e
```

1. Scegliere il **Parametro**{.ui}. L’elenco contiene i parametri numerici dell’esperimento (numero e numero intero); i campi
   delle righe dei canali, come l’**Inizio** di una sorgente, non vengono proposti.
2. Scrivere i **Valori**{.ui}: un elenco, `0.1, 0.2, 0.5` (separato da `;` dove si usa la virgola decimale), oppure un intervallo
   `0.1:0.5:0.1` (da, a, passo). L’ultimo valore è incluso solo se i passi lo raggiungono esattamente: `0.1:0.5:0.15` dà 0.1, 0.25
   e 0.4. Una riga sotto il campo dice quante misure ne escono (al massimo 200), oppure che cosa non va.
3. Premere **Aggiungi**{.ui}, attivo solo finché la riga non mostra problemi. La finestra si chiude. Se l’esperimento o gli strumenti
   rifiutano comunque un valore, la pagina mostra «Non è stato possibile aggiungere la serie: …» e non viene aggiunto nulla: una serie entra tutta o niente.

**Attesa tra una misura e l’altra**{.ui} (spenta all’inizio) mette un punto di attesa tra ogni coppia di misure: misura, attesa, misura, attesa, misura.

![Una serie che aspetta l’utente](../assets/pictures/series-wait.png)

### Ripetere come serie delle misure già in coda {#series-repeat}

**Ripeti come serie…**{.ui} nella pagina ripete l’impostazione che si ha davanti. La ripetizione di misure già in coda, anche di più esperimenti
insieme, produce una serie di misure in coda: le voci vengono compilate nel modo solito e aggiunte, quindi non si apre una seconda
impostazione.

1. Scegliere le misure. Un clic ne sceglie una, poi <kbd>Maiusc</kbd> e clic su un’altra prende tutte quelle in mezzo, oppure <kbd>Ctrl</kbd> e clic
   aggiunge o toglie una sola. Dalla tastiera, <kbd>Maiusc ↑</kbd> <kbd>Maiusc ↓</kbd> estendono la scelta e <kbd>Ctrl A</kbd>
   prende ogni misura in attesa. Un punto di attesa non viene mai scelto, e un clic semplice torna a una sola misura.
2. Premere <kbd>S</kbd>, oppure scegliere **Ripeti come serie…**{.ui} nel menu **⋯** di una misura scelta. Senza una scelta, ripete la
   misura su cui ci si trova.
3. La finestra è quella di **Ripeti come serie…**{.ui}. L’elenco **Parametro**{.ui} propone i valori che ogni misura scelta ha (ad
   esempio `vds` della curva di uscita e della curva di trasferimento), e **Temperatura** quando gli strumenti hanno un controllore di
   temperatura. **Valori**{.ui} e **Aggiungi**{.ui} funzionano come sopra.
4. Le misure scelte vengono sostituite da un blocco per ogni valore, in ordine: le misure A e B su 0.1 e 0.2 diventano A a
   0.1, B a 0.1, A a 0.2, B a 0.2. La riga sotto il campo conta entrambi i numeri («Sono 4 misure in 2 passi: 0.1, 0.2»), e una
   serie contiene al massimo 200 misure in tutto.

**Attesa tra un passo e l’altro**{.ui} mette un punto di attesa tra i blocchi (si chiama **Attesa tra una misura e l’altra**{.ui} quando ogni
blocco è una sola misura).

Nella lista le righe restano righe normali (spostare, modificare, rimuovere, punti di attesa). Ogni serie ha una fascia accanto alle sue righe e
un’intestazione sopra, «Serie 1 · passo 3 di 30, 80 K». **Rimuovi**{.ui} nel menu **⋯** dell’intestazione toglie le righe di quella
serie ancora in attesa; una misura in corso non viene toccata.

### Una serie sulla temperatura {#series-temperature}

Con il parametro **Temperatura**, la finestra chiede anche che cosa aspetta ogni passo: la **Tolleranza (K)**{.ui} (in K, 0,1 di base),
la **Permanenza (s)**{.ui} (in s, 60) e il **Tempo massimo (s)**{.ui} (in s, 1800, cioè 30 minuti), che deve superare la permanenza. Appartengono alla serie.

La finestra ha anche una riga **Controllore**: il controllore di temperatura che la serie comanda. Si sceglie e si conferma come
ogni [collegamento](experiments.md) di una misura: scegliere il canale e premere **Conferma i collegamenti**{.ui}; fino ad allora
**Aggiungi**{.ui} resta spento, anche quando c’è un solo controllore. La scelta è salvata nel progetto, per ogni esperimento. Un controllore
sostituito da un altro strumento va confermato di nuovo, e un passo già in coda non comanda quello nuovo. Un canale senza i suoi
limiti è segnalato sulla riga, come in una misura: **Aggiungi**{.ui} resta spento finché non si impostano nella pagina Strumenti,
o si accetta di lavorare senza.
Ogni passo porta prima il controllore al valore del passo, alla **Velocità massima**{.ui} del suo canale e mai oltre la sua
**Temperatura massima**{.ui}, e legge la temperatura circa una volta al secondo. Le misure del passo partono quando la temperatura impostata è arrivata al valore e quella letta
è rimasta entro la tolleranza dal valore per tutta la permanenza; se ne esce, il conteggio ricomincia. Mentre aspetta, la coda lo dice
(«Verso 80 K: ora 79,6 K»). Per l’attesa non si crea nessuna misura né cartella. Il controllore resta su quel valore durante le
misure del passo, anche con una coda in attesa o fermata e dopo la serie, finché lo si cambia o lo si azzera dagli strumenti (si veda
[Un canale lasciato acceso](instruments.md#kept)).

**Ferma**{.ui} funziona anche durante l’attesa: la temperatura impostata resta dov’è, anche a metà strada, e la coda va in attesa con la prima misura del passo ancora in coda
(anche **Svuota la coda**{.ui} lascia la temperatura impostata dov’è); **Attendi dopo questa misura**{.ui} fa aspettare la coda quando quella misura è finita.
Se la temperatura non si stabilizza entro il tempo massimo, la coda aspetta come per una misura fallita (si veda [Quando la coda aspetta](#hold))
e dice «79,2 K, non entro 0,1 K da 80 K dopo 30 min»; le misure di quel passo restano in coda.
**Continua**{.ui} imposta di nuovo il controllore e riaspetta; **Rimuovi**{.ui} toglie una misura dalla coda, e
le altre misure dello stesso passo aspettano comunque la sua temperatura. La permanenza si ripete solo se la temperatura se ne è allontanata, o se qualcuno ha impostato il controllore nel frattempo.
Se qualcuno lo imposta, lo ferma o lo ricollega mentre la coda aspetta la temperatura, se rifiuta un valore, o se si preme **Tutte le uscite a 0 V**{.ui}, la coda va in attesa.

In [Misure](runs.md) una misura di una serie indica il suo posto nell’etichetta, «Serie, passo 3 di 30, 80 K». Selezionandole e
premendo <kbd>C</kbd> si [confrontano](analyse.md#compare): una curva per ogni passo, colorata secondo il valore del passo.

### Quando la coda aspetta {#hold}

La coda prosegue solo dopo una misura terminata **Completata**. Al turno di una voce controlla che gli strumenti siano pronti, che il modulo sia
ancora valido e che il riepilogo sia quello conservato quando la voce è stata aggiunta.

```mermaid
flowchart LR
  T["Turno della voce"] --> B{"Strumenti pronti, modulo valido?"}
  B -- sì --> S{"Riepilogo uguale?"}
  S -- sì --> G["La misura parte"]
  B -- no --> W["La coda aspetta"]:::queue
  S -- no --> W
  classDef queue fill:#d9770626,stroke:#c27a0e
```

La coda aspetta, e ne dice il motivo in ambra o in rosso, dopo una misura fermata (**Fermata a mano**), fallita (**Fallita: …**) o terminata
**NON in sicurezza**; quando la voce successiva non può partire (**Non si può avviare**); a un punto di attesa (**In attesa qui, come richiesto**); e quando il
riepilogo è diverso da quello conservato (**Quello che verrebbe eseguito è cambiato da quando è in coda**, con le righe «Prima: …» e «Ora: …»).

Non viene scartato nulla. Mentre la coda aspetta, la lista offre **Continua**{.ui} e **Svuota la coda**{.ui}. **Continua**{.ui}
controlla di nuovo gli strumenti e fa partire la voce successiva. Se aspettava perché il riepilogo è diverso, **Continua**{.ui} accetta anche
le righe mostrate: la misura parte con quelle, che finiscono nel suo record. Se cambiano ancora, la coda aspetta di nuovo. **Svuota la coda**{.ui} scarta le misure in attesa e i punti di attesa. Quando in attesa c’è più di una misura chiede prima conferma («2 misure
in attesa verranno scartate»; **Tienila**{.ui} annulla); una sola viene tolta subito. Una misura in corso non viene toccata, e la
coda si spegne quando finisce. Uscire dal progetto spegne la coda e ne scarta le voci.

### Punti di attesa {#hold-points}

Un punto di attesa è una riga, **Attendi qui**{.ui}, tra due voci. La coda si ferma lì e prosegue con **Continua**{.ui},
che toglie anche il punto di attesa.

![Una coda con due punti di attesa](../assets/pictures/queue-holds.png)

- <kbd>H</kbd> su una voce, oppure **Attendi prima di questa misura**{.ui} nel suo menu **⋯**, mette un punto di attesa prima di essa; di nuovo <kbd>H</kbd>
  o **Togli l’attesa prima di questa misura**{.ui} lo toglie.
- Mentre una misura della coda è in corso e almeno una aspetta, **Attendi dopo questa misura**{.ui} (<kbd>Ctrl H</kbd>), nella riga del titolo o nella lista, ne mette una prima della misura
  successiva. La pagina dice allora «Attesa dopo la misura 2 di 5», e **Annulla**{.ui} (di nuovo <kbd>Ctrl H</kbd>) la toglie.

??? note "Dettagli: i punti di attesa"
    Un punto di attesa si sposta e si toglie come una voce (<kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd>, <kbd>Canc</kbd> o il suo **×**). Non è una
    misura, quindi **3 in attesa** non lo conta. Due non stanno mai affiancati, e spariscono quando nessuna misura aspetta.
    Una misura spostata si scambia di posto con quella vicina; i punti di attesa restano dove sono.

### Sapere quando la coda aspetta mentre si è lontani {#queue-tells}

Ogni volta che la coda aspetta, il titolo della finestra comincia con «In attesa · » e la voce nella barra delle applicazioni chiede attenzione. Una notifica
dice che cosa è successo («Coda in attesa», «La misura 3 di 5 attende. In attesa qui, come richiesto.»); non viene inviata mentre NanoApp è la
finestra in primo piano. Quando una coda di almeno due misure finisce, una notifica «Coda finita» («5 misure») segue allo stesso
modo, a meno che la coda sia stata svuotata con **Svuota la coda**{.ui}. Una misura singola non viene annunciata. Mentre una coda va il
titolo comincia con «Misura 2 di 5 · », e con «In pausa · » quando è in pausa.

**Avviso quando la coda si mette in attesa o finisce**{.ui} nelle [Impostazioni](settings.md#settings) spegne la notifica; il titolo e la
barra delle applicazioni cambiano comunque.

Prossimo passo: [vedere le proprie misure](runs.md).
