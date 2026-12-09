# Confrontare e analizzare le misure

!!! abstract "In breve"
    **Analizza** applica un'analisi a misure già fatte; il risultato è una misura nuova, collegata ai suoi ingressi.
    **Confronta** sovrappone i loro grafici. Entrambe partono dalla schermata **Misure**{.ui} e non accettano una misura ancora in corso.

## Che cos'è un'analisi {#what}

Un'analisi è ciò che un plugin offre per calcolare a partire da misure finite: un fit, una figura di merito, una tabella con un
numero per misura. NanoApp elenca solo le analisi adatte alle misure selezionate; se ne sceglie una, si compila il suo modulo e il
risultato viene conservato come misura nuova, collegata a quelle da cui è stata letta.

```mermaid
flowchart LR
  R["Misure selezionate"]:::made --> A["Analisi"]:::plugin --> N["Misura nuova"]:::made
  N -. "Misure in ingresso" .-> R
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
  classDef made fill:#2563eb,stroke:#2563eb,color:#ffffff,font-weight:600
```

Il plugin di serie `fet-analyses` ne offre quattro per i transistor a effetto di campo: **Tensione di soglia**, **Transconduttanza
e mobilità**, **Resistenza di uscita** e **Perdita di gate**. Sono esempi: ogni plugin può aggiungere le proprie (vedi
[Scrivere un'analisi](../write/analysis.md)), e una curva di trasferimento ne suggerisce tre. Un dispositivo di tipo p viene
specchiato, e la mobilità richiede lunghezza e larghezza del canale e capacità dell'ossido.

## Scegliere un'analisi {#analyse}

Selezionare una o più misure, o aprirne una, e premere <kbd>Shift A</kbd>; oppure **Analizza…**{.ui} nel menu della misura o sulla
misura aperta. (<kbd>A</kbd> da solo cambia **Questo progetto**{.ui} e **Tutti i progetti**{.ui}.) Una misura ancora in corso viene
rifiutata.

Si apre una lista con **Cerca tra le analisi**{.ui} pronto:

- Contiene le analisi adatte: quelle le cui colonne esistono, con l'unità giusta, in ogni misura selezionata, e che accettano quel
  numero di misure. NanoApp lo decide dalle dichiarazioni dei plugin, senza avviare nulla.
- **Suggerite**{.ui} vengono per prime: quelle che consiglia l'esperimento che ha fatto la misura. Seguono le altre, sotto il nome
  del loro plugin; un plugin con molte analisi piega il resto sotto `e altre 3`.
- Una riga attenuata conta quelle che richiedono colonne assenti. Un clic le mostra in grigio, ognuna con il motivo:
  `richiede una colonna in V per «vg»`, `non si adatta a queste misure`.
- Scrivendo si filtra. <kbd>↑</kbd> <kbd>↓</kbd> si spostano, <kbd>Pag ↑</kbd> <kbd>Pag ↓</kbd> di sei, <kbd>↵</kbd> (o un clic)
  sceglie, <kbd>Esc</kbd> chiude.

### Il modulo {#form}

Il modulo è quello di un esperimento: impostazioni con unità e limiti, poi **Avvia**{.ui}. Due parti sono specifiche:

- **Colonne**{.ui}: una lista per ogni colonna che l'analisi legge. NanoApp preseleziona dal nome (`vg` trova `vg`, `VG` o `v_g`),
  poi dalla colonna scelta l'ultima volta per questa analisi, poi dalla prima con l'unità giusta. Una lista con **scegli una
  colonna** o **non è una colonna di queste misure** richiede un'altra scelta; una colonna facoltativa può restare vuota.
- I campi del campione, come lunghezza e larghezza del canale. Partono da quanto scritto l'ultima volta per quel campione e si
  salvano con **Avvia**{.ui}, così ciascuno si scrive una volta sola. Con più campioni c'è una scheda `Campione S12` per ciascuno,
  e l'analisi gira una volta per ogni insieme di misure con gli stessi campi del campione, tutte le righe in un solo risultato.
  Un insieme con troppe poche o troppe misure per l'analisi non parte, e il messaggio nomina il campione.

**Avvia**{.ui} resta spento finché ogni colonna e ogni campo necessario ha un valore. Mentre l'analisi lavora il modulo resta
aperto con **Ferma**{.ui}; alla fine il risultato si apre da solo. **Annulla**{.ui} chiude il modulo.

### Il risultato {#result}

Il risultato è una misura nuova nel progetto della prima misura letta, con il nome dell'analisi e il numero di misure
(`Tensione di soglia · 4 misure`), oppure il nome della misura quando ce n'è uno. Prende il campione comune agli ingressi. Nella
lista **Misure**{.ui} ha un'icona propria e si trova con il nome dell'analisi.

La sua pagina è quella di una misura qualunque (vedi [Aprire una misura](runs.md#open)): grafici, tabella, **Registro**{.ui},
dettagli, esportazione, rinomina, spostamento. Al posto di **Strumenti**{.ui} ha **Misure in ingresso**{.ui}, un collegamento a
ogni misura letta con il giorno in cui è stata fatta; una nel cestino o mancante è attenuata, con **Nel cestino**{.ui} o **Non trovata**{.ui}. Le misure lette mostrano **Analisi di questa misura**{.ui}: le cinque più recenti come collegamenti, poi
`e altre 3`.

Se l'analisi fallisce o viene fermata, il risultato resta con quell'esito (**Fallita**{.ui} o **Fermata**{.ui}) e il registro dice
perché.

## Confrontare le misure {#compare}

Selezionare due o più misure e premere <kbd>C</kbd>, oppure **Confronta**{.ui} accanto a **Analizza…**{.ui} (dice **Scegliere due o più misure**{.ui} finché non bastano). NanoApp legge le misure e disegna ogni grafico che dichiarano tutte su un'unica figura: una
scheda per grafico, un colore per misura.

- Si condividono solo i grafici con le stesse colonne sui due assi. Un grafico con più curve o una mappa viene escluso e una riga
  lo dice; senza grafici comuni la pagina dice **Queste misure non hanno grafici in comune.**
- La legenda dice che cosa distingue le misure: i parametri con valori diversi (`Vds = 5 V`), altrimenti le colonne con un solo
  valore per misura, altrimenti i nomi delle misure.
- Ogni scheda ha **Lineare**{.ui} e **Log**{.ui} per l'asse y; un asse logaritmico disegna il valore assoluto, come si legge una
  curva di trasferimento.

**Esporta PNG**{.ui} scrive un'immagine per grafico (`compare-<x>-<y>.png`) ed **Esporta CSV**{.ui} scrive `compare.csv`, una serie
per misura, entrambi nella cartella `exports` della prima misura. **Mostra cartella**{.ui} la apre; non si sovrascrive nulla,
come con [una misura sola](runs.md#export). <kbd>Esc</kbd> o **Tutte le misure**{.ui} riporta alla lista.

### Sweep di andata e ritorno {#directions}

Un grafico può chiedere di disegnare a parte le due direzioni di uno sweep: l'andata a tratto pieno, il ritorno tratteggiato, ogni
ciclo in una sfumatura del colore della curva. La curva di trasferimento lo fa, così un'isteresi si vede subito. Vale mentre la
misura va, in una misura salvata, nel confronto e in un PNG.
