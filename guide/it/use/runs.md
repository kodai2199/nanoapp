# Le misure

!!! abstract "In breve"
    Ogni misura viene conservata in una cartella all’interno del progetto, e la sezione **Misure**{.ui} (<kbd>3</kbd>) le
    elenca a partire dalla più recente. Da qui una misura si apre per rileggerla, esportarla, riusarne i parametri, analizzarla
    o confrontarla con altre. Nulla viene eliminato in modo definitivo, perché le misure tolte finiscono nel cestino del
    sistema.

![L’elenco delle misure](../assets/pictures/runs.png)

Ogni riga corrisponde a una misura ed è divisa nelle colonne **Quando**{.ui}, **Esperimento**{.ui}, **Nome**{.ui},
**Campione**{.ui}, **Parametri**{.ui}, **Punti**{.ui}, **Durata**{.ui} ed **Esito**{.ui}. L’esito può essere
**Completata**{.ui}, **Fermata**{.ui}, **Fallita**{.ui} oppure **Interrotta**{.ui}, se il programma è stato chiuso mentre la
misura era in corso. Una misura ancora in corso ha la colonna **Esito**{.ui} vuota e l’etichetta **In corso**{.ui}. Possono
comparire anche altre etichette: **NON in sicurezza**{.ui} se un’uscita potrebbe essere rimasta
attiva, **Simulato**{.ui} se si sono usati strumenti simulati, **Senza limiti**{.ui} se un ruolo ha lavorato senza limiti di
sicurezza o, per una misura fatta da una [serie](run.md#series-repeat), il suo posto ("Serie, passo 3 di 30, 80 K"). Sotto il titolo, una riga riporta quante misure ci sono e quando è stata fatta l’ultima.

Nell’elenco compaiono anche i risultati delle [analisi](analyse.md), riconoscibili da un’icona.

## Aprire una misura {#open}

Per aprire una misura si seleziona la riga e si preme <kbd>↵</kbd>, oppure si fa doppio clic sulla riga o si preme
**Apri**{.ui}. Con <kbd>Esc</kbd> o **Tutte le misure**{.ui} si torna all’elenco.

La pagina riporta sia ciò che era stato richiesto sia ciò che ne è risultato:

- **Parametri**{.ui}, con l’indicazione **come nella misura**{.ui}: sono i parametri del modulo, con i rispettivi valori e unità.
- **Dettagli**{.ui}: nome, campione, note e la cartella della misura, alla voce **Salvata come**{.ui}. Le note si possono
  ancora modificare e vengono salvate appena si esce dal campo (compare **Salvato**{.ui}). Se non si possono scrivere, per esempio con il disco pieno, restano
  con la loro misura: il campo le mostra di nuovo, e NanoApp chiede prima di chiudersi senza averle salvate.
- **Strumenti**{.ui}: per ogni ruolo, lo strumento e il canale che lo hanno svolto, insieme ai limiti in vigore.
- Il grafico, con la riga del risultato, e il **Registro**{.ui}. Il grafico è quello disegnato durante la misura (curve con
  legenda, famiglie, mappe, una scheda per ciascun grafico), come spiegato in [Leggere il grafico](run.md#plot). La riga del
  risultato riporta il numero di punti, la durata e se le uscite sono rimaste in sicurezza. Il grafico ha gli interruttori di una
  misura in corso: **Scala logaritmica**{.ui} e, su un grafico che li dichiara, **Ultimi punti**{.ui} con il loro numero e
  **Adatta ai dati**{.ui} ([Leggere il grafico](run.md#plot)). Cambiano solo ciò che vedi.

Se una misura si è conclusa **NON in sicurezza**{.ui}, un avviso in alto indica anche i canali che potrebbero essere ancora
attivi. Una misura ancora in corso si può aprire, ma **Analizza…**{.ui}, **Confronta**{.ui}, **Modifica dettagli…**{.ui},
**Sposta in un progetto…**{.ui} e **Sposta nel cestino**{.ui} restano disattivati, e finché non termina l’esportazione
viene rifiutata. Le note scritte qui nel frattempo vengono salvate subito; quelle di una misura in corso in un altro NanoApp restano, e vengono salvate quando è finita, a meno che lì qualcuno non ne abbia cambiato le note: in tal caso NanoApp lo dice e le sostituisce solo quando si esce di nuovo dal campo.

Le misure scritte da una vecchia versione di sviluppo di NanoApp, e quelle la cui registrazione è danneggiata, non compaiono
nell’elenco, anche se il numero di misure del progetto le conta. Una misura a cui manca il file dei dati è nell’elenco ma non si apre:
se ne parla in [Problemi con l’elenco delle misure](problems.md#saving).

### Analisi e misure in ingresso {#analysis-rows}

Il risultato di un’analisi è una misura come le altre, salvo due differenze. Al posto di **Strumenti**{.ui} la sua pagina
mostra **Misure in ingresso**{.ui}, con un collegamento a ciascuna misura letta. Una misura letta da qualche analisi mostra a
sua volta **Analisi di questa misura**{.ui}: le cinque più recenti, seguite da `e altre 3`. Se una misura collegata è nel
cestino o non si trova più, il collegamento appare attenuato e porta l’indicazione **Nel cestino**{.ui} o
**Non trovata**{.ui}.

## Riusare i parametri {#reuse}

**Riusa i parametri**{.ui}, disponibile sia su una misura aperta sia su una riga selezionata, passa alla sezione
**Esperimenti**{.ui} e apre l’esperimento della misura con il modulo compilato con i suoi parametri e lo stesso
campione. Un valore viene ripreso solo se l’esperimento ha ancora un parametro o un’impostazione del canale con lo
stesso nome, tipo e unità di misura; altrimenti il campo mostra il valore predefinito, così un numero non viene mai
letto in un’altra unità. I parametri di tipo file non vengono ripristinati (il modulo mantiene il proprio file), e lo
stesso vale per nome e note. Per ogni ruolo il cui canale esiste ancora sugli strumenti si ripristinano il canale, le
sue impostazioni e ciò che deve succedere al canale a fine misura; un canale che gli strumenti non hanno più viene
lasciato vuoto, e il modulo lo segnala finché non se ne sceglie un altro. A quel punto basta cambiare quello che serve
e premere **Avvia**{.ui}. Se nel modulo è in corso una misura, il modulo non si può cambiare e il comando viene
rifiutato.

Una misura di un altro progetto, trovata come descritto in [Cercare le misure](#search), si può riusare solo se anche il
progetto aperto ha quell’esperimento; in caso contrario il pulsante è disattivato e la misura riporta
**Non è in questo progetto**{.ui}.

## Analizzare e confrontare {#analyse-compare}

Analisi e confronto partono entrambi dalla sezione Misure. Per analizzare si selezionano una o più misure (oppure se ne apre
una) e si preme <kbd>Shift A</kbd>, o si sceglie **Analizza…**{.ui} nel menu della misura o nella misura aperta. Per
confrontare bisogna invece selezionare almeno due misure e premere <kbd>C</kbd> o **Confronta**{.ui}. Con meno di due misure il
pulsante **Confronta**{.ui} è grigio, il tasto <kbd>C</kbd> non fa nulla e la voce **Confronta**{.ui} del menu della misura
riporta **Scegliere due o più misure**{.ui}. Né l’analisi né il confronto accettano una misura ancora
in corso. Il loro funzionamento è descritto in [Confrontare e analizzare le misure](analyse.md).

## Esportare {#export}

Aprire la misura, premere **Esporta…**{.ui} (<kbd>Ctrl E</kbd>) e scegliere il formato:

- **Esporta come CSV**{.ui} crea `points.csv`, con un’intestazione che riporta i nomi delle colonne e le unità e poi una riga
  per ogni punto. Anche in Excel µ e Ω si leggono correttamente.
- **Esporta come Feather**{.ui} crea `points.feather`, cioè la stessa tabella in un formato binario che Python legge
  rapidamente.
- **Esporta come PNG**{.ui} salva un’immagine a 300 dpi per ogni grafico, con un nome ricavato dagli assi (`vg-ids.png`).
  Le mappe conservano la barra dei colori e i grafici con più curve la legenda.

I file finiscono nella cartella `exports` della misura, che viene creata al momento di scrivere il primo file. Il messaggio
**Esportato:** riporta il nome del file (o la cartella `exports`, se si sono scritti più PNG), e **Mostra**{.ui} apre la
cartella della misura. Un file già presente non viene mai sovrascritto: esportando una seconda volta si ottiene `points (2).csv`. Si
può esportare anche senza aprire la misura, facendo clic destro sulla sua riga e scegliendo il formato.

??? note "Dettagli: che cosa c’è nella cartella di una misura"
    La cartella contiene `run.json` (la registrazione della misura), `points.jsonl`, `log.jsonl`, `inputs/` (una copia di
    ogni file passato come parametro) ed `exports/`, e si trova in `<cartella dei dati>/<utente>/<progetto>/<cartella della misura>/`.
    La cartella dei dati si imposta nelle [Impostazioni](settings.md#data-folder). Nelle [Impostazioni](settings.md#settings),
    inoltre, **Dopo ogni misura si scrive anche**{.ui} parte con **CSV**{.ui} e **PNG**{.ui} già attivi, per cui `exports`
    contiene entrambi i file ancora prima di qualunque esportazione manuale. Se entrambi sono disattivati, la cartella `exports`
    non esiste finché non si esporta qualcosa.

**Esporta l'elenco**{.ui} offre **Esporta come CSV**{.ui} ed **Esporta come Feather**{.ui} e scrive `runs.csv` o
`runs.feather` nella cartella del progetto aperto, con una riga per ciascuna misura elencata in quel momento: se è attivo un
filtro, quindi, il file contiene solo le misure filtrate. Con **Tutti i progetti**{.ui} il file viene salvato comunque nel
progetto aperto, ma raccoglie tutte le misure elencate. Compare lo stesso messaggio **Esportato:**, ma senza **Mostra**{.ui}.

## Modificare i dettagli e spostare una misura {#details}

**Modifica dettagli…**{.ui} (<kbd>F2</kbd>) apre i campi **Nome**{.ui} e **Campione**{.ui} (una sola riga ciascuno, al massimo 80
caratteri) e **Note**{.ui}. Si conferma con **Salva**{.ui}, con <kbd>↵</kbd> nel nome o nel campione oppure con
<kbd>Ctrl ↵</kbd> dalle note, e si annulla con <kbd>Esc</kbd>. Un avviso conferma con **Dettagli salvati**{.ui}; se non è
cambiato nulla, non viene scritto nulla. La cartella della misura viene rinominata solo se cambia il nome: cambiando soltanto
campione o note resta com’è.

**Sposta in un progetto…**{.ui} trasferisce una o più misure in un altro progetto dello stesso utente: si sceglie il progetto
di destinazione (quello in cui si trovano le misure non è proposto) oppure **Nuovo progetto…**{.ui}. Un avviso ("Spostate 2
misure in Hall bars") resta visibile per dieci secondi, e il suo **Mostra**{.ui} apre le **Misure**{.ui} del progetto di
destinazione. Se si selezionano misure di più progetti (**Tutti i progetti**{.ui}), l’intero spostamento viene rifiutato quando
una di esse è già nel progetto di destinazione. Una misura può andare anche in un progetto che non offre il suo esperimento,
ma lì non si potrà riusare.

Entrambi i comandi stanno nel menu della misura, che si apre con un clic destro sulla riga, con i tre puntini oppure con il
tasto menu (<kbd>Shift F10</kbd>).

## Cercare le misure {#search}

**Filtra le misure**{.ui} (<kbd>F3</kbd>) lascia nell’elenco solo le righe che corrispondono al testo scritto. Ogni parola
digitata deve coincidere con l’inizio di una parola del nome, del campione, dell’esperimento, delle note, della data e ora,
del progetto o dei parametri (nomi, valori e unità): vanno bene, ad esempio, `S12`, `chip 4`, `vds 0.1` e `2026-05-21`.
**Svuota il filtro**{.ui} riporta l’elenco completo; quando nessuna riga corrisponde, compare **Nessuna misura corrisponde**{.ui}.

Con **Questo progetto**{.ui} e **Tutti i progetti**{.ui} si sceglie dove cercare; lo stesso fa il tasto <kbd>A</kbd>, purché
il cursore non sia in un campo di testo. In **Tutti i progetti**{.ui} l’elenco ha in più la colonna **Progetto**{.ui} e il
filtro cerca in tutti i progetti dell’utente.

<kbd>Ctrl F</kbd> apre invece la ricerca generale, che trova utenti, progetti, misure e comandi. Tra le misure ne elenca al massimo
cinque, prima quelle che corrispondono meglio e poi le più recenti; la corrispondenza si cerca in nome, esperimento, campione,
progetto e data, non in note e parametri (che legge solo il filtro). Una misura scelta da lì si apre in
**Tutti i progetti**{.ui}.

## Il cestino {#trash}

Per eliminare una misura, selezionarla e premere <kbd>Canc</kbd>, oppure scegliere **Sposta nel cestino**{.ui} dal suo menu.
La richiesta di conferma (**Spostare S12 nel cestino?**) riporta il nome della misura, o l’esperimento se la misura non ha
nome; con più misure indica quante sono. Dopo la conferma la cartella della misura viene spostata nel cestino del sistema,
un avviso lo segnala e la misura eventualmente aperta viene chiusa. Se il sistema non ha un cestino, NanoApp rifiuta
l’operazione, lo dice e non rimuove nulla. Con più misure ci si ferma alla prima che non riesce, e quelle già spostate restano
nel cestino. Una misura ancora in corso non si può spostare nel cestino.

![Il menu di una misura](../assets/pictures/runs-menu.png)

Si possono anche selezionare più misure insieme: <kbd>Ctrl</kbd>-clic aggiunge o toglie una misura dalla selezione,
<kbd>Shift</kbd>-clic oppure <kbd>Shift ↑</kbd> <kbd>↓</kbd> la estendono e <kbd>Ctrl A</kbd> seleziona tutto, mentre una
riga indica quante misure sono selezionate. **Analizza…**{.ui}, **Confronta**{.ui}, **Sposta in un progetto…**{.ui} e **Sposta nel cestino**{.ui} agiscono su più misure
alla volta; le altre voci del menu riportano allora **Scegliere una sola misura**{.ui}.

NanoApp non ha un pulsante per ripristinare una misura né un comando per svuotare il cestino: per recuperare una misura
bisogna estrarne la cartella dal cestino del sistema con il gestore dei file.
