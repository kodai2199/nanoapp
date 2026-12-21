# Confrontare e analizzare le misure

!!! abstract "In breve"
    **Analizza** applica un’analisi a misure già fatte e ne salva il risultato come una nuova misura, collegata alle misure da
    cui è partita. **Confronta**, invece, sovrappone i grafici di più misure. Entrambe le funzioni partono dalla sezione
    **Misure**{.ui} e nessuna delle due accetta una misura ancora in corso.

## Che cos’è un’analisi {#what}

Un’analisi è un calcolo su misure concluse che un plugin mette a disposizione: un fit, una figura di merito, una tabella con un
numero per ciascuna misura. NanoApp propone soltanto le analisi adatte alle misure selezionate; una volta scelta l’analisi e
compilato il suo modulo, il risultato viene conservato come una nuova misura, collegata alle misure che ha letto.

```mermaid
flowchart LR
  R["Misure selezionate"]:::made --> A["Analisi"]:::plugin --> N["Nuova misura"]:::made
  N -. "Misure in ingresso" .-> R
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
  classDef made fill:#2563eb,stroke:#2563eb,color:#ffffff,font-weight:600
```

Il plugin `fet-analyses`, fornito con NanoApp, ne offre quattro per i transistor a effetto di campo: **Tensione di soglia**,
**Transconduttanza e mobilità**, **Resistenza di uscita** e **Perdita di gate**. Sono solo esempi, perché qualunque plugin può
aggiungere analisi proprie (come spiegato in [Scrivere un’analisi](../write/analysis.md)); per una curva di trasferimento ne
vengono suggerite tre. Per i dispositivi di tipo p i dati vengono specchiati, mentre per la mobilità servono lunghezza e
larghezza del canale e capacità dell’ossido.

## Scegliere un’analisi {#analyse}

