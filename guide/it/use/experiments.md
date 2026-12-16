# Esperimenti

Un esperimento è un tipo di misura, come la curva di trasferimento: arriva con un plugin e mette a disposizione un modulo da
compilare e un grafico. Insieme a NanoApp arrivano la curva di trasferimento, la curva di uscita e un source meter simulato; come si
aggiungono, si aggiornano o si nascondono i plugin è spiegato in [I plugin nelle Impostazioni](plugins.md).

!!! abstract "In breve"
    Nella schermata Esperimenti ogni esperimento ha una scheda, che indica anche se può partire. Aprendo la scheda si arriva al
    modulo, già compilato con i parametri dell’ultima misura fatta con quell’esperimento. Finché un campo contiene un valore
    sbagliato, **Avvia**{.ui} resta disattivato.

## Scegliere un esperimento {#choose}

Premere **Esperimenti**{.ui} nella barra laterale, oppure <kbd>2</kbd>. Il sottotitolo riporta quante schede ci sono ("1
esperimento trovato") e, se qualche plugin è danneggiato, quante non si riescono a leggere.

![L’elenco degli esperimenti](../assets/pictures/experiments.png)

Su ogni scheda compaiono:

- il nome dell’esperimento e il plugin da cui proviene, con la versione;
- **Serve**, cioè i ruoli che l’esperimento usa, raggruppati per tipo ("Serve gate e drain (source meter)"): sono gli stessi
  ruoli a cui si assegnano i canali sugli [strumenti](instruments.md#roles);
- se l’esperimento può partire: **Pronto**{.ui} in verde, altrimenti il primo motivo che lo impedisce, in ambra (in rosso per
  **NON in sicurezza**{.ui} e per un plugin che non si riesce a leggere, **Non elencato come esperimento**{.ui}), con un
  pulsante per rimediare: **Vai agli strumenti**{.ui}, **Vai alla misura**{.ui} o **Prepara**{.ui}. Mentre il plugin si
  prepara la scheda mostra il tempo trascorso e **Annulla**{.ui};
- l’etichetta **Ultima misura**{.ui}, sull’esperimento usato per ultimo in questo progetto. L’elenco si apre con questa scheda
  già selezionata, oppure con la prima se nel progetto non c’è ancora nessuna misura.

Per aprire una scheda basta un clic, oppure ci si sposta con <kbd>↑</kbd> <kbd>↓</kbd> e si preme <kbd>↵</kbd>. Il pulsante
grande in alto indica che cosa farà <kbd>↵</kbd>: **Apri**{.ui} o **Prepara**{.ui}, seguito dal nome dell’esperimento. Anche una
scheda che non può partire si apre, e la sua pagina spiega il perché. Per tornare agli strumenti c’è **Vai agli strumenti**{.ui}
(o <kbd>1</kbd>).

??? note "Dettagli: perché un esperimento non può partire"
    La scheda cita solo il primo motivo; la pagina dell’esperimento dice la stessa cosa sotto **Avvia**{.ui}.

    | Messaggio | Che cosa è successo | Che cosa fare |
    |---|---|---|
    | **Per gate serve un canale** | Al ruolo non è stato assegnato nessun canale. | Con **Vai agli strumenti**{.ui} scegliere un canale per il ruolo. |
    | **gate richiede questo tipo di strumento: Source meter (non Lock-in)** | Il canale del ruolo appartiene a un tipo di strumento diverso da quello richiesto dall’esperimento. Se i due tipi coincidono, al driver dello strumento manca una funzione che l’esperimento usa. | Scegliere sugli strumenti un canale del tipo giusto, oppure un altro strumento. |
    | **smu1 non è connesso** | Lo strumento del ruolo non è connesso. | Connetterlo dagli strumenti. |
    | **gate non ha limiti** oppure **gate ha limiti incompleti** | Il canale del ruolo non ha limiti di sicurezza, o non li ha tutti e tre. | Impostare i tre limiti sugli strumenti, oppure accettare di lavorare senza limiti. |
    | **gate è a 2.000 V: portare prima le uscite a zero** | Il canale non è a zero e non è un canale lasciato acceso che la misura riprenderebbe. | Con **Vai agli strumenti**{.ui} portare il canale a zero. Nella pagina dell’esperimento, sotto **Avvia**{.ui}, **Tutte le uscite a 0 V**{.ui} lo fa per tutti i canali. |
    | **Sources 1 lasciato acceso a 0.500 V: azzerarlo dagli strumenti** | Una misura precedente ha lasciato acceso il canale e questo esperimento non lo usa. Un canale che l’esperimento usa viene invece ripreso: la misura parte dal valore che ha. | Premere **Azzera**{.ui} sulla riga del canale, sugli strumenti (si veda [Un canale lasciato acceso](instruments.md#kept)), oppure usare quel canale nella misura. |
    | **Una misura è in corso: Curva di trasferimento** | Gli strumenti sono prestati a un’altra misura. | Aspettare, oppure premere **Vai alla misura**{.ui}. |
    | **NON in sicurezza: smu1 potrebbe essere ancora sotto tensione** | Non si è potuto confermare che un’uscita sia a zero. La scheda è rossa. | Controllare lo strumento e portarlo a zero dagli strumenti (si veda [Un’uscita non è a zero](problems.md#not-at-zero)). |
    | **Plugin non ancora preparato (solo la prima volta)** | L’ambiente del plugin non è ancora stato costruito. | Premere **Prepara**{.ui}, come spiegato [più avanti](#prepare). |
    | **Gli strumenti sono occupati** | Gli strumenti stanno muovendo delle uscite: è in corso **Tutte le uscite a 0 V**{.ui}, un canale sta raggiungendo il suo valore un passo alla volta, oppure una rampa è in pausa. | Attendere che finisca, oppure far riprendere sugli strumenti la rampa in pausa; **Vai agli strumenti**{.ui} porta lì. |
    | **Non si può avviare** | I canali assegnati ai ruoli non corrispondono a quanto l’esperimento richiede, ad esempio sono troppo pochi o troppi per un ruolo a elenco. | Controllare sugli strumenti i canali dei suoi ruoli. |

    Sotto **Avvia**{.ui} possono comparire altri tre motivi: **Questo esperimento non c’è più** (il suo plugin è stato spostato o
    rimosso dopo l’ultima lettura dell’elenco: rimetterlo a posto e riaprire l’elenco), **Il progetto si sta chiudendo** (non
    c’è nulla da fare: il progetto si sta lasciando) e **… è in modifica nelle Impostazioni; riprovare quando ha finito** (il
    plugin dell’esperimento è in modifica lì: attendere).

### Filtrare l’elenco {#filter}

Quando gli esperimenti sono molti conviene scrivere in **Filtra gli esperimenti**{.ui}, cui si arriva anche con <kbd>F3</kbd>.
Ogni parola scritta deve essere l’inizio di una parola del nome dell’esperimento, del plugin o (se il plugin è danneggiato) del
nome del file: "trans", ad esempio, trova "Curva di trasferimento". Il sottotitolo diventa "1 su 2 esperimenti". Il primo
<kbd>Esc</kbd> cancella il filtro e porta la selezione sull’elenco; un altro <kbd>Esc</kbd> porta alla **Panoramica**{.ui}. Se
nessuna scheda corrisponde, **Svuota il filtro**{.ui} le fa ricomparire tutte.

### Preparare un plugin la prima volta {#prepare}

Ogni plugin gira in un ambiente tutto suo, che viene costruito una volta sola. Finché non è pronto, la scheda dice
**Plugin non ancora preparato (solo la prima volta)**: basta premere **Prepara**{.ui}. Durante la costruzione la scheda mostra
**Preparazione del plugin (solo la prima volta)** con il tempo trascorso e un link **Annulla**{.ui}, e alla fine diventa
**Pronto**{.ui}. Per costruire l’ambiente serve il programma `uv`, da
[installare](https://docs.astral.sh/uv/getting-started/installation/) se sul computer non c’è.

### Se non c’è nessun esperimento o un plugin è danneggiato {#empty}

- **Nessun esperimento installato**{.ui} vuol dire che NanoApp non ha trovato nessun plugin. La schermata indica la cartella in
  cui metterli: **Apri la cartella**{.ui} la mostra nel gestore dei file e **Aggiorna**{.ui} ripete la ricerca.
- **Non si può aprire**{.ui} su una scheda indica un plugin danneggiato (la scheda dice anche **Non elencato come esperimento**).
  **Dettagli**{.ui} (o <kbd>D</kbd>) mostra che cosa non va, così da poterlo riferire a chi ha scritto il plugin.
- **I plugin si cercano in**{.ui}, sotto le schede, elenca le cartelle in cui NanoApp cerca, purché esistano: per prima la
  cartella `plugins` di NanoApp stesso (in un’installazione, quella fornita con il programma), poi quella che si trova nella
  cartella delle impostazioni, infine ogni cartella aggiunta come sorgente di plugin (si veda
  [I plugin nelle Impostazioni](plugins.md)), comprese quelle dei plugin nascosti. Facendo clic su una cartella la si apre nel
  gestore dei file.

## Compilare il modulo {#form}

La pagina di un esperimento contiene un modulo. Nella scheda **Parametri**{.ui} c’è un campo per ogni parametro: i parametri
sono le impostazioni dell’esperimento per una misura (intervallo dello sweep, passo, attesa…). Ogni campo ha accanto l’unità di
misura e, a volte, una riga di spiegazione. Quasi tutti i parametri sono numeri; alcuni si scelgono da un elenco, altri sono
interruttori.

All’apertura i campi riportano i parametri dell’ultima misura fatta con questo esperimento nel progetto (il campione, invece,
viene dalla misura più recente del progetto); se non ce ne sono, si parte dai valori predefiniti dell’esperimento.
**Predefiniti**{.ui} riporta ogni parametro al suo valore predefinito e dimentica i file scelti (un parametro file non ha un
valore predefinito: va scelto di nuovo con **Scegli…**{.ui}); i canali, **Nome**{.ui}, **Campione**{.ui} e **Note**{.ui} restano
come sono.

![Il modulo di un esperimento prima di avviare la misura](../assets/pictures/run-form.png)

Se un valore è sbagliato, il motivo compare sotto il campo; **Avvia**{.ui} resta disattivato e una riga indica quale campo
correggere.

??? note "Dettagli: i messaggi sotto i campi"
    | Messaggio | Che cosa è successo | Che cosa fare |
    |---|---|---|
    | **inserire un valore** | Il campo è vuoto. | Scrivere un valore. |
    | **non è un numero** | Il testo non è un numero. | Scrivere un numero; l’unità non fa parte del testo. |
    | **un numero intero** | Il parametro vuole un intero, come 21. | Scrivere un numero intero. |
    | **almeno 0.001 V** oppure **al massimo 100 V** | Il valore è sotto il minimo o sopra il massimo accettato dall’esperimento; il messaggio riporta il limite con la sua unità. | Scrivere un valore entro il limite. |
    | **scegliere uno della lista** | In un parametro a scelta non c’è un’opzione valida. | Sceglierne una dalla lista. |
    | **non è un parametro di questo esperimento** | Il modulo contiene un parametro che questo esperimento non ha. | Premere **Predefiniti**{.ui}. |
    | **non è un valore valido** | Il controllo proprio dell’esperimento rifiuta questo campo; sotto un parametro il motivo scritto dall’autore non compare. | Correggere il valore e i campi da cui dipende (si veda [I controlli propri dell’esperimento](#own-problems)). |
    | **scegliere un file** | Un parametro file non ha ancora un file. | Premere **Scegli…**{.ui}. |
    | **deve essere un file .csv**, **più grande di 64 kB**, **non si può leggere: …**, **non è un file su questo PC**, **il nome del file non può essere usato** | Il file ha l’estensione sbagliata, è troppo grande, non si è potuto aprire (segue il motivo del sistema), non è un file locale, oppure il suo nome è riservato o contiene caratteri vietati. | Scegliere un altro file, oppure correggere quello indicato. |
    | **cambiato sul disco: rileggerlo** | Il file è cambiato dopo essere stato letto. | Premere **Rileggi**{.ui}. |
    | **scegliere un canale**, **questo canale è già usato** | Un ruolo non ha nessun canale, oppure lo stesso canale è scelto due volte. | Scegliere un altro canale. |
    | **sceglierne almeno 2** oppure **sceglierne al massimo 4** | In un ruolo a elenco ci sono meno o più canali di quanti l’esperimento ne accetti. | Aggiungere o togliere blocchi. |
    | **smu1 · ch1 non è tra gli strumenti**, **questo canale non può finire così** | Un canale scelto in precedenza non è più sugli strumenti, oppure l’esperimento non ammette la fine scelta. | Scegliere di nuovo il canale, o un’altra fine. |

    La riga sotto **Avvia**{.ui} nomina il primo campo sbagliato ("Vds non è valido"); il motivo è sotto il campo.

Sotto **Parametri**{.ui}, nel riquadro **Più di una misura?**{.ui}, ci sono **Aggiungi alla coda**{.ui} e
**Aggiungi una serie…**{.ui}, descritti in [la coda](run.md#queue).

### Scegliere i canali {#roles-card}

Gli esperimenti che usano strumenti di tipi diversi, come lo sweep lock-in, hanno sopra **Parametri**{.ui} una scheda
**Canali**{.ui}, con un blocco per ogni ruolo. Ogni ruolo propone, con i rispettivi limiti, i canali che gli sono stati
assegnati sul [strumenti](instruments.md#roles), e qui si sceglie quali usare in questa misura. Siccome un canale non può mai servire due
ruoli, quelli già presi da un altro ruolo non vengono proposti.

![Il modulo dello sweep lock-in, con la scheda Canali sopra i parametri](../assets/pictures/run-lockin-form.png)

Un ruolo può presentarsi in tre modi:

- **Un canale**: una casella con il canale scelto, ad esempio `lockin1 · ref`.
- **Un canale, oppure nessuno**: la stessa casella, ma con **Nessuno**{.ui} come prima voce. Scegliendo **Nessuno**{.ui} la
  misura parte senza quello strumento e l’esperimento non scrive le colonne che lo riguardano.
- **Un elenco**: un titolo con il numero di canali ammessi, ad esempio **Sorgenti (da 0 a 6)**, e un blocco per ogni canale. Il
  pulsante tratteggiato **Aggiungi: Sorgente DC** aggiunge il primo canale libero, **×** toglie un blocco, <kbd>Alt ↑</kbd>
  <kbd>Alt ↓</kbd> lo spostano e <kbd>Canc</kbd> lo elimina. Quando tutti i canali di quel tipo sono occupati compare
  **Nessun canale libero.**{.ui}.

Sotto il canale, un blocco può avere anche dei **campi propri**. Nell’immagine ogni sorgente ha un campo **Uso**
(**Fisso**, **Interno** o **Esterno**) e i campi che ne dipendono: un **Valore** se la sorgente è fissa, **Inizio**, **Fine** e
**Punti** se fa da asse (si veda [Campi che compaiono quando servono](#when)). Ogni blocco ha i propri; la coda e la
registrazione della misura li conservano come i parametri, mentre una serie può variare solo un parametro.

Se l’esperimento lascia decidere che cosa fare di un canale alla fine della misura, il blocco ha anche **Alla fine**{.ui}:

- con **Azzera**{.ui} il canale torna a 0 V quando la misura termina;
- con **Lascia acceso**{.ui} resta alla tensione cui si trova, con l’uscita accesa, dopo una misura **Completata**{.ui} o **Fermata**{.ui}.
  Dopo una misura **Fallita**{.ui} NanoApp prova a portarlo a zero come tutti gli altri canali. La riga con l’esito lo segnala ("gate lasciato acceso a 1.200 V"), e sugli strumenti il canale risulta [lasciato acceso](instruments.md#kept).

Tutti gli altri canali vengono portati a zero alla fine della misura. Per i canali che possono soltanto restare accesi, come il
riferimento di un lock-in, non c’è niente da scegliere. Se un canale è già stato lasciato acceso, il suo blocco lo indica con
"lasciato acceso a 0.500 V".

![Una misura conclusa che ha lasciato acceso il gate](../assets/pictures/run-done-kept.png)

### Chiudere i campi che servono di rado {#groups}

Un modulo lungo è diviso in gruppi, ciascuno con un titolo (nell’immagine, **Reference** e **Tempi**). Un gruppo chiuso mostra
soltanto il titolo e **Mostra altro**{.ui}, mentre **Mostra meno**{.ui} lo richiude. NanoApp si ricorda quali gruppi sono aperti
finché il programma non viene chiuso, e un gruppo chiuso si apre da solo se uno dei suoi campi contiene un valore sbagliato.

### Campi che compaiono quando servono {#when}

Alcuni campi hanno senso solo per certi valori di un altro campo: un **Valore** per una sorgente fissa, **Inizio**, **Fine** e
**Punti** per una sorgente che fa uno sweep. Quando si cambia **Uso**, quindi, cambiano anche i campi. Un campo nascosto non viene
controllato, non viene salvato con la misura e non si può usare in una [serie](run.md#series).

### Usare un file come parametro {#file}

Un parametro può anche essere un file, ad esempio un elenco di valori di gate. **Scegli…**{.ui} legge il file subito, in modo
che l’esperimento ne possa controllare il contenuto, e il campo mostra poi nome e dimensione del file. Se il file non si può
leggere, è troppo grande o non è del tipo giusto, il modulo lo segnala.

Quando il file viene modificato sul disco dopo essere stato letto, il campo lo segnala con "cambiato sul disco" e propone
**Rileggi**{.ui}. Finché non lo si preme non cambia nulla, perché la misura usa esattamente il contenuto che il modulo ha
controllato. Quando la misura parte, NanoApp copia il file nella sua cartella.

![Un modulo con un file e il riepilogo da confermare](../assets/pictures/run-confirm-form.png)

### Vedere quali colonne scriverà la misura {#writes}

Sotto il modulo, la riga "Scrive:" elenca le colonne della tabella che la misura produrrà, ad esempio "Scrive: gate, X, Y".
L’elenco segue il modulo: se si esclude uno strumento facoltativo o si trasforma una sorgente in un asse, le colonne cambiano.
Sono le stesse colonne che finiscono nel CSV e nei grafici.

### I controlli propri dell’esperimento {#own-problems}

Oltre ai limiti dei singoli campi, un esperimento può controllare il modulo nel suo complesso, per esempio verificare che
l’armonica moltiplicata per la frequenza resti entro quello che il lock-in è in grado di fare. Un problema tiene spento
**Avvia**{.ui}: sotto un canale compare in rosso, con il motivo scritto dall’esperimento; sotto un parametro il campo dice
soltanto "non è un valore valido", senza il motivo dell’autore. Poiché il controllo viene eseguito dal programma
dell’esperimento mentre si scrive, il messaggio può arrivare con un attimo di ritardo.

### Confermare prima della misura {#before-run}

Alcuni esperimenti, prima di partire, mostrano un riepilogo. In questo caso **Avvia**{.ui} (o <kbd>Ctrl ↵</kbd>) apre la finestra
**Prima di questa misura**{.ui}, che elenca che cosa sta per succedere: il campione, il numero di punti, la durata, il fatto che
le uscite verranno accese. Il riepilogo lo prepara l’esperimento sul momento, mentre si aspetta.

- <kbd>Ctrl ↵</kbd> o **Avvia**{.ui} fanno partire la misura. <kbd>↵</kbd> da solo no, perché all’apertura il pulsante
  selezionato è **Annulla**{.ui}.
- **Annulla**{.ui} o <kbd>Esc</kbd> chiudono la finestra senza avviare niente.

Un esperimento senza riepilogo parte subito. Nella coda, ogni voce conserva il proprio riepilogo e lo ripropone prima di
partire, come spiegato in [quando la coda aspetta](run.md#hold).

Per dare un nome alla misura c’è **Dettagli (facoltativi)**{.ui}, sotto il modulo, descritto in
[Dare un nome alla misura](run.md#details).

## Gli esperimenti che arrivano con NanoApp {#shipped}

NanoApp porta con sé [la curva di trasferimento e la curva di uscita](instruments.md#roles), le analisi FET ([Analizzare una misura](analyse.md)) e
altre tre cose, descritte qui: una mappa della corrente di drain, un esperimento che aspetta una temperatura e un criostato simulato.

### Mappa gate–drain {#map}

**Mappa gate–drain** misura la corrente di drain su una griglia: il gate assume ogni valore da **Gate da** a **Gate a** e, per
ogni valore del gate, il drain viene fatto variare da **Drain da** a **Drain a**. Usa i ruoli `gate` e `drain`, entrambi source meter.

| Campo | Significato |
|---|---|
| **Gate da**, **Gate a**, **Passo del gate** | I valori del gate, uno per ogni linea della mappa. |
| **Drain da**, **Drain a**, **Passo del drain** | I valori del drain su ogni linea. |
| **Linee** | **Raster**: il drain viene percorso nello stesso verso su ogni linea e riportato all’inizio tra una linea e l’altra, alla velocità dei suoi limiti (mai con un salto solo). **Serpentina**: il drain viene percorso avanti e poi indietro, linea dopo linea, e non viene mai riportato all’inizio. |
| **Tempo di assestamento** | L’attesa dopo aver impostato ogni punto, prima di leggerlo. |
| **Tempo di assestamento per linea** | L’attesa dopo che il gate si è mosso, prima che la linea cominci. |

Una mappa ha al massimo **4 000 000 punti** (valori del gate per valori del drain). Se il modulo ne chiede di più, sotto **Passo del drain** compare
quanti sarebbero: «La mappa avrebbe 4040000 punti (2020 linee da 2000); il massimo è 4000000», e **Avvia**{.ui} resta spento. Altrimenti **Avvia**{.ui} apre
**Prima di questa misura**{.ui} ([Confermare prima della misura](#before-run)) con il numero di punti e di linee e il «Tempo stimato», calcolato dai tempi
di assestamento.

![La mappa che si riempie mentre la misura va](../assets/pictures/run-map.png)

Il grafico è fatto di due mappe, la corrente di drain e quella di gate, con una scala dei colori simmetrica (la corrente cambia segno attorno a
tensione di drain zero), e della corrente di drain in funzione della tensione di drain, con una curva per ogni valore del gate (si veda
[Una famiglia di curve](run.md#families)). La mappa si riempie punto per punto man mano che arrivano, anche a 2000 × 2000 celle, e la finestra resta
utilizzabile; le curve mostrano le ultime 20 linee mentre la misura va, e tutte quando finisce. Nella scheda della misura e nel confronto la
famiglia segue la regola solita.

**Ferma**{.ui} funziona a ogni punto, non solo tra una linea e l’altra: la misura termina entro un punto e ogni canale va dove dice la sua opzione
**Alla fine**, **Azzera**{.ui} o **Lascia acceso**{.ui} (si veda [Un canale lasciato acceso](instruments.md#kept)).

### Imposta la temperatura {#set-temperature}

**Imposta la temperatura** imposta un controllore di temperatura e aspetta che la temperatura si sia stabilizzata. Usa un solo ruolo,
`controller`, un canale del tipo **Controllore di temperatura**, e si comporta come ogni esperimento: si può mettere in coda e una
[serie](run.md#series) può farne variare i valori.

| Campo | Significato |
|---|---|
| **Temperatura da raggiungere** | La temperatura da raggiungere, in K (300 di base). |
| **Tolleranza** | Quanto ci si può allontanare dal valore da raggiungere e contare ancora come arrivati, in K (0,1). |
| **Tempo di permanenza** | Per quanto la temperatura deve restare entro la tolleranza, in s (60). Se ne esce, il conteggio ricomincia. |
| **Tempo massimo** | Quanto aspettare in tutto, in s (1800, cioè 30 minuti). |

Il grafico mostra la temperatura nel tempo, letta una volta al secondo. La misura finisce quando la temperatura è rimasta entro la tolleranza per tutto il
tempo di permanenza. Se al tempo massimo non è successo, la misura fallisce con una frase che dice a che punto era arrivata: «79,2 K, non entro 0,1 K da
80 K dopo 30 min». La coda si ferma su una misura fallita (si veda [quando la coda aspetta](run.md#hold)).

Alla fine il controllore resta acceso, sul valore da raggiungere, sia che la misura finisca bene sia che fallisca: la temperatura resta per le misure
successive. Lascia quel valore solo quando un’altra misura lo cambia o quando lo si porta a zero dagli strumenti (si veda [Un canale lasciato acceso](instruments.md#kept)).

### Il criostato simulato {#cryostat}

Come il source meter simulato, il **Criostato simulato** permette di provare **Imposta la temperatura** senza strumenti reali e compare con
**Strumenti simulati**{.ui} su **Attivo**{.ui} (si veda [Provare con strumenti simulati](instruments.md#simulated)). Il suo unico canale, `sample`, parte da 300 K e segue
il valore impostato con un ritardo e un po’ di rumore: `CRYO::5` ritarda di 5 s e `CRYO::1` di 1 s. I suoi limiti sono quelli di ogni controllore di temperatura:
**Max temperature**, in K, che nessun valore impostato può superare, e **Max rate**, in K/min, alla quale il valore impostato viene portato verso un
obiettivo lontano.

Prossima pagina: [eseguire una misura](run.md).
