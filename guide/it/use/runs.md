# Le misure

!!! abstract "In breve"
    Ogni misura è conservata come cartella nel suo progetto; la sezione **Misure**{.ui} (<kbd>3</kbd>) le elenca, dalla più
    recente. Aprendone una si può leggere, esportare, riusarne i valori, analizzarla o confrontarla con altre. Niente viene
    cancellato in modo definitivo: il cestino è quello del sistema.

![La lista delle misure](../assets/pictures/runs.png)

Una riga per misura, con le colonne **Quando**{.ui}, **Esperimento**{.ui}, **Nome**{.ui}, **Campione**{.ui}, **Parametri**{.ui},
**Punti**{.ui}, **Durata**{.ui} ed **Esito**{.ui}. L'esito è **Completata**{.ui}, **Fermata**{.ui}, **Fallita**{.ui} o
**Interrotta**{.ui} (il programma è stato chiuso mentre la misura andava). Può seguire un'etichetta: **NON in sicurezza**{.ui}
(un'uscita può essere rimasta attiva), **Simulato**{.ui} (strumenti simulati) o **Senza limiti**{.ui} (un ruolo ha lavorato senza
limiti di sicurezza). Una riga sotto il titolo conta le misure e dice quando è stata fatta l'ultima.

Nella lista compaiono anche i risultati delle [analisi](analyse.md), contrassegnati da un'icona.

## Aprire una misura {#open}

Selezionare una riga e premere <kbd>↵</kbd>, oppure doppio clic, oppure **Apri**{.ui}. <kbd>Esc</kbd> o **Tutte le misure**{.ui}
riporta alla lista.

La pagina mostra che cosa era stato richiesto e che cosa è risultato:

- **Parametri**{.ui}, segnati **come nella misura**{.ui}: i valori del modulo, con le unità.
- **Dettagli**{.ui}: nome, campione, note e la cartella in cui la misura è **Salvata come**{.ui}. Le note restano modificabili e
  si salvano quando il campo perde il cursore (**Salvato**{.ui}).
