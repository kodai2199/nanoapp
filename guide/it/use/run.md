# Una misura

Una misura è un esperimento avviato una volta, con i suoi valori, i dati, il grafico e il registro, salvati in una cartella sua. Si
fa dalla pagina di un esperimento; per il modulo vedi prima [Esperimenti](experiments.md).

!!! abstract "In breve"
    **Avvia**{.ui} fa una misura; **Pausa**{.ui} e **Ferma**{.ui} agiscono al punto di controllo successivo. **Aggiungi alla coda**{.ui}
    mette le misure in fila e **Aggiungi una serie…**{.ui} aggiunge una voce per ogni valore di un parametro. La coda prosegue dopo
    ogni misura **Completata** e aspetta ai punti di attesa, dopo un problema e quando ciò che una voce eseguirebbe è cambiato.

## Dare un nome alla misura {#details}

**Dettagli (facoltativi)**{.ui} ha tre campi, tutti facoltativi e utili per cercare dopo: **Nome**{.ui} (un nome breve, per
esempio `S12`), **Campione**{.ui} (`chip 4`) e **Note**{.ui} (si salvano uscendo dal campo).

**Salvata come**{.ui} mostra la cartella della misura: data e ora, esperimento, **Nome**{.ui} e i parametri che l’esperimento mette
nel nome, per esempio `2026-05-21_140213_transfer-curve_S12_vds=0.1V`. L’ora è quella della pressione di **Avvia**{.ui}.

## Avviare, mettere in pausa e fermare {#start-pause-stop}

