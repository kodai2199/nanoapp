# Impulsi

L’esperimento **Impulsi** porta un canale a ogni valore di un file, uno dopo l’altro, e dopo ciascuno legge entrambi i canali.
Il file è dell’utente: una colonna di tensioni in un file CSV, Feather o Parquet. L’altro canale resta a un valore, oppure ne assume
diversi a turno.

!!! abstract "In breve"
    Si sceglie il file, si controlla ciò che l’app ha capito, si sceglie il canale a impulsi e si preme **Avvia**{.ui}. Ogni valore è
    controllato prima che qualcosa venga acceso. La misura tiene ogni riga, nell’ordine del file.

Servono due canali di un source meter: un **Gate** e un **Drain**. Per collegarli e aprire la pagina si vedano
[Gli strumenti](instruments.md) e [Gli esperimenti](experiments.md).

## Scegliere il file {#file}

Sotto **File degli impulsi**, si preme **Scegli…**{.ui}. Un file è `.csv`, `.txt`, `.tsv`, `.feather`, `.arrow` o `.parquet`, e
pesa al massimo 10 MB. Finché non è scelto, la pagina dice «Scegliere un file per “File”»; se è troppo grande dice, ad
esempio, «pulses.csv pesa 14 MB, oltre il limite di 10 MB».

NanoApp legge subito il file e compila i campi sotto. Finché nessun file è caricato, si vede solo il campo del file.

| Campo | Che cosa contiene |
|---|---|
| **Colonna** | Le colonne di numeri del file. L’app ne sceglie una (si veda sotto); si può cambiarla. |
| **Riga di intestazione** | Se la prima riga dà il nome alle colonne. Solo per i CSV. |
| **Delimitatore** | **Virgola**, **Punto e virgola** o **Tabulazione**. Solo per i CSV. |
| **Separatore decimale** | Un punto o una virgola. Solo per i CSV. |

Se se ne cambia uno, il file viene riletto con la scelta fatta. Un file nuovo è riletto da capo.

### Come si legge un CSV {#csv}

L’app guarda la prima riga. Un punto e virgola o una tabulazione lì è il delimitatore, altrimenti una virgola. Un file senza
riga di intestazione, le cui virgole non dividono tutte le righe allo stesso modo, è una colonna con virgole decimali. La
prima riga è un’intestazione, a meno che tutte le sue celle siano numeri. Le virgole decimali si leggono quando il
delimitatore non è una virgola. Ogni riga deve avere tanti campi quanti la prima, altrimenti il file è rifiutato, con il
nome della riga.

Alcuni file si possono leggere in due modi. `0,5` e `1,5` su due righe, senza intestazione, sono una colonna di virgole
decimali (0.5 e 1.5 V) quando una riga successiva non ha la virgola, e due colonne (0 e 1 V, 5 e 5 V) quando ogni riga ce
l’ha. Un’intestazione come `Gate voltage, V` con la virgola senza virgolette si legge come due colonne. L’app non
ferma: si controlla la lettura e, se è sbagliata, si cambia **Delimitatore** o **Separatore decimale**.

### Feather e Parquet {#columns}

Un file Feather o Parquet non ha riga di intestazione, delimitatore né separatore decimale, quindi questi tre campi restano
nascosti. Una colonna con una cella vuota è rifiutata.

### Quale colonna {#column}

Se il file ha una sola colonna di numeri, quella. Altrimenti la prima il cui nome somiglia al canale a impulsi (un nome che
inizia con `vg` o contiene `gate` per il gate; che inizia con `vds` o `vd`, o contiene `drain` o `bias`, per il drain),
altrimenti la prima colonna di numeri. Se ne sceglie un’altra dall’elenco.

### L’anteprima {#preview}

Sotto il campo **File degli impulsi** una nota dice come è stato letto il file, ad esempio «Letto come CSV: punti e virgola,
virgole decimali, una riga di intestazione. Colonna Vg (1 di 2), 40 valori, da 0 a 5 V; primi: 0, 5, 0, 5, 0, 5, …». La nota
segue ogni modifica dei campi sotto. Un piccolo disegno accanto ai campi mostra i livelli del file. Un file lungo è sfoltito
fino a ciò che sta nello spazio.

![Il modulo Impulsi con un file scelto: la nota sotto il campo del file, i campi sotto e il disegno dei livelli](../assets/pictures/run-pulses-form.png)

