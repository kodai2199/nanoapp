# Le tue misure

Ogni misura che fai viene conservata come una cartella nel suo progetto. La sezione **Misure**{.ui} (premi <kbd>3</kbd>) le
elenca, dalla più recente.

![La lista delle misure](../assets/pictures/runs.png)

La lista ha una riga per ogni misura, con queste colonne: **Quando**{.ui}, **Esperimento**{.ui}, **Nome**{.ui}, **Campione**{.ui},
**Parametri**{.ui}, **Punti**{.ui}, **Durata**{.ui} ed **Esito**{.ui}. L'esito è **Completata**{.ui}, **Fermata**{.ui},
**Fallita**{.ui} o **Interrotta**{.ui} (il programma è stato chiuso mentre la misura andava). Alcune righe hanno un'etichetta dopo
l'esito: **NON in sicurezza**{.ui} (un'uscita può essere rimasta sotto tensione), **Simulato**{.ui} (fatta con strumenti simulati)
e **Senza limiti**{.ui} (fatta mentre un ruolo lavorava senza limiti di sicurezza). Sotto il titolo, una riga conta le misure e
dice quando è stata fatta l'ultima.

## Aprire una misura {#open}

Spostati su una riga con <kbd>↑</kbd> <kbd>↓</kbd> e premi <kbd>↵</kbd>, oppure fai doppio clic, oppure selezionala e premi
**Apri**{.ui}.

La pagina di una misura finita mostra che cosa hai chiesto e che cosa hai ottenuto:

- **Parametri**{.ui}, segnati **come nella misura**{.ui}: i valori del modulo, con le loro unità.
- **Dettagli**{.ui}: il nome, il campione e le note, e la cartella in cui la misura è **Salvata come**{.ui}.
  Puoi ancora modificare le note; vengono salvate quando esci dal campo, e la scheda dice **Salvato**{.ui}.
