# Una misura

Una misura è una misura sola: un esperimento avviato una volta, con i suoi valori, i suoi dati, il suo grafico e il suo registro,
tutto salvato in una cartella sua. Fai una misura dalla pagina di un esperimento. Se non l'hai ancora vista, leggi prima
[Esperimenti](experiments.md).

Prima di premere qualsiasi cosa, la pagina ha quattro parti: **Parametri**{.ui} (il [modulo](experiments.md#form)),
**Dettagli (facoltativi)**{.ui}, il grafico e gli strumenti che l'esperimento usa. Un'etichetta accanto al titolo dice dove sei:
**Pronto da configurare**{.ui}.

## Dettagli {#details}

**Dettagli (facoltativi)**{.ui} contiene tre cose che puoi compilare, e nessuna è obbligatoria:

- **Nome**{.ui}: un nome breve per la misura, per esempio `S12`.
- **Campione**{.ui}: che cosa hai misurato, per esempio `chip 4`.
- **Note**{.ui}: qualsiasi altra cosa; che cosa ha di speciale questa misura.

Più tardi puoi cercare le misure con tutti e tre. **Salvata come**{.ui} mostra il nome della cartella in cui la misura sarà
conservata, dentro il progetto. Il nome è fatto dalla data e dall'ora, dall'esperimento, dal tuo **Nome**{.ui} e dai valori dei
parametri che l'esperimento mette nel nome, per esempio `2026-05-21_140213_transfer-curve_S12_vds=0.1V`. Il nome che vedi cambia
solo quando cambi un valore del modulo. La cartella vera prende la data e l'ora del momento in cui premi **Avvia**{.ui}, quindi
l'ora nella cartella può essere diversa da quella mostrata prima.

Le note vengono salvate quando esci dal campo. Premere <kbd>Ctrl ↵</kbd> in **Note**{.ui} le salva e avvia anche la misura, come
fa <kbd>Ctrl ↵</kbd> in qualsiasi altro punto della pagina.

## Avvia, Pausa e Ferma {#start-pause-stop}

1. Controlla che il banco sia pronto. Se non lo è, la riga sotto **Avvia**{.ui} ne dice il motivo, in rosso, e può offrire un
   pulsante: **Vai al banco di misura**{.ui}, **Tutte le uscite a 0 V**{.ui}, **Vai alla misura**{.ui} o **Prepara**{.ui}.
2. Compila il modulo.
3. Premi **Avvia**{.ui}, oppure premi <kbd>Ctrl ↵</kbd>.

Subito dopo l'apertura della pagina, **Avvia**{.ui} resta inattivo per un attimo mentre NanoApp controlla il modulo; si accende
quando i valori vanno bene.

L'etichetta accanto al titolo passa da **Avvio**{.ui} a **In corso**{.ui}. Mentre la misura va:

- Il modulo è bloccato. La sua scheda dice **Bloccato durante la misura**{.ui}. Restano modificabili solo le note
  (**Le note restano modificabili**{.ui}).
- Anche il banco è bloccato. Le sue schede dicono **In una misura**{.ui}, e non puoi cambiare canali, limiti o strumenti.
- **Avvia**{.ui} lascia il posto a **Pausa**{.ui} e **Ferma**{.ui}.
- La riga di stato in basso mostra lo stato e il tempo, in ogni sezione: per esempio "In corso: 00:38".

![Una misura in corso](../assets/pictures/run-running.png)

**Pausa**{.ui} (oppure <kbd>Spazio</kbd>, quando nessun campo di testo ha il cursore) ferma la misura al punto di controllo
successivo. Un punto di controllo è un punto che l'esperimento ha scelto dove è sicuro aspettare, quindi la pausa può richiedere
un momento. Gli strumenti restano dove sono: la pagina dice, per esempio, "In pausa · gate a 3.000 V". Il pulsante diventa
**Riprendi**{.ui}; premilo per andare avanti.

**Ferma**{.ui} (oppure <kbd>Ctrl .</kbd>) termina la misura al punto di controllo successivo, e poi ogni uscita va a zero: la
pagina dice **Ferma: le uscite vanno a zero**. Lo stato passa da **Arresto**{.ui} a **Messa in sicurezza degli strumenti**{.ui}, e
la misura finisce come **Fermata**{.ui}. I punti misurati fin lì vengono conservati. Puoi fermare anche una misura in pausa.

Puoi lasciare la pagina mentre la misura va: premi <kbd>1</kbd>, <kbd>2</kbd> o <kbd>3</kbd>, oppure fai clic su un'altra sezione.
Una barra in alto in ogni schermata mostra la misura: "In corso:" e il nome della misura e l'esperimento (per esempio
"In corso: S12 · Curva di trasferimento"), poi a che punto è ("47 punti su 81 · 00:38"), poi **Mostra**{.ui} per tornare e
**Ferma**{.ui}. Mentre la misura è in pausa o si sta fermando, la barra mostra quello stato al posto dei punti. <kbd>Ctrl .</kbd>
ferma la misura da qualsiasi sezione finché la barra si vede.

Non puoi premere **Tutte le uscite a 0 V**{.ui} durante una misura. È grigio, con il motivo **In una misura**{.ui}. **Ferma**{.ui} è
il modo per portare le uscite a zero.

Se provi a lasciare il progetto mentre una misura va, NanoApp chiede: **Ferma ed esci**{.ui}, oppure **Resta**{.ui}. Se la misura
non si ferma, **Esci comunque**{.ui} chiude il progetto senza aspettare; il programma e gli strumenti possono restare come sono.

## Il grafico {#plot}

Il grafico disegna la misura mentre la fa, un punto alla volta. Sopra, mentre la misura va, vedi a che punto è: per esempio
"47 punti su 81", il tempo trascorso e quanto manca più o meno.

- **Leggere un punto.** Metti il puntatore sulla curva, oppure fai clic sul grafico e premi <kbd>←</kbd> e <kbd>→</kbd>. Il punto
  più vicino mostra i suoi due valori. <kbd>Home</kbd> e <kbd>End</kbd> vanno al primo e all'ultimo punto. <kbd>Esc</kbd> chiude una
  lettura iniziata con i tasti.
- **Scala logaritmica**{.ui} (<kbd>L</kbd>) disegna l'asse verticale in logaritmi. Utile per le correnti che cambiano di ordini
  di grandezza.
- **Più grafici.** Alcuni esperimenti ne disegnano più di uno, per esempio la corrente contro la tensione di gate e la corrente di
  gate contro la tensione di gate. Un selettore sopra il grafico li elenca. Premi <kbd>Alt 1</kbd>, <kbd>Alt 2</kbd> e così via
  per passare dall'uno all'altro.

Il grafico non ha zoom. Quando la misura finisce, una riga sotto il selettore dice come: **Completata**{.ui}, **Fermata**{.ui} o
**Fermata da un errore**{.ui}, con il numero di punti, il tempo e se le uscite sono a zero.

## Il registro {#log}

La scheda **Registro**{.ui} elenca che cosa è stato detto durante la misura, in ordine: l'ora, chi l'ha detto e le parole. La
parola prima dei due punti dice chi ha parlato: `core` è NanoApp stesso, `experiment` è il codice della misura. Ci sono le righe
di NanoApp: lo stato della misura a ogni cambio ("State: starting", "State: running", "State: paused", "State: stopping",
"State: making safe", e alla fine "State: done", "State: aborted" o "State: failed"; queste righe di NanoApp restano in inglese),
gli avvisi e gli errori. Una misura che fermi mostra "State: aborted" nel registro, mentre la sua etichetta dice **Fermata**{.ui}.
Un avviso ti dice anche quando hai scelto di lavorare senza limiti. L'esperimento dice le sue righe, e così possono fare i driver
degli strumenti. Gli avvisi e gli errori sono righe come le altre, e puoi mostrarli da soli.

La scheda compare quando la misura parte e resta dopo che è finita. Le righe sono salvate anche con la misura, così puoi leggere
il registro di una misura vecchia in [Misure](runs.md#open).

- **Solo avvisi ed errori**{.ui} nasconde le altre.
- Se scorri verso l'alto mentre la misura va, un pulsante ti dice quante righe nuove sono arrivate; premilo per saltare alla fine.
  <kbd>End</kbd> fa lo stesso.
- Spostati su una riga con <kbd>↑</kbd> <kbd>↓</kbd> (con <kbd>Shift</kbd> per selezionarne più di una) e premi <kbd>Ctrl C</kbd>
  per copiare. <kbd>Ctrl A</kbd> le seleziona tutte.

Se la scheda dice **Il registro è vuoto**, la misura non ha ancora detto niente.

## Una misura che fallisce {#failed}

Una misura può fallire: l'esperimento si ferma con un errore, oppure uno strumento smette di rispondere. NanoApp allora porta le
uscite a zero e conserva ogni punto misurato fin lì. L'etichetta dice **Fallita**{.ui}, e sotto il grafico leggi
**Fermata da un errore**{.ui}, i punti salvati e se le uscite sono a zero.

![Una misura fallita](../assets/pictures/run-failed.png)

Premi **Dettagli**{.ui} per vedere l'errore, il messaggio, il file e la riga in cui è successo. **Copia i dettagli**{.ui} li mette
negli appunti, da mandare a chi ha scritto l'esperimento. Il registro racconta la stessa storia, riga per riga.

Se NanoApp non è riuscito a portare un'uscita a zero, dice **NON in sicurezza**{.ui} in rosso: nella riga del risultato, in un
avviso in alto e sul banco. Guarda lo strumento prima di fare qualsiasi altra cosa, poi premi **Tutte le uscite a 0 V**{.ui}.
Vedi [Quando qualcosa va storto](problems.md#run-problems).

Dopo un fallimento, o uno stop, puoi cambiare il modulo e premere di nuovo **Avvia**{.ui}.

## Dopo una misura {#after}

I dati vengono salvati mentre la misura va; non c'è niente da salvare a mano. Quando la misura finisce hai:

- **Esporta come…**{.ui} (<kbd>Ctrl E</kbd>): scrive i dati come **Esporta come CSV**{.ui}, **Esporta come Feather**{.ui} o
  **Esporta come PNG**{.ui} (il grafico). Vedi [Esportare](runs.md#export).
- **Mostra nel gestore file**{.ui}: apre la cartella della misura.
- **Apri in Misure**{.ui}: apre la misura nella [lista delle misure](runs.md).

Per un utente nuovo **Dopo ogni misura scrivi anche**{.ui} nelle [Impostazioni](settings.md#settings) ha **CSV**{.ui} e **PNG**{.ui}
accesi. Allora la riga del risultato dice "salvata come CSV e PNG", e la cartella `exports` della misura contiene già
`points.csv` e il grafico in PNG prima che tu esporti qualcosa. **Esporta come…**{.ui} di nuovo scrive `points (2).csv`, perché
NanoApp non sovrascrive mai un file. Se hai spento gli interruttori, lì non viene scritto niente finché non esporti.

## La coda {#queue}

Per fare più misure una dopo l'altra, mettile in fila.

1. Compila il modulo per la prima misura e premi **Aggiungi alla coda**{.ui} (<kbd>Ctrl Shift ↵</kbd>).
2. Cambia il modulo e aggiungi di nuovo, tutte le volte che ti servono. Ogni voce conserva i valori del suo momento; una scheda
   chiamata **Coda**{.ui} le elenca in ordine, con quello che cambia rispetto alla voce prima ("vds = 0.2 V") e un conteggio
   (**3 in attesa**).
3. Premi **Esegui la coda**{.ui}. Compare quando nessuna misura è in corso. NanoApp avvia la prima voce.

![Una coda di misure](../assets/pictures/queue.png)

Ogni volta che una misura finisce come **Completata**, NanoApp avvia la voce successiva. La riga di stato dice a che punto sei,
per esempio "Misura 2 di 5". Mentre la coda è attiva, **Avvia**{.ui} è nascosto e la pagina dice
**Aggiunge alla coda in corso** sotto **Aggiungi alla coda**; puoi ancora aggiungere voci.

Ogni voce della lista ha dei tasti: <kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd> la spostano, <kbd>Canc</kbd> la toglie e <kbd>↵</kbd> (oppure
**Modifica**{.ui}) la toglie dalla coda e la rimette nel modulo, da cambiare e aggiungere di nuovo. Non puoi modificare mentre una
misura va.

### Una misura per ogni valore {#series}

Per misurare la stessa cosa a molti valori di un parametro, premi **Aggiungi una serie…**{.ui}. Nella finestra:

1. Scegli il **Parametro**{.ui}. Vengono offerti solo i parametri numerici.
2. Scrivi i **Valori**{.ui}: un elenco, `0.1, 0.2, 0.5`, oppure un intervallo, `0.1:0.5:0.1`, che vuol dire da, a, passo, con
   l'ultimo valore incluso.
3. Leggi la riga sotto il campo: dice quante misure vengono fuori e con quali valori, oppure che cosa non va. Una serie può avere
   al massimo 200 misure, e ogni valore deve essere uno che l'esperimento accetta.
4. Premi **Aggiungi**{.ui}.

La coda riceve una voce per ogni valore, con gli altri valori e le note come stanno nel modulo.

### Quando la coda aspetta {#hold}

La coda va avanti solo dopo una misura finita come **Completata**. Se una misura la fermi tu, fallisce o finisce **NON in
sicurezza**, oppure se la voce successiva non può partire (per esempio il banco non è pronto), la coda aspetta e dice perché, in
ambra o in rosso: **Fermata da te**, **Fallita: …**, **Non si può avviare: …**. Non viene scartato niente. Scegli tu:

- **Continua**{.ui}: guarda di nuovo il banco e avvia la voce successiva;
- **Svuota la coda**{.ui}: scarta quello che aspetta. NanoApp chiede prima conferma quando aspetta più di una voce
  (**Tienila**{.ui} annulla).

**Attendi qui**{.ui} è un punto di attesa: una riga nella coda, tra due misure, dove la coda aspetta di proposito e dice
**In attesa qui, come hai chiesto**. Premi <kbd>H</kbd> su una voce per mettere un'attesa subito sopra (o toglierla), oppure usa il
menu **⋯** della voce; <kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd> e <kbd>Canc</kbd> spostano e tolgono un'attesa come una voce. Mentre una
coda va, **Attendi dopo questa misura**{.ui} (<kbd>Ctrl H</kbd>) mette un'attesa in cima alla lista; **Annulla**{.ui} la toglie.
Premi **Continua**{.ui} per andare avanti. **Aspettami tra una misura e l’altra**{.ui} in **Aggiungi una serie…**{.ui} mette un'attesa tra ogni due misure.

Premere **Ferma**{.ui} mentre la coda va ferma la misura e fa aspettare la coda, con le sue voci conservate. Se lasci il progetto,
la coda viene spenta e le sue voci scartate; NanoApp ti dice quante sono prima di lasciarti uscire.

Avanti: [guarda le tue misure](runs.md).