1. Compilare il modulo. Se la misura non può partire, una riga rossa sotto **Avvia**{.ui} ne dice il motivo e può offrire
   **Vai al banco di misura**{.ui}, **Tutte le uscite a 0 V**{.ui}, **Vai alla misura**{.ui} o **Prepara**{.ui}. Anche un canale
   [lasciato acceso](bench.md#kept) da una misura precedente la rifiuta.
2. Premere **Avvia**{.ui} o <kbd>Ctrl ↵</kbd> (anche in **Note**{.ui}). Un esperimento con un riepilogo apre prima
   **Prima di questa misura**{.ui} (vedi [Confermare prima della misura](experiments.md#before-run)).

![Una misura in corso](../assets/pictures/run-running.png)

Durante la misura il modulo è bloccato (**Bloccato durante la misura**{.ui}; restano modificabili solo le note) e lo è anche il banco
(**In una misura**{.ui}); la riga di stato mostra stato e tempo in ogni sezione ("In corso: 00:38"). Per portare le uscite a zero
c’è **Ferma**{.ui}.

```mermaid
flowchart LR
  A["Avvio"] --> B["In corso"]
  B <--> C["In pausa"]
  B --> D["Completata"]
  B --> E["Arresto"]
  E --> F["Messa in sicurezza"]
  F --> G["Fermata"]
  B --> H["Fallita"]
```

- **Pausa**{.ui} (o <kbd>Spazio</kbd>) ferma la misura al punto di controllo successivo, un punto che l’esperimento ha scelto come
  sicuro per aspettare. Gli strumenti restano dove sono. **Riprendi**{.ui} prosegue.
- **Ferma**{.ui} (o <kbd>Ctrl .</kbd>) termina la misura al punto di controllo successivo, poi porta ogni uscita a zero. La misura
  finisce **Fermata**{.ui}, con i punti misurati fin lì.
- **Fallita**{.ui}: vedi [Una misura che fallisce](#failed). **Completata**{.ui}: l’esperimento è arrivato alla fine.

La misura prosegue lasciando la sua pagina. Una barra in alto in ogni schermata la mostra ("In corso: S12 · Curva di trasferimento",
"47 punti su 81 · 00:38"), con **Mostra**{.ui} per tornare e **Ferma**{.ui}; <kbd>Ctrl .</kbd> ferma da qualsiasi sezione. Il campo
di ricerca (<kbd>Ctrl F</kbd>) elenca anche i comandi di pausa, arresto, coda ed esportazione.

Lasciare il progetto durante una misura chiede **Ferma ed esci**{.ui} oppure **Resta**{.ui}. Se la misura non si ferma,
**Esci comunque**{.ui} chiude il progetto senza aspettare, e il programma e gli strumenti possono restare come sono.

## Leggere il grafico {#plot}

Il grafico disegna la misura punto per punto, con avanzamento, tempo trascorso e più o meno quello che manca. Alla fine una riga
dice **Completata**{.ui}, **Fermata**{.ui} o **Fermata da un errore**{.ui}, con i punti, il tempo e se le uscite sono a zero.

Puntare la curva, oppure fare clic sul grafico e usare <kbd>←</kbd> <kbd>→</kbd>, mostra i due valori del punto più vicino.
**Scala logaritmica**{.ui} (<kbd>L</kbd>) mette l’asse verticale in logaritmi, per le correnti che coprono decadi. Il grafico non
ha zoom.

??? note "Dettagli: tasti del grafico"
    <kbd>Home</kbd> e <kbd>End</kbd> vanno al primo e all’ultimo punto; <kbd>Esc</kbd> chiude una lettura iniziata con i tasti. Un
    grafico che offre anche l’asse orizzontale logaritmico dice **Asse y logaritmico**{.ui} e **Asse x logaritmico**{.ui}
    (<kbd>Shift L</kbd>).

### Più curve su un grafico {#curves}

Un esperimento può disegnare più curve sugli stessi assi, per esempio la corrente di drain e di gate in funzione della tensione di
gate, ciascuna con il nome nella **legenda** a destra.

![Due curve su un asse logaritmico, con la legenda a destra](../assets/pictures/run-curves.png)

Un clic su un nome (o <kbd>↑</kbd> <kbd>↓</kbd> e <kbd>Spazio</kbd>) nasconde la sua curva; di nuovo, la mostra. Ogni curva viene
misurata e salvata comunque. <kbd>↑</kbd> <kbd>↓</kbd> sul grafico spostano la lettura da una curva all’altra.

### Una famiglia di curve {#families}

Una famiglia è una curva per ogni valore di un’altra colonna: la caratteristica di uscita di un transistor è la corrente di drain in
funzione della tensione di drain, una curva per ogni tensione di gate. NanoApp disegna una curva per ogni valore che incontra e la
legenda le nomina ("Vg -10 V", "Vg -5 V", …).

![Una caratteristica di uscita: una curva per ogni tensione di gate, disegnata mentre la misura va](../assets/pictures/run-family.png)

Una famiglia mostra al massimo 24 curve; le altre sono raccolte in un’unica curva grigia, **Altri**.

### Una mappa {#maps}

Un esperimento che misura un valore su una griglia, come il segnale di un lock-in mentre variano gate e bias, ha una **mappa**: una
cella per ogni coppia di valori, colorata con il valore (barra dei colori a destra), che si riempie nell’ordine della misura.

![Una mappa che si riempie: la barra dei colori a destra, la scala dei colori sopra](../assets/pictures/run-map.png)

**Scala dei colori**: **Lineare**{.ui} divide l’intervallo in parti uguali; **Log**{.ui} serve per valori su più decadi (le celle a
zero o negative sono grigie e contate); **Simmetrica**{.ui} mette lo zero a metà barra, per valori con segno come X, Y o una fase.
Puntare una cella, oppure fare clic sulla mappa e usare i tasti freccia, la legge. Una griglia oltre 400 per 400 celle non viene
disegnata, ma i dati vengono salvati. Una mappa va in **Esporta come PNG**{.ui} come un grafico a linee (vedi
[Esportare](runs.md#export)).

### Più grafici, come schede {#tabs}

Un esperimento può disegnare più grafici, per esempio X, Y, R e la fase come quattro mappe, nominati da schede sopra il grafico;
da <kbd>Alt 1</kbd> a <kbd>Alt 9</kbd> se ne sceglie uno.

## Leggere il registro {#log}

La scheda **Registro**{.ui} compare all’avvio della misura ed è salvata con essa, quindi [Misure](runs.md#open) mostra il registro
di una misura vecchia. Ogni riga ha l’ora, chi ha parlato (`core` è NanoApp, `experiment` il codice della misura) e le parole: ogni
cambio di stato, avvisi ed errori. **Solo avvisi ed errori**{.ui} nasconde le altre righe. <kbd>End</kbd> salta alla fine,
<kbd>Ctrl C</kbd> copia le righe selezionate.

??? note "Dettagli: le righe di stato nel registro"
    Le righe di stato di NanoApp sono in inglese: "State: starting", "State: running", "State: paused", "State: stopping", "State:
    making safe", poi "State: done", "State: aborted" o "State: failed". Una misura fermata registra "State: aborted" mentre la sua
    etichetta dice **Fermata**{.ui}.

## Una misura che fallisce {#failed}

Una misura fallisce quando l’esperimento si ferma con un errore o uno strumento smette di rispondere. NanoApp porta le uscite a zero
e conserva ogni punto misurato. L’etichetta dice **Fallita**{.ui}.

![Una misura fallita](../assets/pictures/run-failed.png)

**Dettagli**{.ui} mostra l’errore, il file e la riga; **Copia i dettagli**{.ui} li mette negli appunti, per chi ha scritto
l’esperimento.

Se un’uscita non si è potuta portare a zero, **NON in sicurezza**{.ui} compare in rosso nella riga del risultato, in un avviso e sul
banco. Controllare prima lo strumento, poi premere **Tutte le uscite a 0 V**{.ui}; vedi [Quando qualcosa va storto](problems.md#run-problems).
Dopo un fallimento o uno stop si può cambiare il modulo e premere di nuovo **Avvia**{.ui}.

## Dopo una misura {#after}

I dati vengono salvati mentre la misura va. Poi:

- **Esporta come…**{.ui} (<kbd>Ctrl E</kbd>) scrive **Esporta come CSV**{.ui}, **Esporta come Feather**{.ui} o **Esporta come PNG**{.ui}
  (il grafico); vedi [Esportare](runs.md#export);
- **Mostra nel gestore file**{.ui} apre la cartella della misura;
- **Apri in Misure**{.ui} la apre nella [lista delle misure](runs.md).

??? note "Dettagli: la cartella della misura e le esportazioni automatiche"
    La cartella contiene `run.json` (la registrazione), `points.jsonl`, `log.jsonl`, `inputs/` (una copia di ogni
    [parametro file](experiments.md#file)) e `exports/`.

    Per un utente nuovo **Dopo ogni misura scrivi anche**{.ui} nelle [Impostazioni](settings.md#settings) ha **CSV**{.ui} e **PNG**{.ui}
    accesi: la riga del risultato dice "salvata come CSV e PNG" e `exports` contiene già `points.csv` e il grafico.
    **Esporta come…**{.ui} di nuovo scrive `points (2).csv`, perché NanoApp non sovrascrive mai un file. Con gli interruttori
    spenti non viene scritto nulla finché non si esporta.

## Mettere le misure in coda {#queue}

La coda esegue più misure una dopo l’altra. Ogni voce è una copia del modulo nel momento in cui è stata aggiunta; un punto di
attesa è una riga tra due voci in cui la coda aspetta.

```mermaid
flowchart LR
  subgraph Q["Coda · 3 in attesa"]
    A["Voce 1"] --> B["Voce 2"] --> H["Attendi qui"]:::queue --> C["Voce 3"]
  end
  Q --> R["Misura"]
  classDef queue fill:#d9770626,stroke:#c27a0e
```

1. Compilare il modulo e premere **Aggiungi alla coda**{.ui} (<kbd>Ctrl Shift ↵</kbd>), sotto **Più di una misura?**{.ui}.
2. Cambiare il modulo e aggiungere di nuovo. La scheda **Coda**{.ui} elenca le voci in ordine, con ciò che cambia rispetto alla
   precedente ("vds = 0.2 V") e un conteggio (**3 in attesa**).
3. Premere **Esegui la coda**{.ui}, che compare quando nessuna misura è in corso.

![Una coda di misure](../assets/pictures/queue.png)

Dopo ogni misura che finisce **Completata** parte la voce successiva ("Misura 2 di 5"). A coda attiva si possono ancora aggiungere
voci. <kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd> spostano una voce, <kbd>Canc</kbd> la toglie, <kbd>↵</kbd> (o **Modifica**{.ui}) la rimette
nel modulo, da cambiare e aggiungere di nuovo.

Un esperimento con un [riepilogo](experiments.md#before-run) lo prepara quando la voce viene aggiunta, quindi la coda non si ferma a
chiederlo; il riepilogo compare sotto la voce e va nella registrazione della misura. Prima che la voce parta, la coda interroga di
nuovo l’esperimento: vedi [Quando la coda aspetta](#hold).

![Una coda le cui voci conservano i loro riepiloghi](../assets/pictures/queue-confirm.png)

### Una voce per ogni valore {#series}

**Aggiungi una serie…**{.ui} misura la stessa cosa a molti valori di un parametro, o di una impostazione di un blocco di canale.

```mermaid
flowchart LR
  S["Serie: vds = 0.1, 0.2, 0.5"]:::queue --> A["Voce · vds = 0.1 V"]
  S --> B["Voce · vds = 0.2 V"]
  S --> C["Voce · vds = 0.5 V"]
  classDef queue fill:#d9770626,stroke:#c27a0e
```

1. Scegliere il **Parametro**{.ui}: un parametro numerico, o una impostazione numerica di un blocco di canale, come l’**Inizio** o la
   **Fine** di una sorgente.
2. Scrivere i **Valori**{.ui}: un elenco, `0.1, 0.2, 0.5` (separato da `;` dove si usa la virgola decimale), oppure un intervallo
   `0.1:0.5:0.1` (da, a, passo, ultimo valore incluso). La riga sotto il campo dice quante misure ne risultano (al massimo 200),
   oppure che cosa non va.
3. Premere **Aggiungi**{.ui}. Se l’esperimento rifiuta anche un solo valore non viene aggiunto nulla, e la finestra dice quale.

**Aspettami tra una misura e l’altra**{.ui} (all’inizio spento) mette un punto di attesa tra ogni due misure: misura, attesa,
misura, attesa, misura.

![Una serie che aspetta](../assets/pictures/series-wait.png)

### Quando la coda aspetta {#hold}

La coda prosegue solo dopo una misura finita **Completata**. Al turno di ogni voce controlla che il banco sia pronto, che il modulo
sia ancora valido e che il riepilogo sia quello conservato quando la voce è stata aggiunta.

```mermaid
flowchart LR
  T["Turno della voce"] --> B{"Banco pronto, modulo valido?"}
  B -- sì --> S{"Riepilogo uguale?"}
  S -- sì --> G["La misura parte"]
  B -- no --> W["La coda aspetta"]:::queue
  S -- no --> W
  classDef queue fill:#d9770626,stroke:#c27a0e
```

La coda aspetta, e ne dice il motivo in ambra o in rosso, dopo una misura fermata (**Fermata da te**), fallita (**Fallita: …**) o
finita **NON in sicurezza**; quando la voce successiva non può partire (**Non si può avviare: …**); a un punto di attesa
(**In attesa qui, come hai chiesto**); e quando il riepilogo differisce da quello conservato (**Quello che eseguirebbe è cambiato da
quando è in coda**, con righe "Prima: …" e "Ora: …").

Non viene scartato niente. **Continua**{.ui} guarda di nuovo il banco e avvia la voce successiva; se il riepilogo differisce ancora, la
coda aspetta di nuovo, quindi per avere quello nuovo si riprende la voce con **Modifica**{.ui} e la si aggiunge di nuovo.
**Svuota la coda**{.ui} scarta ciò che aspetta e i punti di attesa (**Tienila**{.ui} annulla). Lasciando il progetto la coda viene
spenta e le sue voci scartate.

### Punti di attesa {#hold-points}

Un punto di attesa è una riga **Attendi qui**{.ui} tra due voci. La coda vi si ferma e riparte con **Continua**{.ui}, che toglie
anche il punto di attesa.

![Una coda con due punti di attesa](../assets/pictures/queue-holds.png)

- <kbd>H</kbd> su una voce, o **Attendi prima di questa misura**{.ui} nel suo menu **⋯**, mette un punto di attesa prima di essa;
  di nuovo <kbd>H</kbd> o **Togli l’attesa prima di questa misura**{.ui} lo toglie.
- Mentre una coda va, **Attendi dopo questa misura**{.ui} (<kbd>Ctrl H</kbd>) ne mette uno prima della misura successiva;
  **Annulla**{.ui} lo toglie.

??? note "Dettagli: punti di attesa"
    Un punto di attesa si sposta e si toglie come una voce (<kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd>, <kbd>Canc</kbd> o la sua **×**). Non è
    una misura, quindi **3 in attesa** non lo conta. Due non stanno mai accanto, e spariscono quando non aspetta più nessuna misura.

### Sapere quando la coda aspetta, lontano dalla finestra {#queue-tells}

Ogni volta che la coda aspetta, il titolo della finestra comincia con "In attesa · ", la voce nella barra delle applicazioni chiede
attenzione e, se NanoApp non è la finestra davanti, una notifica dice che cosa è successo ("Coda in attesa": "La misura 3 di 5
attende. In attesa qui, come hai chiesto."). Lo stesso succede quando la coda finisce ("Coda finita"). Una misura singola non viene
annunciata.

**Avvisami quando la coda si mette in attesa o finisce**{.ui} nelle [Impostazioni](settings.md#settings) spegne la notifica; il
titolo e la barra delle applicazioni cambiano comunque.

Avanti: [guardare le misure](runs.md).
