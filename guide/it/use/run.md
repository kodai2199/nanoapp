# Eseguire una misura

Ogni volta che si avvia un esperimento nasce una misura: NanoApp ne conserva in una cartella dedicata i parametri impostati, i dati
raccolti, il grafico e il registro. Le misure si avviano dalla pagina dell’esperimento; il modulo da compilare è descritto in
[Esperimenti](experiments.md), che conviene leggere prima.

!!! abstract "In breve"
    Con **Avvia**{.ui} parte la misura; **Pausa**{.ui} e **Ferma**{.ui} hanno effetto al successivo punto di controllo
    dell’esperimento. Per eseguire più misure di seguito si usa **Aggiungi alla coda**{.ui}, mentre **Aggiungi una serie…**{.ui}
    crea una voce per ciascun valore di un parametro. Dopo ogni misura **Completata** la coda passa da sola alla voce
    successiva; si ferma invece ad aspettare in tre casi: a un punto di attesa, dopo un problema e quando, nel frattempo, è
    cambiato quello che la voce dovrebbe eseguire.

## Dare un nome alla misura {#details}

In **Dettagli (facoltativi)**{.ui} ci sono tre campi, nessuno obbligatorio, il cui contenuto si potrà poi cercare.
**Nome**{.ui} è un nome breve come `S12`, **Campione**{.ui} indica il campione (`chip 4`) e le **Note**{.ui} vengono salvate
appena si esce dal campo.

**Salvata come**{.ui} indica il nome che avrà la cartella della misura: data e ora, nome dell’esperimento, **Nome**{.ui}
e parametri che l’esperimento sceglie di riportarvi. Prima dell’avvio data e ora compaiono come `YYYY-MM-DD_hhmmss`, ad esempio
`YYYY-MM-DD_hhmmss_transfer-curve_S12_vds=0.1V`, perché la cartella prende il nome quando si preme **Avvia**{.ui}. Da quel
momento compare il nome vero, ad esempio `2026-05-21_140213_transfer-curve_S12_vds=0.1V`, che non cambia più. Se esiste già una
cartella con quel nome, al nome si aggiunge ` (2)`.

## Avviare, mettere in pausa e fermare {#start-pause-stop}