Selezionare una o più misure, oppure aprirne una, e premere <kbd>Shift A</kbd>; in alternativa scegliere **Analizza…**{.ui}
nel menu della misura o nella misura aperta. (Il tasto <kbd>A</kbd> da solo serve invece a passare da
**Questo progetto**{.ui} a **Tutti i progetti**{.ui}.) Una misura ancora in corso non viene accettata (si veda [Un’analisi o un confronto viene rifiutato](problems.md#analysis-problems)).

Si apre un elenco con il campo **Cerca tra le analisi**{.ui} già pronto per scrivere:

- L’elenco contiene le analisi adatte, cioè quelle che trovano in ogni misura selezionata le colonne che servono, con l’unità
  giusta, e che accettano quel numero di misure. NanoApp lo stabilisce dalle dichiarazioni dei plugin, senza avviare nulla.
- In cima, sotto **Suggerite**{.ui}, compaiono le analisi consigliate dall’esperimento che ha prodotto la misura. Le altre
  seguono raggruppate sotto il nome del loro plugin; se un plugin ne ha molte, quelle in eccesso vengono raccolte sotto
  `Mostra 3 altre`.
- Una riga attenuata indica quante analisi richiedono colonne che le misure non hanno. Con un clic sulla riga, queste analisi
  compaiono in grigio, ciascuna con il motivo: `richiede una colonna in V per «vg»`, `non si adatta a queste misure`.
- Scrivendo si filtra l’elenco. <kbd>↑</kbd> <kbd>↓</kbd> spostano la selezione, <kbd>Pag ↑</kbd> <kbd>Pag ↓</kbd> la
  spostano di sei righe, <kbd>↵</kbd> (o un clic) sceglie e <kbd>Esc</kbd> chiude.

### Il modulo {#form}

Il modulo è lo stesso di un esperimento: impostazioni con unità e limiti, poi **Avvia**{.ui}. Ci sono però due parti proprie
delle analisi:

- **Colonne**{.ui} contiene un elenco per ogni colonna che l’analisi legge, e in ciascuno NanoApp preseleziona una
  colonna in base al nome (`vg` trova `vg`, `VG` o `v_g`); se non basta, riprende la colonna scelta l’ultima volta per la
  stessa analisi, e altrimenti la prima con l’unità giusta. Se un elenco riporta **scegliere una colonna** o **non è una colonna di queste misure**, va
  scelta un’altra colonna; una colonna facoltativa può restare vuota.
- I campi del campione, come lunghezza e larghezza del canale. Ripartono dai valori inseriti l’ultima volta per quel campione e
  vengono salvati quando si preme **Avvia**{.ui}, così ognuno va scritto una volta sola. Se i campioni sono più di uno, c’è una
  scheda `Campione S12` per ciascuno, e l’analisi viene eseguita una volta per ogni insieme di misure con gli stessi valori nei
  campi del campione; tutte le righe confluiscono però in un unico risultato. Un insieme che ha troppe misure, o troppo poche,
  per l’analisi non parte, e il messaggio indica di quale campione si tratta.

**Avvia**{.ui} resta disattivato finché tutte le colonne e tutti i campi necessari non hanno un valore. Mentre l’analisi è in
corso il modulo rimane aperto e offre **Ferma**{.ui}; al termine il risultato si apre da solo. **Annulla**{.ui} chiude il
modulo.

### Il risultato {#result}

Il risultato è una nuova misura, salvata nel progetto della prima misura letta. Il suo nome è formato dal nome dell’analisi e
dal numero di misure (`Tensione di soglia · 4 misure`), oppure, se alla misura è stato dato un nome, da quel nome. Come campione
prende quello comune alle misure in ingresso. Nell’elenco **Misure**{.ui} ha un’icona propria e si può cercare con il nome
dell’analisi.

La sua pagina è uguale a quella di qualsiasi misura (si veda [Aprire una misura](runs.md#open)), con grafici, tabella,
**Registro**{.ui} e dettagli, e allo stesso modo si può esportare, rinominare e spostare. Al posto di **Strumenti**{.ui}, però,
riporta **Misure in ingresso**{.ui}, cioè un collegamento a ciascuna misura letta con il giorno in cui è stata fatta; se una di
queste è nel cestino o non si trova più, il collegamento appare attenuato e porta l’indicazione **Nel cestino**{.ui} o
**Non trovata**{.ui}. Le misure lette, a loro volta, mostrano **Analisi di questa misura**{.ui}: i collegamenti alle cinque
più recenti, seguiti da `e altre 3`.

Se l’analisi non va a buon fine o viene fermata, il risultato viene conservato comunque, con l’esito corrispondente
(**Fallita**{.ui} o **Fermata**{.ui}), e il registro ne spiega il motivo; il modulo riporta a parte le parole del plugin.

## Confrontare le misure {#compare}

Selezionare due o più misure e premere <kbd>C</kbd>, oppure **Confronta**{.ui}, accanto ad **Analizza…**{.ui}; finché le
misure selezionate sono meno di due, il pulsante riporta **Scegliere due o più misure**{.ui}. NanoApp legge le misure e
riporta su un’unica figura ogni grafico che tutte dichiarano, con una scheda per grafico e un colore per misura.

- Si confrontano solo i grafici che hanno le stesse colonne su entrambi gli assi. I grafici con più curve e le mappe restano
  esclusi, e una riga lo segnala; se le misure non hanno nulla in comune, la pagina riporta
  **Queste misure non hanno nessun grafico in comune.**
- È escluso anche un grafico che dichiarano solo alcune delle misure. Una nota sotto le schede li nomina tutti: «Non in tutte le misure, escluse: V_g e i_ds; i_g.» Compare quando una misura non ha un grafico che le altre hanno, ad esempio una fatta con una versione più vecchia dell’esperimento.
- La legenda indica ciò che distingue le misure: i parametri che hanno valori diversi (`Vds = 5 V`); in mancanza di questi,
  le colonne che hanno un solo valore per misura, e in ultima istanza i nomi delle misure.
- Le misure di una [serie](run.md#series-repeat) sono disegnate con una curva per passo, colorata secondo il valore del passo.
- Ogni scheda ha gli interruttori del grafico, come quello di una misura: **Scala logaritmica**{.ui} disegna il valore assoluto, che
  è il modo in cui si legge una curva di trasferimento. Sono disegnate anche le opzioni del grafico (secondo asse, intervalli, linee
  di riferimento, stile); ogni misura tiene il suo colore. **Ultimi punti**{.ui} qui non c’è: le misure hanno lunghezze diverse, quindi una finestra sugli ultimi punti non avrebbe senso fra l’una e l’altra.

**Esporta PNG**{.ui} salva un’immagine per ogni grafico (`compare-<x>-<y>.png`), mentre **Esporta CSV**{.ui} scrive
`compare.csv`, con una serie per misura; entrambi finiscono nella cartella `exports` della prima misura.
**Mostra cartella**{.ui} apre la cartella, e come per [una singola misura](runs.md#export) nessun file viene sovrascritto. Con
<kbd>Esc</kbd> o **Tutte le misure**{.ui} si torna all’elenco.

### Sweep di andata e ritorno {#directions}

Un grafico può chiedere che le due direzioni di uno sweep siano disegnate separatamente: l’andata a tratto pieno, il ritorno
tratteggiato e ogni ciclo in una diversa sfumatura del colore della curva. È il caso della curva di trasferimento, dove così
un’eventuale isteresi salta subito all’occhio. La resa è la stessa durante la misura, in una misura salvata, nel confronto e
nei PNG esportati.
