# Esperimenti

Un esperimento è un tipo di misura, come la curva di trasferimento: arriva con un plugin e mette a disposizione un modulo da
compilare e un grafico. Insieme a NanoApp arrivano la curva di trasferimento, la curva IV e un source meter simulato; come si
aggiungono, si aggiornano o si nascondono i plugin è spiegato in [I plugin nelle Impostazioni](plugins.md).

!!! abstract "In breve"
    Nella schermata Esperimenti ogni esperimento ha una scheda, che indica anche se può partire. Aprendo la scheda si arriva al
    modulo, già compilato con i valori dell’ultima misura fatta con quell’esperimento. Finché un campo contiene un valore
    sbagliato, **Avvia**{.ui} resta disattivato.

## Scegliere un esperimento {#choose}

Premere **Esperimenti**{.ui} nella barra laterale, oppure <kbd>2</kbd>. Il sottotitolo riporta quante schede ci sono ("1
esperimento trovato") e, se qualche plugin è danneggiato, quante non si riescono a leggere.

![L’elenco degli esperimenti](../assets/pictures/experiments.png)

Su ogni scheda compaiono:

- il nome dell’esperimento e il plugin da cui proviene, con la versione;
- **Serve**, cioè i ruoli che l’esperimento usa, raggruppati per tipo ("Serve gate e drain (source meter)"): sono gli stessi
  ruoli a cui si assegnano i canali sul [banco di misura](bench.md#roles);
- se l’esperimento può partire: **Pronto**{.ui} in verde, altrimenti il motivo in ambra con un link per risolvere il problema;
- l’etichetta **Ultimo aperto**{.ui}, sull’esperimento usato per ultimo in questo progetto. L’elenco si apre con questa scheda
  già selezionata, oppure con la prima se nel progetto non c’è ancora nessuna misura.

Per aprire una scheda basta un clic, oppure ci si sposta con <kbd>↑</kbd> <kbd>↓</kbd> e si preme <kbd>↵</kbd>. Il pulsante
grande in alto indica che cosa farà <kbd>↵</kbd>: **Apri**{.ui} o **Prepara**{.ui}, seguito dal nome dell’esperimento. Anche una
scheda che non può partire si apre, e la sua pagina spiega il perché. Per tornare al banco c’è **Vai al banco di misura**{.ui}
(o <kbd>1</kbd>).

??? note "Dettagli: perché un esperimento non può partire"
    | La scheda dice | Che cosa fare |
    |---|---|
    | **Serve gate: nessun canale scelto** | Scegliere sul banco un canale per il ruolo. |
    | **smu1 non è connesso** | Connettere lo strumento dal banco. |
    | **gate non ha limiti** oppure **ha limiti incompleti** | Impostare i tre limiti di sicurezza, oppure accettare di lavorare senza limiti. |
    | **gate è a 2.000 V: portare prima le uscite a zero** | Premere **Tutte le uscite a 0 V**{.ui}. |
    | **Sources 1 lasciato acceso a 0.500 V: azzerarlo dal banco** | Una misura precedente ha lasciato acceso quel canale: premere **Azzera**{.ui} sul banco (si veda [Un canale lasciato acceso](bench.md#kept)). |
    | **Una misura è in corso: Curva di trasferimento** | Aspettare che finisca, oppure premere **Vai alla misura**{.ui}. |
    | **NON in sicurezza: smu1 potrebbe essere ancora sotto tensione** | Controllare lo strumento e portarlo a zero dal banco. |
    | **Plugin non ancora preparato (solo la prima volta)** | Premere **Prepara**{.ui}, come spiegato [più avanti](#prepare). |
    | **Il banco di misura è occupato** | Riprovare tra un momento. |

### Filtrare l’elenco {#filter}

Quando gli esperimenti sono molti conviene scrivere in **Filtra gli esperimenti**{.ui}, a cui si arriva anche con <kbd>F3</kbd>.
Il filtro confronta le parole con il nome dell’esperimento e con quello del plugin (o con il nome del file, se il plugin è
danneggiato), e il sottotitolo diventa "1 su 2 esperimenti". Il primo <kbd>Esc</kbd> cancella il filtro, il secondo riporta
all’elenco. Se nessuna scheda corrisponde, **Svuota il filtro**{.ui} le fa ricomparire tutte.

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
  cartella `plugins` di NanoApp stesso, poi quella che si trova nella cartella delle impostazioni. Facendo clic su una cartella
  la si apre nel gestore dei file.

## Compilare il modulo {#form}

La pagina di un esperimento contiene un modulo. Nella scheda **Parametri**{.ui} c’è un campo per ogni parametro, con l’unità di
misura accanto al valore e, a volte, una riga di spiegazione. Quasi tutti i parametri sono numeri; alcuni si scelgono da un
elenco, altri sono interruttori.

All’apertura i campi riportano i valori dell’ultima misura fatta con questo esperimento nel progetto (il campione, invece, viene
dalla misura più recente del progetto); se non ce ne sono, si parte dai valori predefiniti dell’esperimento, che si possono
comunque ripristinare in qualsiasi momento con **Predefiniti**{.ui}.

![Il modulo di un esperimento prima di avviare la misura](../assets/pictures/run-form.png)

Se un valore è sbagliato, il motivo compare sotto il campo; **Avvia**{.ui} resta disattivato e una riga indica quale campo
correggere.

??? note "Dettagli: i messaggi sotto i campi"
    | Il campo dice | Significato |
    |---|---|
    | **inserire un valore** | Il campo è vuoto. |
    | **non è un numero** | Il testo scritto non è un numero. |
    | **un numero intero** | Il parametro vuole un intero, come 21. |
    | **almeno 0.001 V** | Il valore è sotto il minimo accettato dall’esperimento. |
    | **al massimo 100 V** | Il valore è sopra il massimo accettato. |
    | **scegliere uno della lista** | In un parametro a scelta non è selezionata un’opzione valida. |

Sotto **Parametri**{.ui}, nel riquadro **Più di una misura?**{.ui}, ci sono **Aggiungi alla coda**{.ui} e
**Aggiungi una serie…**{.ui}, descritti in [la coda](run.md#queue).

### Scegliere i canali {#roles-card}

Gli esperimenti che usano strumenti di tipi diversi, come lo sweep lock-in, hanno sopra **Parametri**{.ui} una scheda
**Canali**{.ui}, con un blocco per ogni ruolo. Ogni ruolo propone, con i rispettivi limiti, i canali che gli sono stati
assegnati sul [banco](bench.md#roles), e qui si sceglie quali usare in questa misura. Siccome un canale non può mai servire due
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

Sotto il canale, un blocco può avere anche delle **impostazioni proprie**. Nell’immagine ogni sorgente ha un campo **Uso**
(**Fisso**, **Interno** o **Esterno**) e i campi che ne dipendono: un **Valore** se la sorgente è fissa, **Inizio**, **Fine** e
**Punti** se fa da asse (si veda [Campi che compaiono quando servono](#when)). I valori sono distinti per ogni blocco, e la coda,
le serie e la registrazione della misura li conservano come tutti gli altri.

Se l’esperimento lascia decidere che cosa fare di un canale alla fine della misura, il blocco ha anche **Alla fine**{.ui}:

- con **Azzera**{.ui} il canale torna a 0 V quando la misura termina;
- con **Lascia acceso**{.ui} resta alla tensione a cui si trova, con l’uscita accesa. La riga con l’esito lo segnala ("gate
  lasciato acceso a 1.200 V"), e sul banco il canale risulta [lasciato acceso](bench.md#kept).

Per i canali che possono soltanto restare accesi, come il riferimento di un lock-in, non c’è niente da scegliere. Se un canale è
già stato lasciato acceso, il suo blocco lo indica con "lasciato acceso a 0.500 V".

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
l’armonica moltiplicata per la frequenza resti entro quello che il lock-in è in grado di fare. Se qualcosa non va, il problema
compare in rosso sotto il campo interessato e **Avvia**{.ui} resta disattivato. Poiché il controllo viene eseguito dal programma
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

Prossima pagina: [eseguire una misura](run.md).