- **Strumenti**{.ui}: quale strumento e quale canale hanno fatto ogni ruolo, con i limiti che valevano.
- Il grafico, con la riga del risultato, e il **Registro**{.ui} della misura.
  Il grafico è quello che la misura ha disegnato: più curve con una legenda, una famiglia, una mappa e una scheda per ogni grafico, come
  nella [pagina della misura](run.md#plot). Se un canale è stato lasciato acceso alla fine, la riga del risultato lo dice.

Premi **Tutte le misure**{.ui} (oppure <kbd>Esc</kbd>) per tornare alla lista. Una misura finita **NON in sicurezza** ha un avviso
in alto.

Una misura che sta ancora andando si può aprire, ma non cambiare: **Modifica dettagli…**{.ui}, **Sposta in un progetto…**{.ui} e
**Sposta nel cestino**{.ui} sono grigi.

## Riusare i valori {#reuse}

Per fare una misura nuova uguale a una vecchia, apri la vecchia (oppure selezionala) e premi **Usa questi valori**{.ui}. NanoApp
apre l'esperimento di quella misura con gli stessi valori dei parametri e lo stesso campione nel modulo. Cambia quello che ti
serve e premi lì **Avvia**{.ui}.

Per una misura di un altro progetto (vedi [cerca](#search)), il pulsante funziona solo se il progetto aperto ha quell'esperimento.
Se non ce l'ha, il pulsante è spento e la misura dice **Non è in questo progetto**{.ui}.

## Esportare {#export}

Apri la misura e premi **Esporta…**{.ui} (<kbd>Ctrl E</kbd>). Scegli una di queste:

- **Esporta come CSV**{.ui}: un file di testo, `points.csv`, con un'intestazione di nomi di colonna e unità, poi una riga per ogni
  punto. Excel e altri programmi lo leggono, con i simboli µ e Ω giusti.
- **Esporta come Feather**{.ui}: `points.feather`, la stessa tabella in un formato binario che Python e altri strumenti leggono
  in fretta.
- **Esporta come PNG**{.ui}: un'immagine per ogni grafico, a 300 punti per pollice, con il nome preso dai suoi assi, per esempio
  `vg-ids.png`.
  Anche una mappa viene esportata, con la sua barra dei colori; le curve multiple hanno una legenda.

I file vanno nella cartella `exports` dentro la cartella della misura. Un messaggio dice **Esportato:** e il nome, con un pulsante
**Mostra**{.ui} che apre la cartella. NanoApp non sovrascrive mai un file: una seconda esportazione fa `points (2).csv`.

Su disco la struttura è `<cartella dei dati>/<utente>/<progetto>/<cartella della misura>/exports/`. La cartella dei dati si vede
in **Impostazioni**{.ui}, nella sezione **Cartella dei dati**{.ui} (vedi [La cartella dei dati](settings.md#data-folder)).

Puoi anche esportare dalla lista senza aprire la misura: fai clic destro e scegli il formato. NanoApp apre la misura, scrive il
file e la richiude.

Per un utente nuovo **Dopo ogni misura si scrive anche**{.ui} nelle [Impostazioni](settings.md#settings) parte con **CSV**{.ui} e
**PNG**{.ui} accesi, quindi ogni misura ha già `points.csv` e il suo grafico in PNG in `exports` prima che tu esporti qualcosa.
Esportare di nuovo lo stesso formato fa `points (2).csv`. Spegni gli interruttori lì se vuoi i file solo quando li chiedi.

Anche la lista si può esportare: **Esporta l'elenco**{.ui} offre **Esporta come CSV**{.ui} ed **Esporta come Feather**{.ui}. Scrive
`runs.csv` o `runs.feather` nella cartella del progetto, con una riga per ogni misura elencata adesso, quindi un filtro lo rende
più corto. Con **Tutti i progetti**{.ui} scelto, il file viene scritto comunque nella cartella del progetto che hai aperto, e
contiene ogni misura elencata.

## Modificare i dettagli e spostare {#details}

**Modifica dettagli…**{.ui} (<kbd>F2</kbd>) apre un pannello con **Nome**{.ui}, **Campione**{.ui} e **Note**{.ui}. Nome e campione
sono una sola riga di al massimo 80 caratteri. Premi **Salva**{.ui}, oppure premi <kbd>Ctrl ↵</kbd> nelle note. <kbd>Esc</kbd>
annulla. Un nome nuovo rinomina la cartella della misura, perché il nome della cartella lo contiene. La riga di stato dice
**Dettagli salvati**.

**Sposta in un progetto…**{.ui} sposta la misura in un altro progetto dello stesso utente. Il pannello elenca i progetti; scegline
uno, oppure scegli **Nuovo progetto…**{.ui} e scrivi un nome. Puoi spostare più misure insieme. Poi la riga di stato dice
"Spostate 2 misure in Hall bars", con **Mostra**{.ui} per andarci. NanoApp rifiuta se la misura è già in quel progetto o se il
progetto non offre l'esperimento della misura.

Entrambi sono nel menu della misura: fai clic destro su una riga, premi i tre puntini, oppure premi il tasto menu.

## Cercare tra i progetti {#search}

**Filtra le misure**{.ui} (premi <kbd>F3</kbd>) tiene le righe che corrispondono a quello che scrivi. Ogni parola che scrivi deve
essere l'inizio di una parola nel nome della misura, nel campione, nell'esperimento, nelle note, nella data e nell'ora, nel
progetto o nei parametri (i loro nomi, valori e unità). Quindi `S12`, `chip 4`, `vds 0.1` e `2026-05-21` trovano tutti delle
misure. **Svuota il filtro**{.ui} mostra di nuovo tutto. Se niente corrisponde, la lista dice **Nessuna misura corrisponde**{.ui}.

Accanto al filtro ci sono due pulsanti, **Questo progetto**{.ui} e **Tutti i progetti**{.ui}. Premi <kbd>A</kbd> per passare
dall'uno all'altro (quando nessun campo di testo ha il cursore). Con **Tutti i progetti**{.ui} la lista ha una colonna
**Progetto**{.ui} e contiene le misure di ogni progetto dell'utente, e il filtro le cerca tutte. Apri una misura di un altro
progetto e la sua pagina dice in quale progetto si trova.

<kbd>Ctrl F</kbd> apre un cercatore che elenca utenti, progetti, misure e comandi mentre scrivi. Scegli una misura e si apre in
**Tutti i progetti**{.ui}.

## Il cestino {#trash}

Seleziona la misura e premi <kbd>Canc</kbd>, oppure scegli **Sposta nel cestino**{.ui} nel suo menu. NanoApp chiede prima conferma:
**Spostare S12 nel cestino?** La cartella della misura va nel cestino del sistema, niente viene cancellato in modo definitivo. Se il
tuo computer non ha un cestino, NanoApp rifiuta e non rimuove niente.

![Il menu di una misura](../assets/pictures/runs-menu.png)

Per mandare nel cestino più misure insieme, selezionale: <kbd>Ctrl</kbd>-clic ne aggiunge o ne toglie una,
<kbd>Shift</kbd>-clic oppure <kbd>Shift ↑</kbd> <kbd>↓</kbd> estende da dove eri, <kbd>Ctrl A</kbd> le seleziona tutte. Una riga
dice quante sono selezionate. Solo **Sposta in un progetto…**{.ui} e **Sposta nel cestino**{.ui} agiscono su più misure; le altre
voci sono grigie con **Scegliere una sola misura**{.ui}.

NanoApp non ha un pulsante per ripristinare una misura o per svuotare il cestino. Per riavere una misura, tira fuori la sua
cartella dal cestino con il tuo gestore file. Non puoi mandare nel cestino una misura che sta ancora andando.
