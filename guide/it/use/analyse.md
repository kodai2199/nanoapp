# Confrontare e analizzare le misure

Due cose che puoi fare con le misure che hai già. **Confronta** disegna i loro grafici uno sopra l'altro.
**Analizza** esegue su di esse un'analisi: un fit, un numero per ogni misura. Il risultato è una nuova misura, conservata come le altre.

## Confrontare {#compare}

Nella schermata **Misure**{.ui} seleziona due o più misure (vedi [Cestino](runs.md#trash) per selezionarne più d'una) e premi
<kbd>C</kbd>, oppure il pulsante **Confronta**{.ui} accanto a **Analizza…**{.ui}. NanoApp legge le misure e disegna ogni grafico che
dichiarano tutte su un'unica figura, una scheda per grafico, un colore per misura.

- Si condividono solo i grafici con le stesse colonne sui due assi. Un grafico con più curve o una mappa viene lasciato
  fuori, e una riga lo dice. Se nessun grafico è in comune la pagina dice **Queste misure non hanno grafici in comune.**
- Una misura ancora in corso non si può confrontare. Aspetta che finisca.
- La legenda dice che cosa distingue le misure: i parametri i cui valori non sono uguali in tutte (`Vds = 5 V`), altrimenti
  le colonne che hanno un solo valore in ciascuna misura, altrimenti i nomi delle misure.
- Ogni scheda ha **Lineare**{.ui} e **Log**{.ui} per l'asse y. Un asse logaritmico disegna il valore assoluto, come si legge una curva di trasferimento.

**Esporta PNG**{.ui} scrive un'immagine per ogni grafico, chiamata `compare-<x>-<y>.png`, ed **Esporta CSV**{.ui} scrive
`compare.csv`, con una serie per ogni misura. I file vanno nella cartella `exports` della prima misura, e il messaggio dice
dove. **Mostra cartella**{.ui} la apre. NanoApp non sovrascrive mai un file, come con
[una misura sola](runs.md#export). Premi <kbd>Esc</kbd> o **Tutte le misure**{.ui} per tornare alla lista.

### Sweep di andata e ritorno {#directions}

Un grafico può chiedere di disegnare a parte le due direzioni di uno sweep: l'andata a tratto pieno, il ritorno tratteggiato, e
ogni ciclo in una sfumatura del colore della curva. La curva di trasferimento lo fa, così un'isteresi si vede subito. Vale
mentre la misura va, in una misura salvata, nel confronto e in un PNG.

## Analizzare {#analyse}

Seleziona una o più misure, oppure aprine una, e premi <kbd>Shift A</kbd>. Puoi anche usare **Analizza…**{.ui} nel menu della misura e
il pulsante con lo stesso nome in una misura aperta. (<kbd>A</kbd> da solo continua a passare da **Questo progetto**{.ui} a **Tutti i progetti**{.ui}.)

Si apre una lista con il campo di ricerca pronto, **Cerca tra le analisi**{.ui}:

- Contiene solo le analisi adatte: quelle le cui colonne esistono, con l'unità giusta, in ogni misura selezionata, e
  che accettano quel numero di misure. NanoApp lo decide dalle dichiarazioni dei plugin, senza avviare nulla.
- **Suggerite**{.ui} vengono per prime: quelle che consiglia l'esperimento che ha fatto la misura. Poi le altre, sotto il nome del
  loro plugin; un plugin con molte analisi piega il resto sotto `e altre 3`.
- Una riga attenuata dice quante altre richiedono colonne che queste misure non hanno. Cliccala per vederle, in grigio, ognuna con il motivo:
  `richiede una colonna in V per «vg»`, `non si adatta a queste misure`.
- Scrivi per filtrare. <kbd>↑</kbd> <kbd>↓</kbd> si muovono, <kbd>↵</kbd> (o un clic) sceglie, <kbd>Esc</kbd> chiude.

### Il modulo {#form}

Il modulo è quello di un esperimento: le impostazioni con unità e limiti, e **Avvia**{.ui}. Due parti sono
proprie delle analisi:

- **Colonne**{.ui}: una lista per ogni colonna che l'analisi legge. NanoApp ne sceglie una per te, dal nome (`vg` trova `vg`, `VG`
  o `v_g`), poi quella che hai scelto l'ultima volta per questa analisi, poi la prima colonna con l'unità giusta. Se una
  lista dice **scegli una colonna** o **non è una colonna di queste misure**, scegline un'altra. Una colonna facoltativa può restare vuota.
- I campi del campione, come la lunghezza e la larghezza del canale. Sono riempiti con quello che hai scritto l'ultima volta per quel campione e salvati
  quando premi **Avvia**{.ui}, così ognuno si scrive una volta sola. Con misure di più campioni c'è una scheda
  `Campione S12` per ciascuno, e un valore per ogni campione. L'analisi gira allora una volta per ogni insieme di misure i cui
  campi del campione hanno gli stessi valori, e tutte le sue righe finiscono in un solo risultato; con un solo campione, il caso comune, gira una volta.
  Se uno di questi insiemi ha troppe poche o troppe misure per l'analisi, non parte, e il messaggio nomina il campione.

**Avvia**{.ui} resta spento finché ogni colonna e ogni campo necessario ha un valore. Mentre l'analisi lavora il modulo
resta aperto con **Ferma**{.ui}; quando finisce, il risultato si apre da solo. **Annulla**{.ui} chiude il modulo.

### Il risultato {#result}

Il risultato è una nuova misura, nel progetto della prima misura che ha letto. Il nome è l'analisi e il numero di misure,
`Tensione di soglia · 4 misure`, oppure il nome della misura quando è una sola. Se le misure hanno lo stesso campione, lo ha anche lui. Nella
lista **Misure**{.ui} ha un'icona propria, e si può cercare con il nome dell'analisi.

La sua pagina è quella di una misura qualunque (vedi [Aprire una misura](runs.md#open)): grafici, tabella, **Registro**{.ui}, dettagli, esportazione, rinomina, spostamento.
Una scheda cambia. Al posto di **Strumenti**{.ui} ha **Misure in ingresso**{.ui}, un collegamento a ogni misura letta, con il giorno
in cui è stata fatta. Una misura spostata nel cestino, o non trovata, è mostrata attenuata con l'etichetta **Nel cestino**{.ui} o
**Non trovata**{.ui}. Le misure lette hanno una scheda **Analisi di questa misura**{.ui} con le cinque più recenti, ognuna un collegamento, poi una riga come `e altre 3`.

Se l'analisi fallisce o premi **Ferma**{.ui}, il risultato resta con quell'esito, **Fallita**{.ui} o **Fermata**{.ui}, e
il registro dice perché.

Per scrivere un'analisi tua, vedi [Scrivere un'analisi](../write/analysis.md).