Se il
file è rifiutato, il campo diventa rosso con la riga e il motivo, ad esempio «pulses.csv, riga 41: '1,2x' non è un numero.
Nessuna riga è stata saltata.» L’app non salta mai una riga: un valore mancante, non numerico o infinito rifiuta l’intero
file. Si corregge il file, oppure si cambia **Colonna** o un campo del CSV. Un file che non è testo UTF-8 è rifiutato («pulses.csv non è
testo UTF-8»), e lo stesso vale per un CSV con **Delimitatore** e **Separatore decimale** uguali («Il delimitatore e il
separatore decimale devono essere diversi»).

Se il file cambia sul disco dopo essere stato letto, il campo dice «cambiato sul disco: rileggerlo» e offre
**Rileggi**{.ui}. Nulla cambia finché non lo si preme ([Un parametro che è un file](experiments.md#file)).

La nota è uguale alla prima riga di [Prima di questa misura](#confirm).

## Preparare la misura {#form}

Ci sono quattro intestazioni.

**Impulsi**

- **Canale a impulsi**: **Gate** (all’inizio) o **Drain**.
- **Fronti**: **A rampa** o **Diretti**. Si veda [Fronti](#edges).
- **Attesa dopo ogni valore**: 0.4 s all’inizio, da 0 a 86 400 s. L’attesa inizia quando il livello è impostato. Non è la
  larghezza di un impulso: rampe e letture aggiungono tempo, e i tempi reali sono salvati.

**File degli impulsi**: il file e i suoi campi, come sopra.

**Altro canale**: Vds quando si pulsa il gate, Vg quando si pulsa il drain.

- **Uso**: **Fisso** o **Spazzato**.
- **Valore**: la tensione, per **Fisso** (all’inizio 0 V).
- **Inizio**, **Fine** e **Punti**: per **Spazzato** (all’inizio 0 V, 0.01 V, 3). I punti sono distribuiti in modo uniforme
  dall’inizio alla fine.
- **Attesa dopo una modifica**: 0.4 s all’inizio, dopo che l’altro canale passa a un nuovo valore.

**Su questa misura**: nome, campione e note, come per ogni misura ([Dare un nome alla misura](run.md#details)).

### Fronti {#edges}

**A rampa** porta il canale a ogni valore a passi, nei limiti del canale, come ogni misura. **Diretti** invia il nuovo livello
con un solo comando, per un vero fronte d’impulso. Alla prima riga si arriva sempre a rampa.

Un salto diretto richiede che il canale lo ammetta: si imposta il suo **Salto diretto massimo** negli
[strumenti](instruments.md#limits). Un canale senza questo limite non ammette salti diretti.

## Che cosa controlla il modulo {#checks}

Ogni problema rende rosso il suo campo, con il motivo, e **Avvia**{.ui} resta spento.

- Nessun file, oppure un file rifiutato.
- Un livello oltre la tensione massima del canale (mai oltre 200 V): «Riga 12, 70 V: oltre la tensione massima del gate,
  60 V». Lo stesso vale per il valore o per gli estremi dell’altro canale.
- Con **Diretti**, un salto fra due righe più grande del salto diretto massimo del canale, che rende rosso **Fronti**: «Dalla
  riga 12 alla 13 il salto è di 10 V; il gate ammette salti diretti fino a 1 V». Se il canale non ne ha: «Il gate non ha
  salti diretti: impostane uno nella pagina Strumenti». L’ultima riga non è confrontata con 0 V: la fine della misura
  riporta il canale a zero.
- Uno sweep con inizio e fine uguali: «Uno sweep ha bisogno di due estremi diversi».
- Lo stesso canale scelto per il gate e per il drain.

Dove il modulo non può vedere tutto, la misura controlla di nuovo all’avvio, prima che qualsiasi uscita sia accesa: si
chiede al driver di ciascun canale di ogni livello e di 0 V, quindi un livello oltre l’intervallo del modello, o che il
limite di corrente non consente, ferma la misura prima che cominci.

## Che cosa fa la misura {#run}

1. Scrive nel registro che cosa sta per fare: il canale a impulsi, il file, la colonna e la lettura, poi la sorgente di
   tensione di ciascun canale e il suo livello.
2. Per ogni valore dell’altro canale: il canale a impulsi va a 0 V, l’altro canale va al suo valore e la misura aspetta
   l’**Attesa dopo una modifica**.
3. Per ogni riga del file: il canale a impulsi va al valore della riga (a rampa con **A rampa**, con un solo comando con
   **Diretti**), la misura aspetta, legge entrambi i canali e salva un punto.
4. Alla fine, con **Ferma** e in caso di errore, entrambi i canali tornano a 0 V.

**Ferma**{.ui} agisce fra due passi di una rampa e durante ogni attesa, e conserva i punti presi. **Pausa**{.ui} lascia le
uscite dove sono, come in ogni misura; il registro lo dice. Una lettura fuori intervallo o che non è un numero ferma la
misura.

### L’uscita del canale {#output-check}

Un canale Keithley ha un interruttore, **Ferma la misura se questa uscita si spegne**, negli
[strumenti](keithley.md#output-check). Se è attivo, la misura si ferma con un messaggio se l’uscita si è spenta durante la
misura, e l’altro canale torna a 0 V. [Prima di questa misura](#confirm) dice, per ogni canale, se l’interruttore è attivo.

## In diretta {#live}

**In diretta** mostra un grafico alla volta; le schede sopra il grafico, o <kbd>Alt 1</kbd> a <kbd>Alt 4</kbd>, passano
dall’uno all’altro. Sono quattro:

- **V_g e i_ds** (con il drain a impulsi, **V_ds e i_ds**): il livello a impulsi sull’asse sinistro, i_ds su quello destro,
  rispetto al numero del punto.
- **i_g**: la corrente di gate, rispetto al numero del punto.
- Gli stessi due, rispetto al tempo, chiamati «…, tempo»: il tempo è quello in cui il livello è stato impostato, dall’inizio
  della misura.

Ogni valore dell’altro canale ha il suo colore. Ogni grafico ha **Ultimi punti**{.ui}, spento all’inizio, con il suo numero
(300): attivo, il grafico disegna solo gli ultimi punti e scorre ([Leggere il grafico](run.md#plot)).

![In diretta durante una misura a impulsi: il livello a impulsi e i_ds rispetto al numero del punto](../assets/pictures/run-pulses-live.png)

La riga di avanzamento conta i punti: «41 di 200 punti». Sotto il grafico, la riga delle letture mostra i valori dell’ultimo
punto, e la riga sotto dice a che punto del file è la misura: «ripetizione 2 di 3 · riga 41 di 200». Con una sola ripetizione
dice solo «riga 41 di 200». Il registro nomina ogni ripetizione quando comincia.

## I dati salvati {#data}

La misura è salvata come ogni altra ([Le tue misure](runs.md)). Ogni punto ha queste colonne:

| Colonna | Significato |
|---|---|
| **Punto**, **Ripetizione**, **Riga** | Il numero del punto; quale valore dell’altro canale (da 1); quale riga del file (da 1). |
| **V_g**, **V_ds** | I livelli richiesti. |
| **V_g letta**, **V_ds letta** | Le tensioni che i canali misurano. |
| **i_ds**, **i_g** | Le correnti di drain e di gate. |
| **Livello impostato a** | I secondi dall’inizio della misura in cui il livello è stato impostato. |

La cartella `inputs` contiene una copia del file, così la misura si può rileggere più avanti. Il registro riporta la
colonna e le impostazioni di lettura. Di ciascuno dei quattro grafici si salvano un CSV e un PNG, come per ogni misura
([Esportare](runs.md#export)).

## Prima di questa misura {#confirm}

**Avvia**{.ui} (<kbd>Ctrl ↵</kbd>) apre **Prima di questa misura**{.ui}. Vi si legge:

- come è stato letto il file, ad esempio «Letto come CSV: punti e virgola, virgole decimali, una riga di intestazione.
  Colonna V_g (2 di 3), 200 valori, da −5 a 5 V; primi: 0, 5, 0, 5, 0, 5, …»;
- la colonna a impulsi, il numero di valori, il loro intervallo e i fronti (con **Diretti**, il salto più grande e il limite
  del canale);
- il valore o i valori dell’altro canale, e l’attesa dopo una modifica;
- il numero di punti e il tempo («circa 3 min», con l’attesa dopo ogni valore, più rampe e letture);
- ogni canale con il modello dello strumento e il suo limite di corrente, ad esempio «Gate: k:a (Keithley 2612), limite di
  corrente 1 µA»;
- per ogni interruttore che i driver dei canali offrono, se è attivo: «Ferma la misura se questa uscita si spegne: attivo
  per il gate, non attivo per il drain (si imposta nella pagina Strumenti)»;
- «Entrambe le uscite vengono accese e riportate a 0 V alla fine, con Stop e in caso di errore».

![Prima di questa misura per una misura a impulsi: come è stato letto il file, i livelli, il modello di ogni canale e la sua verifica dell’uscita](../assets/pictures/run-pulses-confirm.png)

<kbd>Ctrl ↵</kbd> avvia la misura. <kbd>Esc</kbd> o **Annulla**{.ui} non avvia nulla.
