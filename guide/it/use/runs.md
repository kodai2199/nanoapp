# Le misure

!!! abstract "In breve"
    Ogni misura viene conservata in una cartella all’interno del progetto, e la sezione **Misure**{.ui} (<kbd>3</kbd>) le
    elenca a partire dalla più recente. Da qui una misura si apre per rileggerla, esportarla, riusarne i valori, analizzarla
    o confrontarla con altre. Nulla viene eliminato in modo definitivo, perché le misure tolte finiscono nel cestino del
    sistema.

![L’elenco delle misure](../assets/pictures/runs.png)

Ogni riga corrisponde a una misura ed è divisa nelle colonne **Quando**{.ui}, **Esperimento**{.ui}, **Nome**{.ui},
**Campione**{.ui}, **Parametri**{.ui}, **Punti**{.ui}, **Durata**{.ui} ed **Esito**{.ui}. L’esito può essere
**Completata**{.ui}, **Fermata**{.ui}, **Fallita**{.ui} oppure **Interrotta**{.ui}, se il programma è stato chiuso mentre la
misura era in corso. Dopo l’esito può comparire un’etichetta: **NON in sicurezza**{.ui} se un’uscita potrebbe essere rimasta
attiva, **Simulato**{.ui} se si sono usati strumenti simulati, **Senza limiti**{.ui} se un ruolo ha lavorato senza limiti di
sicurezza. Sotto il titolo, una riga riporta quante misure ci sono e quando è stata fatta l’ultima.

Nell’elenco compaiono anche i risultati delle [analisi](analyse.md), riconoscibili da un’icona.

## Aprire una misura {#open}

Per aprire una misura si seleziona la riga e si preme <kbd>↵</kbd>, oppure si fa doppio clic sulla riga o si preme
**Apri**{.ui}. Con <kbd>Esc</kbd> o **Tutte le misure**{.ui} si torna all’elenco.

La pagina riporta sia ciò che era stato richiesto sia ciò che ne è risultato:

- **Parametri**{.ui}, con l’indicazione **come nella misura**{.ui}: sono i valori del modulo, con le unità.
- **Dettagli**{.ui}: nome, campione, note e la cartella della misura, alla voce **Salvata come**{.ui}. Le note si possono
  ancora modificare e vengono salvate appena si esce dal campo (compare **Salvato**{.ui}).