- **Strumenti**{.ui}: quale strumento e quale canale hanno fatto ogni ruolo, con i limiti in vigore.
- Il grafico con la riga del risultato, e il **Registro**{.ui}. Il grafico è quello disegnato dalla misura (curve con legenda,
  famiglia, mappa, una scheda per grafico; vedi [la pagina della misura](run.md#plot)). Un canale lasciato acceso alla fine è
  nominato nella riga del risultato.

Una misura finita **NON in sicurezza** ha un avviso in alto. Una misura ancora in corso si apre ma non si cambia: **Modifica dettagli…**{.ui}, **Sposta in un progetto…**{.ui} e **Sposta nel cestino**{.ui} sono spenti.

Una misura scritta da una versione di sviluppo più vecchia di NanoApp, o con la registrazione danneggiata, non si apre; vedi
[Salvare, esportare e spostare le misure](problems.md#saving).

### Analisi e ingressi {#analysis-rows}

Il risultato di un'analisi è una misura come le altre, con due differenze. La pagina ha **Misure in ingresso**{.ui} al posto di
**Strumenti**{.ui}: un collegamento a ogni misura letta. Una misura letta da analisi mostra **Analisi di questa misura**{.ui}: le
cinque più recenti, poi `e altre 3`. Il collegamento a una misura nel cestino o mancante è attenuato, con **Nel cestino**{.ui} o
**Non trovata**{.ui}.

## Riusare i valori {#reuse}

**Usa questi valori**{.ui}, su una misura aperta o su una riga selezionata, apre l'esperimento della misura con i suoi valori dei
parametri e il suo campione nel modulo. Ripristina anche il canale usato da ogni ruolo, con le sue impostazioni e la sua fine,
se il banco di misura li ha ancora. Si cambia ciò che serve e si preme lì **Avvia**{.ui}.

Una misura di un altro progetto (vedi [ricerca](#search)) si può riusare solo se il progetto aperto ha quell'esperimento; altrimenti
il pulsante è spento e la misura dice **Non è in questo progetto**{.ui}.

## Analizzare e confrontare {#analyse-compare}

Entrambe partono dalla schermata Misure. Selezionare una o più misure (o aprirne una) e premere <kbd>Shift A</kbd>, oppure
scegliere **Analizza…**{.ui} nel menu della misura o sulla misura aperta. Selezionarne due o più e premere <kbd>C</kbd> o
**Confronta**{.ui}; con meno di due il pulsante dice **Scegliere due o più misure**{.ui}. Nessuna delle due accetta una misura ancora
in corso. Il resto è in [Confrontare e analizzare le misure](analyse.md).

## Esportare {#export}

Aprire la misura, premere **Esporta…**{.ui} (<kbd>Ctrl E</kbd>) e scegliere:

- **Esporta come CSV**{.ui}: `points.csv`, un'intestazione con nomi di colonna e unità, poi una riga per punto. Excel mantiene µ e Ω.
- **Esporta come Feather**{.ui}: `points.feather`, la stessa tabella in un formato binario che Python legge in fretta.
- **Esporta come PNG**{.ui}: un'immagine per grafico a 300 punti per pollice, col nome preso dagli assi (`vg-ids.png`). Una mappa
  conserva la barra dei colori, le curve multiple la legenda.

I file vanno in `exports` dentro la cartella della misura; il messaggio **Esportato:** nomina il file e **Mostra**{.ui} apre la
cartella. Un file esistente non viene mai sovrascritto: una seconda esportazione fa `points (2).csv`. Per esportare senza aprire
la misura, clic destro sulla riga e scelta del formato.

??? note "Dettagli: che cosa contiene la cartella di una misura"
    `run.json` (la registrazione), `points.jsonl`, `log.jsonl`, `inputs/` (una copia di ogni file usato come parametro) ed
    `exports/`. La cartella sta in `<cartella dei dati>/<utente>/<progetto>/<cartella della misura>/`; la cartella dei dati si
    imposta in [Impostazioni](settings.md#data-folder). **Dopo ogni misura si scrive anche**{.ui} nelle
    [Impostazioni](settings.md#settings) parte con **CSV**{.ui} e **PNG**{.ui} accesi, quindi `exports` contiene già entrambi
    prima di ogni esportazione manuale.

**Esporta l'elenco**{.ui} offre **Esporta come CSV**{.ui} ed **Esporta come Feather**{.ui}: `runs.csv` o `runs.feather` nella
cartella del progetto aperto, una riga per ogni misura elencata, quindi un filtro lo accorcia. Con **Tutti i progetti**{.ui} il
file va comunque nel progetto aperto e contiene tutte le misure elencate.

## Modificare i dettagli e spostare {#details}

**Modifica dettagli…**{.ui} (<kbd>F2</kbd>) apre **Nome**{.ui}, **Campione**{.ui} (una riga, al massimo 80 caratteri) e
**Note**{.ui}. Si salva con **Salva**{.ui} o con <kbd>Ctrl ↵</kbd> nelle note; <kbd>Esc</kbd> annulla. Un nome nuovo rinomina la
cartella della misura.

**Sposta in un progetto…**{.ui} sposta una o più misure in un altro progetto dello stesso utente: si sceglie un progetto o
**Nuovo progetto…**{.ui}. La riga di stato lo conferma ("Spostate 2 misure in Hall bars") con **Mostra**{.ui}. Viene rifiutato se
la misura è già lì o se il progetto non offre il suo esperimento.

Entrambi sono nel menu della misura: clic destro su una riga, i tre puntini, oppure il tasto menu (<kbd>Shift F10</kbd>).

## Cercare le misure {#search}

**Filtra le misure**{.ui} (<kbd>F3</kbd>) tiene le righe che corrispondono. Ogni parola scritta deve iniziare una parola nel nome,
nel campione, nell'esperimento, nelle note, nella data e ora, nel progetto o nei parametri (nomi, valori, unità): `S12`, `chip 4`,
`vds 0.1` e `2026-05-21` funzionano tutti. **Svuota il filtro**{.ui} ripristina la lista; senza risultati compare **Nessuna misura corrisponde**{.ui}.

**Questo progetto**{.ui} e **Tutti i progetti**{.ui} cambiano l'ambito (<kbd>A</kbd>, quando nessun campo di testo ha il cursore).
Con **Tutti i progetti**{.ui} la lista ha una colonna **Progetto**{.ui} e il filtro cerca in ogni progetto dell'utente.

<kbd>Ctrl F</kbd> apre il cercatore di utenti, progetti, misure e comandi. Elenca le cinque misure più recenti che corrispondono, e
una misura scelta lì si apre in **Tutti i progetti**{.ui}.

## Il cestino {#trash}

Selezionare la misura e premere <kbd>Canc</kbd>, oppure **Sposta nel cestino**{.ui} nel suo menu. Dopo la conferma (**Spostare S12
nel cestino?**) la cartella della misura va nel cestino del sistema. Senza cestino, NanoApp rifiuta e non rimuove niente. Una
misura ancora in corso non si può mandare nel cestino.

![Il menu di una misura](../assets/pictures/runs-menu.png)

Per selezionarne più d'una: <kbd>Ctrl</kbd>-clic ne aggiunge o ne toglie una, <kbd>Shift</kbd>-clic o <kbd>Shift ↑</kbd>
<kbd>↓</kbd> estende, <kbd>Ctrl A</kbd> le prende tutte. Una riga le conta. Solo **Sposta in un progetto…**{.ui} e **Sposta nel cestino**{.ui} agiscono su più misure; le altre voci dicono **Scegliere una sola misura**{.ui}.

NanoApp non ha un pulsante per ripristinare né per svuotare il cestino: per riavere una misura si estrae la sua cartella dal
cestino del sistema con il gestore file.