1. Compilare il modulo. Se la misura non può partire, una riga rossa sotto **Avvia**{.ui} ne spiega il motivo e, a seconda del
   caso, propone **Vai al banco di misura**{.ui}, **Tutte le uscite a 0 V**{.ui}, **Vai alla misura**{.ui} o **Prepara**{.ui}.
   Anche un canale [lasciato acceso](bench.md#kept) da una misura precedente impedisce la partenza, a meno che l’esperimento
   non usi proprio quel canale: in tal caso la misura lo riprende e parte dal valore che ha.
2. Premere **Avvia**{.ui} o <kbd>Ctrl ↵</kbd>, che funziona anche mentre si scrive nelle **Note**{.ui}. Se l’esperimento
   prevede un riepilogo, compare per prima cosa la finestra **Prima di questa misura**{.ui}, descritta in
   [Confermare prima della misura](experiments.md#before-run). Finché la [coda](#queue) è attiva, **Avvia**{.ui} è nascosto e
   <kbd>Ctrl ↵</kbd> viene rifiutato.

![Una misura in corso](../assets/pictures/run-running.png)

Finché la misura è in corso, il suo modulo resta bloccato (**Bloccato durante la misura**{.ui}) e si possono modificare
solo le note. Il modulo di un altro esperimento resta libero, per preparare la misura successiva: **Avvia**{.ui} aspetta la
fine di quella in corso, mentre **Aggiungi alla coda**{.ui} (o <kbd>Ctrl ↵</kbd>) la mette in coda con i parametri mostrati.
È bloccato anche il banco, che mostra **In una misura**{.ui}, e in ogni sezione la riga di stato riporta lo stato della
misura e il tempo ("In corso: 00:38").

Comunque finisca una misura (l’esperimento arriva in fondo, si preme **Ferma**{.ui} o c’è un errore), NanoApp porta a zero tutte
le uscite. Fa eccezione il canale la cui opzione **Alla fine**{.ui} è **Lascia acceso**{.ui}: resta acceso così com’è dopo
una misura **Completata**{.ui} o **Fermata**{.ui}, e la riga del risultato lo nomina ("gate
lasciato acceso a 1.200 V"). Per azzerarlo in seguito si usa **Tutte le uscite a 0 V**{.ui} sul banco. Dopo una misura
**Fallita**{.ui} non ci sono eccezioni: NanoApp prova a portare a zero tutti i canali, anche quelli lasciati accesi.

```mermaid
flowchart LR
  A["Avvio"] --> B["In corso"]
  B <--> C["In pausa"]
  A & B & C -- Ferma --> E["Arresto"]
  A & B & C -- "l’esperimento termina" --> F["Messa in sicurezza degli strumenti"]
  E --> F
  F --> D["Completata"]
  F --> G["Fermata"]
  F --> H["Fallita"]
```

- **Pausa**{.ui} (o <kbd>Spazio</kbd>, se il cursore non è in un campo di testo come le **Note**{.ui}) funziona solo mentre la
  misura è in corso: la sospende al successivo punto di controllo, cioè in un punto in cui l’esperimento ha stabilito che si
  può aspettare senza rischi. Gli strumenti restano nello stato in cui si trovano, e con **Riprendi**{.ui} la misura prosegue.
- **Ferma**{.ui} (o <kbd>Ctrl .</kbd>) si può usare durante l’avvio, in corso e in pausa. Conclude la misura al successivo
  punto di controllo e le uscite vengono portate a zero come descritto sopra. La misura risulta **Fermata**{.ui} e conserva i
  punti raccolti fino a quel momento.
- Una misura **Completata**{.ui} è arrivata alla fine dell’esperimento; il caso di una misura **Fallita**{.ui} è descritto in
  [Se una misura non va a buon fine](#failed). Anche queste due, come **Fermata**{.ui}, passano prima dalla "Messa in
  sicurezza degli strumenti".

La misura continua anche se si lascia la sua pagina. In ogni altra schermata una barra in cima ne mostra l’andamento ("In
corso: S12 · Curva di trasferimento", "47 di 81 punti · 00:38"; con una coda in esecuzione, "Misura 2 di 5 · In corso: S12 ·
Curva di trasferimento"), con **Mostra**{.ui} per tornarci e **Ferma**{.ui} per fermarla; <kbd>Ctrl .</kbd> la ferma da
qualsiasi sezione. Anche il campo di ricerca (<kbd>Ctrl F</kbd>) elenca i comandi per mettere in pausa, fermare, gestire la
coda ed esportare.

Se si esce dal progetto mentre una misura è in corso, NanoApp chiede di scegliere tra **Ferma ed esci**{.ui} e **Resta**{.ui}.
Quando la misura non riesce a terminare, **Esci comunque**{.ui} chiude lo stesso il progetto, ma gli strumenti potrebbero
restare come sono.

## Leggere il grafico {#plot}

Il grafico mostra la misura punto per punto, accompagnato dall’avanzamento, dal tempo trascorso e da una stima del tempo che
manca. A misura finita, una riga riporta l’esito (**Completata**{.ui}, **Fermata**{.ui} oppure, se la misura è fallita,
**Fermata da un errore**{.ui}) e prosegue con il numero di punti, la durata (solo per una misura arrivata in fondo), lo stato
delle uscite ("uscite a zero", "gate lasciato acceso a 1.200 V", **NON in sicurezza**{.ui} o "sicurezza non registrata") e
quanto è stato esportato ("salvata come CSV e PNG", "Esportazione…"). Per una misura fallita la riga indica le uscite e "N punti
salvati".

Un punto si legge passando con il mouse sulla curva, oppure facendo clic sul grafico e spostandosi con <kbd>←</kbd>
<kbd>→</kbd>. Con **Scala logaritmica**{.ui} (<kbd>L</kbd>) l’asse verticale diventa logaritmico, cosa utile per correnti che
coprono più decadi. Il grafico non si può ingrandire.

??? note "Dettagli: i tasti del grafico"
    <kbd>Home</kbd> e <kbd>End</kbd> portano al primo e all’ultimo punto, mentre <kbd>Esc</kbd> chiude una lettura iniziata con
    i tasti. Se il grafico permette di rendere logaritmico anche l’asse orizzontale, i comandi diventano
    **Asse y logaritmico**{.ui} e **Asse x logaritmico**{.ui} (<kbd>Shift L</kbd>).

### Più curve su un grafico {#curves}

Un esperimento può tracciare più curve sugli stessi assi, come la corrente di drain e quella di gate in funzione della tensione
di gate. Il nome di ciascuna curva compare nella **legenda** a destra.

![Due curve su un asse logaritmico, con la legenda a destra](../assets/pictures/run-curves.png)

Un clic su un nome (oppure <kbd>↑</kbd> <kbd>↓</kbd> e <kbd>Spazio</kbd>) nasconde la curva corrispondente, e un secondo clic
la fa ricomparire. Le curve nascoste vengono comunque misurate e salvate. Sul grafico, invece, <kbd>↑</kbd> <kbd>↓</kbd>
spostano la lettura da una curva all’altra.

### Una famiglia di curve {#families}

Si parla di famiglia quando si traccia una curva per ogni valore di un’altra colonna. Un esempio è la caratteristica di uscita
di un transistor: la corrente di drain in funzione della tensione di drain, con una curva per ciascuna tensione di gate. NanoApp
aggiunge una curva per ogni nuovo valore che incontra, e la legenda le distingue per valore ("Vg -10 V", "Vg -5 V", …).

![Una caratteristica di uscita: una curva per ogni tensione di gate, disegnata mentre la misura va](../assets/pictures/run-family.png)

Una famiglia mostra al massimo 24 curve: quelle in più vengono raccolte in un’unica curva grigia, **Altri**. Mentre la misura va, una famiglia con più di 24 valori mostra solo le ultime 20 curve, così la riga in
corso resta in vista; a misura finita il grafico torna alla regola qui sopra, con tutte le curve misurate.

### Una mappa {#maps}

Quando un esperimento misura una grandezza su una griglia, come il segnale di un lock-in mentre si variano gate e bias, il
risultato è una **mappa**. Ogni cella corrisponde a una coppia di valori e prende il colore della grandezza misurata, secondo la
barra dei colori a destra; le celle si riempiono nell’ordine in cui vengono misurate.

![Una mappa che si riempie: la barra dei colori a destra, la scala dei colori sopra](../assets/pictures/run-map.png)

Per la **Scala dei colori** ci sono tre possibilità. **Lineare**{.ui} divide l’intervallo in parti uguali; **Log**{.ui} è
adatta a valori che coprono più decadi, e in questo caso le celle a zero o negative diventano grigie e vengono contate;
**Simmetrica**{.ui} mette lo zero al centro della barra, per grandezze con segno come X, Y o una fase.

Una cella si legge puntandola con il mouse, oppure facendo clic sulla mappa e muovendosi con i tasti freccia. Una griglia con
più di 4 000 000 di celle in tutto (2000 × 2000) non viene disegnata ("Questa griglia ha troppe celle da disegnare"), ma i dati vengono
salvati lo stesso. Anche una mappa si esporta con **Esporta come PNG**{.ui}, esattamente come un grafico a linee (si veda
[Esportare](runs.md#export)).

### Più grafici in schede {#tabs}

Un esperimento può produrre più grafici, ad esempio X, Y, R e la fase come quattro mappe distinte. In questo caso sopra il
grafico compare una scheda per ciascuno, e con i tasti da <kbd>Alt 1</kbd> a <kbd>Alt 9</kbd> si sceglie quale mostrare.

## Leggere il registro {#log}

Il **Registro**{.ui} compare quando la misura parte e viene salvato insieme alla misura, per cui anche il registro di una misura
vecchia si può rileggere dalla sezione [Misure](runs.md#open). Ogni riga riporta l’ora, chi l’ha scritta (`core` è NanoApp,
`experiment` il codice dell’esperimento) e il messaggio. Nel registro finiscono tutti i cambi di stato, gli avvisi e gli errori;
con **Solo avvisi ed errori**{.ui} si nascondono le altre righe. <kbd>End</kbd> porta in fondo e <kbd>Ctrl C</kbd> copia le
righe selezionate.

??? note "Dettagli: le righe di stato nel registro"
    Le righe di stato di NanoApp restano in inglese: "State: starting", "State: running", "State: paused", "State: stopping",
    "State: making safe" e infine "State: done", "State: stopped" o "State: failed". Una misura fermata compare nel registro
    come "State: stopped"; la sua etichetta dice **Fermata**{.ui}.

## Se una misura non va a buon fine {#failed}

Una misura fallisce quando l’esperimento si interrompe per un errore, quando il suo programma si chiude, quando uno strumento
smette di rispondere o quando i dati non si riescono a salvare. Fallisce anche se alla fine un’uscita non si riesce a portare a
zero: in quel caso perfino una misura fermata o già conclusa risulta **Fallita**{.ui} e **NON in sicurezza**{.ui}. NanoApp
conserva tutti i punti già misurati e prova a portare a zero tutte le uscite, anche un canale impostato su **Lascia acceso**{.ui}. Uno strumento
che non riesce a raggiungere risulta **NON in sicurezza**{.ui}. L’etichetta della misura è **Fallita**{.ui}.

![Una misura fallita](../assets/pictures/run-failed.png)

**Dettagli**{.ui} mostra l’errore insieme al file e alla riga in cui si è verificato, mentre **Copia i dettagli**{.ui} li copia
negli appunti, così da poterli passare a chi ha scritto l’esperimento.

Se un’uscita non è stata portata a zero, l’etichetta diventa "Fallita · NON in sicurezza" e **NON in sicurezza**{.ui} compare
in rosso nella riga del risultato, in un avviso e sul banco. In questo caso occorre controllare prima lo strumento e solo dopo
premere **Tutte le uscite a 0 V**{.ui}, come spiegato in [Quando qualcosa va storto](problems.md#run-problems). Dopo un
fallimento o un arresto si può modificare il modulo e premere di nuovo **Avvia**{.ui}.

## A misura conclusa {#after}

I dati vengono salvati man mano che la misura procede. Alla fine sono disponibili tre comandi:

- **Esporta come…**{.ui} (<kbd>Ctrl E</kbd>) offre **Esporta come CSV**{.ui}, **Esporta come Feather**{.ui} ed
  **Esporta come PNG**{.ui}, che salva il grafico; i dettagli sono in [Esportare](runs.md#export);
- **Mostra nel gestore file**{.ui} apre la cartella della misura;
- **Apri in Misure**{.ui} apre la misura nell’[elenco delle misure](runs.md).

??? note "Dettagli: la cartella della misura e le esportazioni automatiche"
    La cartella contiene `run.json` (la registrazione della misura), `points.jsonl`, `log.jsonl`, `inputs/` (una copia di ogni
    [parametro file](experiments.md#file)) ed `exports/`.

    Per un utente nuovo, l’opzione **Dopo ogni misura si scrive anche**{.ui} nelle [Impostazioni](settings.md#settings) ha già
    attivi **CSV**{.ui} e **PNG**{.ui}: la riga del risultato riporta quindi "salvata come CSV e PNG", e in `exports` ci sono
    già `points.csv` e il grafico. Se poi si usa di nuovo **Esporta come…**{.ui}, il file scritto è `points (2).csv`, perché
    NanoApp non sovrascrive mai un file. Con gli interruttori spenti, invece, lì non viene scritto nulla finché non si esporta.

## Mettere le misure in coda {#queue}

La coda serve a eseguire più misure una dopo l’altra. Ogni voce è una copia del modulo così com’era quando è stata aggiunta.
Tra due voci può esserci un punto di attesa, cioè una riga in cui la coda si ferma ad aspettare.

```mermaid
flowchart LR
  subgraph Q["Coda · 3 in attesa"]
    A["Voce 1"] --> B["Voce 2"] --> H["Attendi qui"]:::queue --> C["Voce 3"]
  end
  Q --> R["Misura"]
  classDef queue fill:#d9770626,stroke:#c27a0e
```

1. Compilare il modulo e premere **Aggiungi alla coda**{.ui} (<kbd>Ctrl Shift ↵</kbd>), che si trova sotto
   **Più di una misura?**{.ui}.
2. Modificare il modulo e aggiungere un’altra voce. La **Coda**{.ui} elenca le voci in ordine, indica per ciascuna che cosa
   cambia rispetto alla precedente ("vds = 0.2 V") e riporta quante sono in attesa (**3 in attesa**).
3. Premere **Esegui la coda**{.ui}, che compare quando non ci sono misure in corso.

![Una coda di misure](../assets/pictures/queue.png)

Ogni volta che una misura si conclude con esito **Completata**, parte la voce successiva ("Misura 2 di 5"), e anche con la coda
in esecuzione si possono aggiungere altre voci. <kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd> spostano una voce e <kbd>Canc</kbd> la toglie
dalla coda; con <kbd>↵</kbd> (o **Modifica**{.ui}) la voce torna invece nel modulo, dove si può cambiare e poi aggiungere di
nuovo. Durante una misura il modulo è bloccato: la voce resta dov’è e la pagina dice "Non si può modificare durante una misura:
il modulo è bloccato". Se il modulo rifiuta la voce, non sempre si riesce a rimetterla in coda: "La voce non si è potuta
rimettere nella coda ed è andata persa" significa che va aggiunta di nuovo dal modulo.

Se l’esperimento prevede un [riepilogo](experiments.md#before-run), questo viene preparato nel momento in cui la voce entra in
coda, così la coda non deve fermarsi a chiederlo. Il riepilogo compare sotto la voce e finisce nella registrazione della
misura. Prima che la voce parta, però, la coda lo richiede all’esperimento, come spiegato in [Quando la coda aspetta](#hold).

![Una coda le cui voci conservano i loro riepiloghi](../assets/pictures/queue-confirm.png)

### Una voce per ogni valore {#series}

Con **Aggiungi una serie…**{.ui} si misura la stessa cosa per molti valori di un parametro. Il pulsante è spento se
l’esperimento non ha parametri numerici.

```mermaid
flowchart LR
  S["Serie: vds = 0.1, 0.2, 0.5"]:::queue --> A["Voce · vds = 0.1 V"]
  S --> B["Voce · vds = 0.2 V"]
  S --> C["Voce · vds = 0.5 V"]
  classDef queue fill:#d9770626,stroke:#c27a0e
```

1. Scegliere il **Parametro**{.ui}. L’elenco contiene i parametri numerici dell’esperimento (numeri e numeri interi); le
   campi dei blocchi di canale, come l’**Inizio** di una sorgente, non sono previste.
2. Scrivere i **Valori**{.ui}, come elenco (`0.1, 0.2, 0.5`, separati da `;` dove si usa la virgola decimale) oppure come
   intervallo `0.1:0.5:0.1` (primo valore, ultimo valore e passo). L’ultimo valore è compreso solo se i passi lo raggiungono
   esattamente: `0.1:0.5:0.15` dà 0.1, 0.25 e 0.4. La riga sotto il campo indica quante misure se ne ottengono (al massimo 200),
   oppure che cosa non va.
3. Premere **Aggiungi**{.ui}, attivo solo finché la riga sotto il campo non segnala problemi. La finestra si chiude. Se
   l’esperimento o il banco rifiutano comunque un valore, la pagina mostra "Non è stato possibile aggiungere la serie: …" e
   non viene aggiunto niente: una serie entra per intero o per niente.

**Attesa tra una misura e l’altra**{.ui}, inizialmente spento, inserisce un punto di attesa fra ogni coppia di misure
consecutive: misura, attesa, misura, attesa, misura.

![Una serie che aspetta](../assets/pictures/series-wait.png)

### Ripetere voci in coda come serie {#series-repeat}

**Aggiungi una serie…**{.ui} ripete il modulo che si ha davanti. Per ripetere ciò che è già in coda, anche con più esperimenti
per ogni valore, si fa una serie delle voci in coda: erano già state compilate nel modo consueto quando sono state aggiunte,
quindi non si apre un secondo modulo.

![Una serie in coda, sotto la sua intestazione](../assets/pictures/queue-series.png)

1. Scegliere le voci. Si fa clic su una, poi <kbd>Shift</kbd> e clic su un’altra per prendere tutte quelle in mezzo, oppure
   <kbd>Ctrl</kbd> e clic per aggiungerne o toglierne una. Da tastiera, <kbd>Shift ↑</kbd> <kbd>Shift ↓</kbd> allargano la
   scelta e <kbd>Ctrl A</kbd> prende tutte le misure in attesa. Un punto di attesa non viene mai scelto, e un clic semplice
   torna a una sola voce.
2. Premere <kbd>S</kbd>, oppure scegliere **Ripeti come serie…**{.ui} nel menu **⋯** di una voce scelta. Senza una scelta si
   ripete la voce su cui ci si trova.
3. La finestra è quella di **Aggiungi una serie…**{.ui}. L’elenco **Parametro**{.ui} offre i valori che hanno tutte le voci
   scelte (per esempio `vds` per una curva di uscita e una curva di trasferimento), e **Temperatura** quando il banco ha
   un controllore di temperatura. **Valori**{.ui} e **Aggiungi**{.ui} funzionano come sopra.
4. Le voci scelte vengono sostituite da un blocco per ogni valore, nel loro ordine: le voci A e B su 0.1 e 0.2 diventano A a
   0.1, B a 0.1, A a 0.2, B a 0.2. La riga sotto il campo conta entrambi ("Sono 4 misure in 2 passi: 0.1, 0.2") e la serie
   contiene al massimo 200 misure in tutto.

**Attesa tra un passo e l’altro**{.ui} inserisce un punto di attesa tra i blocchi (si legge **Attesa tra una misura e l’altra**{.ui}
quando ogni blocco è una sola voce). Se il banco ha più controllori di temperatura, una riga ambra avverte che la serie usa il primo; non
impedisce di premere **Aggiungi**{.ui}.

In coda le righe restano righe come le altre (si spostano, si modificano, si rimuovono, con i punti di attesa). Ogni serie ha
una fascia accanto alle sue righe e un’intestazione sopra, "Serie 1 · passo 3 di 30, 80 K". **Rimuovi**{.ui} nel menu **⋯**
dell’intestazione toglie le righe di quella serie che stanno ancora aspettando; una misura in corso non viene toccata.

### Una serie sulla temperatura {#series-temperature}

Con **Temperatura** come parametro, ogni passo comincia con una misura [Imposta la temperatura](experiments.md#set-temperature)
che porta il controllore al valore del passo e aspetta che si sia stabilizzato; poi vengono le misure del passo. Il controllore
resta acceso su quel valore durante le misure del passo, con la coda in attesa o fermata e dopo la serie, finché un’altra
misura non lo cambia o non lo si azzera dal banco (si veda [Un canale lasciato acceso](bench.md#kept)).

Se la temperatura non si stabilizza in tempo, quella misura **Imposta la temperatura** fallisce ("79.2 K, non entro 0.1 K da
80 K dopo 30 min") e la coda aspetta come per ogni misura fallita (si veda [Quando la coda aspetta](#hold)); le misure del
passo restano dietro. **Continua**{.ui} riprova la temperatura; **Rimuovi**{.ui} su quella misura la salta.

In [Misure](runs.md) ogni misura di una serie indica il suo posto in un’etichetta, "Serie, passo 3 di 30, 80 K". Selezionandole
e premendo <kbd>C</kbd> le si [confronta](analyse.md#compare): una curva per passo, colorata secondo il valore del passo.

### Quando la coda aspetta {#hold}

La coda va avanti solo se la misura precedente si è conclusa con esito **Completata**. Quando arriva il turno di una voce,
controlla che il banco sia pronto, che il modulo sia ancora valido e che il riepilogo coincida con quello conservato al momento
dell’aggiunta.

```mermaid
flowchart LR
  T["Turno della voce"] --> B{"Banco pronto, modulo valido?"}
  B -- sì --> S{"Riepilogo invariato?"}
  S -- sì --> G["La misura parte"]
  B -- no --> W["La coda aspetta"]:::queue
  S -- no --> W
  classDef queue fill:#d9770626,stroke:#c27a0e
```

La coda si ferma, e ne spiega il motivo in ambra o in rosso, nei casi seguenti:

- dopo una misura fermata (**Fermata a mano**), fallita (**Fallita: …**) o conclusa **NON in sicurezza**;
- quando la voce successiva non può partire (**Non si può avviare: …**);
- a un punto di attesa (**In attesa qui, come richiesto**);
- quando il riepilogo non coincide con quello conservato (**Quello che eseguirebbe è cambiato da quando è in coda**, seguito
  dalle righe "Prima: …" e "Ora: …").

In nessuno di questi casi si perde una voce. Mentre la coda aspetta, la scheda offre **Continua**{.ui} e
**Svuota la coda**{.ui}. **Continua**{.ui} ricontrolla il banco e avvia la voce successiva; se però il riepilogo è ancora
diverso, la voce va ripresa con **Modifica**{.ui} e aggiunta di nuovo. **Svuota la coda**{.ui} scarta tutto ciò che è in
attesa, punti di attesa compresi: se le misure in attesa sono più d’una chiede prima conferma ("2 misure in attesa verranno
scartate."; **Tienila**{.ui} annulla), con una sola svuota subito. Una misura già in corso non viene toccata, e la coda si
spegne quando questa finisce. Uscendo dal progetto, infine, la coda si spegne e le sue voci vengono scartate.

### Punti di attesa {#hold-points}

Un punto di attesa è una riga **Attendi qui**{.ui} inserita tra due voci. Arrivata lì, la coda si ferma e riparte con
**Continua**{.ui}, che rimuove anche il punto di attesa.

![Una coda con due punti di attesa](../assets/pictures/queue-holds.png)

- Per inserire un punto di attesa prima di una voce si preme <kbd>H</kbd> sulla voce, oppure si sceglie
  **Attendi prima di questa misura**{.ui} dal suo menu **⋯**. Per toglierlo si preme di nuovo <kbd>H</kbd> o si sceglie
  **Togli l’attesa prima di questa misura**{.ui}.
- Mentre una misura della coda è in corso e almeno un’altra attende, **Attendi dopo questa misura**{.ui} (<kbd>Ctrl H</kbd>)
  ne inserisce uno prima della misura successiva. La pagina riporta allora "Attenderà dopo la misura 2 di 5", e
  **Annulla**{.ui} (o di nuovo <kbd>Ctrl H</kbd>) lo toglie.

??? note "Dettagli: come si comportano i punti di attesa"
    Un punto di attesa si sposta e si elimina come una voce (<kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd>, <kbd>Canc</kbd> o la sua
    **×**). Dato che non è una misura, però, non rientra nel conteggio **3 in attesa**. Due punti di attesa non stanno mai
    uno accanto all’altro, e spariscono quando non resta nessuna misura in attesa.

### Accorgersi che la coda si è fermata {#queue-tells}

Ogni volta che la coda si ferma ad aspettare, il titolo della finestra comincia con "In attesa · " e l’icona nella barra delle
applicazioni chiede attenzione. Arriva anche una notifica che spiega che cosa è successo ("Coda in attesa", con il testo "La
misura 3 di 5 attende. In attesa qui, come richiesto."), ma non se NanoApp è la finestra in primo piano. Una notifica analoga
("Coda finita", "5 misure") segnala la fine della coda, purché abbia eseguito almeno due misure e non sia stata svuotata con
**Svuota la coda**{.ui}; una misura singola non viene segnalata. Mentre una misura della coda è in corso il titolo comincia con
"Misura 2 di 5 · ", e con "In pausa · " se è in pausa.

La notifica si disattiva spegnendo **Avviso quando la coda si mette in attesa o finisce**{.ui} nelle
[Impostazioni](settings.md#settings); il titolo della finestra e la barra delle applicazioni, invece, cambiano comunque.

Prossima pagina: [rivedere le misure fatte](runs.md).