- **Strumenti**{.ui}: per ogni ruolo, lo strumento e il canale che lo hanno svolto, insieme ai limiti in vigore.
- Il grafico, con la riga del risultato, e il **Registro**{.ui}. Il grafico è quello disegnato durante la misura (curve con
  legenda, famiglie, mappe, una scheda per ciascun grafico), come spiegato in [Leggere il grafico](run.md#plot). Se alla
  fine un canale è rimasto acceso, la riga del risultato lo indica per nome.

Quando una misura si è conclusa **NON in sicurezza**, la pagina lo segnala con un avviso in alto. Una misura ancora in corso si
può aprire ma non modificare: **Modifica dettagli…**{.ui}, **Sposta in un progetto…**{.ui} e **Sposta nel cestino**{.ui}
restano disattivati.

Non si aprono invece le misure scritte da una vecchia versione di sviluppo di NanoApp, né quelle la cui registrazione è
danneggiata: se ne parla in [Salvare, esportare e spostare le misure](problems.md#saving).

### Analisi e misure in ingresso {#analysis-rows}

Il risultato di un’analisi è una misura come le altre, salvo due differenze. Al posto di **Strumenti**{.ui} la sua pagina
mostra **Misure in ingresso**{.ui}, con un collegamento a ciascuna misura letta. Una misura letta da qualche analisi mostra a
sua volta **Analisi di questa misura**{.ui}: le cinque più recenti, seguite da `e altre 3`. Se una misura collegata è nel
cestino o non si trova più, il collegamento appare attenuato e porta l’indicazione **Nel cestino**{.ui} o
**Non trovata**{.ui}.

## Riusare i valori {#reuse}

**Usa questi parametri**{.ui}, disponibile sia su una misura aperta sia su una riga selezionata, apre l’esperimento della misura
con il modulo già compilato con gli stessi valori dei parametri e lo stesso campione. Se il banco di misura li ha ancora,
vengono ripristinati anche i canali usati dai ruoli, con le relative impostazioni e con ciò che deve succedere al canale a fine
misura. A quel punto basta cambiare quello che serve e premere **Avvia**{.ui} nella pagina dell’esperimento.

Una misura di un altro progetto, trovata come descritto in [Cercare le misure](#search), si può riusare solo se anche il
progetto aperto ha quell’esperimento; in caso contrario il pulsante è disattivato e la misura riporta
**Non è in questo progetto**{.ui}.

## Analizzare e confrontare {#analyse-compare}

Analisi e confronto partono entrambi dalla sezione Misure. Per analizzare si selezionano una o più misure (oppure se ne apre
una) e si preme <kbd>Shift A</kbd>, o si sceglie **Analizza…**{.ui} nel menu della misura o nella misura aperta. Per
confrontare bisogna invece selezionare almeno due misure e premere <kbd>C</kbd> o **Confronta**{.ui}; finché le misure sono
meno di due, il pulsante riporta **Scegliere due o più misure**{.ui}. Né l’analisi né il confronto accettano una misura ancora
in corso. Il loro funzionamento è descritto in [Confrontare e analizzare le misure](analyse.md).

## Esportare {#export}

Aprire la misura, premere **Esporta…**{.ui} (<kbd>Ctrl E</kbd>) e scegliere il formato:

- **Esporta come CSV**{.ui} crea `points.csv`, con un’intestazione che riporta i nomi delle colonne e le unità e poi una riga
  per ogni punto. Anche in Excel µ e Ω si leggono correttamente.
- **Esporta come Feather**{.ui} crea `points.feather`, cioè la stessa tabella in un formato binario che Python legge
  rapidamente.
- **Esporta come PNG**{.ui} salva un’immagine a 300 dpi per ogni grafico, con un nome ricavato dagli assi (`vg-ids.png`).
  Le mappe conservano la barra dei colori e i grafici con più curve la legenda.

I file finiscono nella cartella `exports` della misura. Il messaggio **Esportato:** riporta il nome del file, e **Mostra**{.ui}
apre la cartella. Un file già presente non viene mai sovrascritto: esportando una seconda volta si ottiene `points (2).csv`. Si
può esportare anche senza aprire la misura, facendo clic destro sulla sua riga e scegliendo il formato.

??? note "Dettagli: che cosa c’è nella cartella di una misura"
    La cartella contiene `run.json` (la registrazione della misura), `points.jsonl`, `log.jsonl`, `inputs/` (una copia di
    ogni file passato come parametro) ed `exports/`, e si trova in `<cartella dei dati>/<utente>/<progetto>/<cartella della misura>/`.
    La cartella dei dati si imposta nelle [Impostazioni](settings.md#data-folder). Nelle [Impostazioni](settings.md#settings),
    inoltre, **Dopo ogni misura si scrive anche**{.ui} parte con **CSV**{.ui} e **PNG**{.ui} già attivi, per cui `exports`
    contiene entrambi i file ancora prima di qualunque esportazione manuale.

**Esporta l'elenco**{.ui} offre **Esporta come CSV**{.ui} ed **Esporta come Feather**{.ui} e scrive `runs.csv` o
`runs.feather` nella cartella del progetto aperto, con una riga per ciascuna misura elencata in quel momento: se è attivo un
filtro, quindi, il file contiene solo le misure filtrate. Con **Tutti i progetti**{.ui} il file viene salvato comunque nel
progetto aperto, ma raccoglie tutte le misure elencate.

## Modificare i dettagli e spostare una misura {#details}

**Modifica dettagli…**{.ui} (<kbd>F2</kbd>) apre i campi **Nome**{.ui}, **Campione**{.ui} (una sola riga, al massimo 80
caratteri) e **Note**{.ui}. Si conferma con **Salva**{.ui}, oppure con <kbd>Ctrl ↵</kbd> dalle note, e si annulla con
<kbd>Esc</kbd>. Se si cambia il nome, viene rinominata anche la cartella della misura.

**Sposta in un progetto…**{.ui} trasferisce una o più misure in un altro progetto dello stesso utente: si sceglie il progetto
di destinazione oppure **Nuovo progetto…**{.ui}. La riga di stato conferma lo spostamento ("Spostate 2 misure in Hall bars") e
offre **Mostra**{.ui}. Lo spostamento viene rifiutato se la misura si trova già in quel progetto o se il progetto non offre
l’esperimento con cui è stata fatta.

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

<kbd>Ctrl F</kbd> apre invece la ricerca generale, che trova utenti, progetti, misure e comandi. Tra le misure ne elenca le
cinque più recenti che corrispondono, e una misura scelta da lì si apre in **Tutti i progetti**{.ui}.

## Il cestino {#trash}

Per eliminare una misura, selezionarla e premere <kbd>Canc</kbd>, oppure scegliere **Sposta nel cestino**{.ui} dal suo menu.
Dopo la richiesta di conferma (**Spostare S12 nel cestino?**) la cartella della misura viene spostata nel cestino del sistema.
Se il sistema non ha un cestino, NanoApp rifiuta l’operazione e non rimuove nulla. Una misura ancora in corso non si può
spostare nel cestino.

![Il menu di una misura](../assets/pictures/runs-menu.png)

Si possono anche selezionare più misure insieme: <kbd>Ctrl</kbd>-clic aggiunge o toglie una misura dalla selezione,
<kbd>Shift</kbd>-clic oppure <kbd>Shift ↑</kbd> <kbd>↓</kbd> la estendono e <kbd>Ctrl A</kbd> seleziona tutto, mentre una
riga indica quante misure sono selezionate. Soltanto **Sposta in un progetto…**{.ui} e **Sposta nel cestino**{.ui} agiscono
su più misure alla volta; le altre voci del menu riportano allora **Scegliere una sola misura**{.ui}.

NanoApp non ha un pulsante per ripristinare una misura né un comando per svuotare il cestino: per recuperare una misura
bisogna estrarne la cartella dal cestino del sistema con il gestore dei file.
