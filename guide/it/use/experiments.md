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
  ruoli a cui si assegnano i canali sul [banco di misura](bench.md#roles);
- se l’esperimento può partire: **Pronto**{.ui} in verde, altrimenti il primo motivo che lo impedisce, in ambra (in rosso per
  **NON in sicurezza**{.ui} e per un plugin che non si riesce a leggere, **Non elencato come esperimento**{.ui}), con un
  pulsante per rimediare: **Vai al banco di misura**{.ui}, **Vai alla misura**{.ui} o **Prepara**{.ui}. Mentre il plugin si
  prepara la scheda mostra il tempo trascorso e **Annulla**{.ui};
- l’etichetta **Ultima misura**{.ui}, sull’esperimento usato per ultimo in questo progetto. L’elenco si apre con questa scheda
  già selezionata, oppure con la prima se nel progetto non c’è ancora nessuna misura.

Per aprire una scheda basta un clic, oppure ci si sposta con <kbd>↑</kbd> <kbd>↓</kbd> e si preme <kbd>↵</kbd>. Il pulsante
grande in alto indica che cosa farà <kbd>↵</kbd>: **Apri**{.ui} o **Prepara**{.ui}, seguito dal nome dell’esperimento. Anche una
scheda che non può partire si apre, e la sua pagina spiega il perché. Per tornare al banco c’è **Vai al banco di misura**{.ui}
(o <kbd>1</kbd>).

??? note "Dettagli: perché un esperimento non può partire"
    La scheda cita solo il primo motivo; la pagina dell’esperimento dice la stessa cosa sotto **Avvia**{.ui}.

    | Messaggio | Che cosa è successo | Che cosa fare |
    |---|---|---|
    | **Per gate serve un canale** | Al ruolo non è stato assegnato nessun canale. | Con **Vai al banco di misura**{.ui} scegliere un canale per il ruolo. |
    | **gate richiede questo tipo di strumento: Source meter (non Lock-in)** | Il canale del ruolo appartiene a un tipo di strumento diverso da quello richiesto dall’esperimento. Se i due tipi coincidono, al driver dello strumento manca una funzione che l’esperimento usa. | Scegliere sul banco un canale del tipo giusto, oppure un altro strumento. |
    | **smu1 non è connesso** | Lo strumento del ruolo non è connesso. | Connetterlo dal banco. |
    | **gate non ha limiti** oppure **gate ha limiti incompleti** | Il canale del ruolo non ha limiti di sicurezza, o non li ha tutti e tre. | Impostare i tre limiti sul banco, oppure accettare di lavorare senza limiti. |
    | **gate è a 2.000 V: portare prima le uscite a zero** | Il canale non è a zero e non è un canale lasciato acceso che la misura riprenderebbe. | Con **Vai al banco di misura**{.ui} portare il canale a zero. Nella pagina dell’esperimento, sotto **Avvia**{.ui}, **Tutte le uscite a 0 V**{.ui} lo fa per tutti i canali. |
    | **Sources 1 lasciato acceso a 0.500 V: azzerarlo dal banco** | Una misura precedente ha lasciato acceso il canale e questo esperimento non lo usa. Un canale che l’esperimento usa viene invece ripreso: la misura parte dal valore che ha. | Premere **Azzera**{.ui} sulla riga del canale, sul banco (si veda [Un canale lasciato acceso](bench.md#kept)), oppure usare quel canale nella misura. |
    | **Una misura è in corso: Curva di trasferimento** | Il banco è prestato a un’altra misura. | Aspettare, oppure premere **Vai alla misura**{.ui}. |
    | **NON in sicurezza: smu1 potrebbe essere ancora sotto tensione** | Non si è potuto confermare che un’uscita sia a zero. La scheda è rossa. | Controllare lo strumento e portarlo a zero dal banco (si veda [Un’uscita non è a zero](problems.md#not-at-zero)). |
    | **Plugin non ancora preparato (solo la prima volta)** | L’ambiente del plugin non è ancora stato costruito. | Premere **Prepara**{.ui}, come spiegato [più avanti](#prepare). |
    | **Il banco di misura è occupato** | Il banco sta muovendo delle uscite: è in corso **Tutte le uscite a 0 V**{.ui}, un canale sta raggiungendo il suo valore un passo alla volta, oppure una rampa è in pausa. | Attendere che finisca, oppure far riprendere sul banco la rampa in pausa; **Vai al banco di misura**{.ui} porta lì. |
    | **Non si può avviare** | I canali assegnati ai ruoli non corrispondono a quanto l’esperimento richiede, ad esempio sono troppo pochi o troppi per un ruolo a elenco. | Controllare sul banco i canali dei suoi ruoli. |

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
    | **smu1 · ch1 non è sul banco**, **questo canale non può finire così** | Un canale scelto in precedenza non è più sul banco, oppure l’esperimento non ammette la fine scelta. | Scegliere di nuovo il canale, o un’altra fine. |

    La riga sotto **Avvia**{.ui} nomina il primo campo sbagliato ("Vds non è valido"); il motivo è sotto il campo.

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

Sotto il canale, un blocco può avere anche dei **campi propri**. Nell’immagine ogni sorgente ha un campo **Uso**
(**Fisso**, **Interno** o **Esterno**) e i campi che ne dipendono: un **Valore** se la sorgente è fissa, **Inizio**, **Fine** e
**Punti** se fa da asse (si veda [Campi che compaiono quando servono](#when)). Ogni blocco ha i propri; la coda e la
registrazione della misura li conservano come i parametri, mentre una serie può variare solo un parametro.

Se l’esperimento lascia decidere che cosa fare di un canale alla fine della misura, il blocco ha anche **Alla fine**{.ui}:

- con **Azzera**{.ui} il canale torna a 0 V quando la misura termina;
- con **Lascia acceso**{.ui} resta alla tensione cui si trova, con l’uscita accesa, dopo una misura **Completata**{.ui} o **Fermata**{.ui}.
  Dopo una misura **Fallita**{.ui} NanoApp prova a portarlo a zero come tutti gli altri canali. La riga con l’esito lo segnala ("gate lasciato acceso a 1.200 V"), e sul
  banco il canale risulta [lasciato acceso](bench.md#kept).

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

Prossima pagina: [eseguire una misura](run.md).
