# Esperimenti

Un esperimento è un tipo di misura, come la curva di trasferimento: arriva con un plugin e ha una pagina con dei collegamenti
da fare, un modulo da compilare e un grafico. Insieme a NanoApp arrivano la curva di trasferimento, la curva di uscita e un
source meter simulato; come si aggiungono, si aggiornano o si nascondono i plugin è spiegato in [I plugin nelle
Impostazioni](plugins.md).

!!! abstract "In breve"
    La schermata Esperimenti è il passo 2: una scheda per ogni esperimento, che indica anche se può partire. La pagina di un
    esperimento si legge dall’alto in basso, nell’ordine del lavoro: **1 Collegamenti** (quale canale svolge ogni parte, poi
    **Conferma i collegamenti**), **2 Imposta la misura** (i parametri e l’anteprima di ciò che farà la misura) e **3 In
    diretta**. **Avvia**{.ui} resta disattivato finché un campo è sbagliato o i collegamenti non sono confermati.

## Scegliere un esperimento {#choose}

Premere **Esperimenti**{.ui} nella barra laterale, oppure <kbd>2</kbd>. Il sottotitolo riporta quante schede ci sono ("1
esperimento trovato") e, se qualche plugin è danneggiato, quante non si riescono a leggere.

![L’elenco degli esperimenti](../assets/pictures/experiments.png)

Su ogni scheda compaiono:

- il nome dell’esperimento e il plugin da cui proviene, con la versione;
- **Serve**, cioè i collegamenti che l’esperimento usa, raggruppati per tipo ("Serve gate e drain (source meter)"): sono i
  canali che si scelgono nella pagina, [in Collegamenti](#connections);
- se l’esperimento può partire: **Pronto**{.ui} in verde, altrimenti il primo motivo che lo impedisce, in ambra (in rosso per
  **NON in sicurezza**{.ui} e per un plugin che non si riesce a leggere, **Non elencato come esperimento**{.ui}), con un
  pulsante per rimediare: **Vai agli strumenti**{.ui}, **Vai alla misura**{.ui} o **Prepara**{.ui}. Mentre il plugin si
  prepara la scheda mostra il tempo trascorso e **Annulla**{.ui};
- l’etichetta **Ultima misura**{.ui}, sull’esperimento usato per ultimo in questo progetto. L’elenco si apre con questa scheda
  già selezionata, oppure con la prima se nel progetto non c’è ancora nessuna misura.

Per aprire una scheda basta un clic, oppure ci si sposta con <kbd>↑</kbd> <kbd>↓</kbd> e si preme <kbd>↵</kbd>. Il pulsante
grande in alto indica che cosa farà <kbd>↵</kbd>: **Apri**{.ui} o **Prepara**{.ui}, seguito dal nome dell’esperimento. Anche una
scheda che non può partire si apre, e la sua pagina spiega il perché. Per tornare agli strumenti c’è il passo 1 nella barra
laterale (o <kbd>1</kbd>).

??? note "Dettagli: perché un esperimento non può partire"
    La scheda cita solo il primo motivo; la pagina dell’esperimento dice la stessa cosa in **Collegamenti**.

    | Messaggio | Che cosa è successo | Che cosa fare |
    |---|---|---|
    | **Per gate serve un canale** | Al collegamento non è stato assegnato nessun canale. | Aprire l’esperimento e sceglierne uno in **Collegamenti**. |
    | **gate richiede questo tipo di strumento: Source meter (non Lock-in)** | Il canale del collegamento appartiene a un tipo di strumento diverso da quello richiesto dall’esperimento. Se i due tipi coincidono, al driver dello strumento manca una funzione che l’esperimento usa. | Scegliere un canale del tipo giusto, oppure un altro strumento. |
    | **smu1 non è connesso** | Lo strumento del canale non è connesso. | Connetterlo dagli strumenti. |
    | **gate non ha limiti** oppure **gate ha limiti incompleti** | Il canale non ha limiti di sicurezza, o non li ha tutti. | Impostare i limiti sugli strumenti, oppure accettare di lavorare senza limiti ([più avanti](#connections)). |
    | **gate è a 2.000 V: portare prima le uscite a zero** | Il canale non è a zero e non è un canale lasciato acceso che la misura riprenderebbe. | Con **Vai agli strumenti**{.ui} portare il canale a zero; **Tutte le uscite a 0 V**{.ui} lo fa per tutti i canali. |
    | **Sources 1 lasciato acceso a 0.500 V: azzerarlo dagli strumenti** | Una misura precedente ha lasciato acceso il canale e questo esperimento non lo usa. Un canale che l’esperimento usa viene invece ripreso: la misura parte dal valore che ha. | Premere **Azzera**{.ui} sulla riga del canale, sugli strumenti (si veda [Un canale lasciato acceso](instruments.md#kept)), oppure usare quel canale nella misura. |
    | **Una misura è in corso: Curva di trasferimento** | Gli strumenti sono prestati a un’altra misura. | Aspettare, oppure premere **Vai alla misura**{.ui}. |
    | **NON in sicurezza: smu1 potrebbe essere ancora sotto tensione** | Non si è potuto confermare che un’uscita sia a zero. La scheda è rossa. | Controllare lo strumento e portarlo a zero dagli strumenti (si veda [Un’uscita non è a zero](problems.md#not-at-zero)). |
    | **Plugin non ancora preparato (solo la prima volta)** | L’ambiente del plugin non è ancora stato costruito. | Premere **Prepara**{.ui}, come spiegato [più avanti](#prepare). |
    | **Gli strumenti sono occupati** | Gli strumenti stanno muovendo delle uscite: è in corso **Tutte le uscite a 0 V**{.ui}, oppure un canale sta raggiungendo il suo valore un passo alla volta. | Attendere che finisca. |
    | **Non si può avviare** | I canali scelti non corrispondono a quanto l’esperimento richiede, ad esempio sono troppo pochi o troppi per un elenco. | Controllare i canali in **Collegamenti**. |

    Sotto **Avvia**{.ui} possono comparire altri tre motivi: **Questo esperimento non c’è più** (il suo plugin è stato spostato o
    rimosso dopo l’ultima lettura dell’elenco: rimetterlo a posto e riaprire l’elenco), **Il progetto si sta chiudendo** (non
    c’è nulla da fare: il progetto si sta lasciando) e **… è in modifica nelle Impostazioni; riprovare quando ha finito** (il
    plugin dell’esperimento è in modifica lì: attendere).

### Filtrare e ordinare l’elenco {#filter}

Quando gli esperimenti sono molti conviene scrivere in **Filtra gli esperimenti**{.ui}, cui si arriva anche con <kbd>F3</kbd>.
Ogni parola scritta deve essere l’inizio di una parola del nome dell’esperimento, del plugin o (se il plugin è danneggiato) del
nome del file: "trans", ad esempio, trova "Curva di trasferimento". Il sottotitolo diventa "1 su 2 esperimenti". Il primo
<kbd>Esc</kbd> cancella il filtro e porta la selezione sull’elenco; un altro <kbd>Esc</kbd> porta alla **Panoramica**{.ui}. Se
nessuna scheda corrisponde, **Svuota il filtro**{.ui} le fa ricomparire tutte.

**Ordina per**{.ui}, sulla stessa riga, stabilisce l’ordine delle schede. Con **Ultimo uso**{.ui}, l’ordine predefinito, vengono
prima gli esperimenti eseguiti più di recente nel progetto, poi gli altri per nome e infine quelli che non si possono aprire. Con
**Nome**{.ui} l’ordine è alfabetico per tutti. La scelta resta memorizzata per ciascun utente.

### Preparare un plugin la prima volta {#prepare}

Ogni plugin gira in un ambiente tutto suo, che viene costruito una volta sola. Finché non è pronto, la scheda dice
**Plugin non ancora preparato (solo la prima volta)**: basta premere **Prepara**{.ui}. Durante la costruzione la scheda mostra
**Preparazione del plugin (solo la prima volta)** con il tempo trascorso e un link **Annulla**{.ui}, e alla fine diventa
**Pronto**{.ui}. Per costruire l’ambiente serve il programma `uv`, da
[installare](https://docs.astral.sh/uv/getting-started/installation/) se sul computer non c’è.

Lo stesso punto mostra l’avanzamento in diretta, a parole: **Ricerca dei pacchetti…**{.ui}, **Recupero dei pacchetti…**{.ui},
«Download di numpy (12,3 MiB) · 3 di 7 fatti» per ogni pacchetto, **Download di Python…**{.ui} quando `uv` deve scaricare
Python stesso, **Installazione dei pacchetti…**{.ui} e **Completamento…**{.ui}. Le stesse parole compaiono nella pagina
dell’esperimento e in [Impostazioni › Plugin](plugins.md). Preparare non blocca mai la finestra: il resto dell’app resta
utilizzabile. Se qualcosa va storto, restano le ultime righe scritte da `uv` e un’indicazione a parole di se la causa è stata
la rete (nessuna connessione, tempo scaduto).

### Se non c’è nessun esperimento o un plugin è danneggiato {#empty}

- **Nessun esperimento installato**{.ui} vuol dire che NanoApp non ha trovato nessun plugin. La schermata indica la cartella in
  cui metterli: **Apri la cartella**{.ui} la mostra nel gestore dei file e **Aggiorna**{.ui} ripete la ricerca. **Nuovo plugin…**{.ui} ne crea
  uno proprio a partire da un esempio.
- **Non si può aprire**{.ui} su una scheda indica un plugin danneggiato (la scheda dice anche **Non elencato come esperimento**).
  **Dettagli**{.ui} (o <kbd>D</kbd>) mostra che cosa non va, così da poterlo riferire a chi ha scritto il plugin.
- **I plugin si cercano in**{.ui}, sotto le schede, elenca le cartelle in cui NanoApp cerca, purché esistano: per prima la
  cartella `plugins` di NanoApp stesso (in un’installazione, quella fornita con il programma), poi quella che si trova nella
  cartella delle impostazioni, infine ogni cartella aggiunta come sorgente di plugin (si veda
  [I plugin nelle Impostazioni](plugins.md)), comprese quelle dei plugin nascosti. Facendo clic su una cartella la si apre nel
  gestore dei file.

## La pagina dell’esperimento {#page}

La pagina si legge dall’alto in basso, nell’ordine del lavoro, e le sezioni ci sono già prima di avere un contenuto:

1. **Collegamenti**, in una scheda a sé;
2. **Imposta la misura**, in un’altra scheda;
3. **In diretta**, il grafico con le sue letture, vuoto finché la misura non parte; poi il **Registro**, che non ha numero e
   viene per ultimo.

La riga del titolo contiene il nome dell’esperimento e il suo stato. Prima di una misura il pulsante principale,
**Avvia**{.ui}, sta in fondo alla sezione 2. Durante una misura **Pausa**{.ui} e **Ferma**{.ui} sono nella riga del titolo.
Dopo una misura ci sono **Avvia di nuovo**{.ui} e **Apri in Misure**{.ui}. Mentre un altro esperimento è in corso, **Avvia**{.ui}
di questa pagina diventa **Aggiungi alla coda delle misure**{.ui}.

![La pagina di un esperimento, prima di una misura](../assets/pictures/run-form.png)

### 1 Collegamenti {#connections}

Un esperimento lavora con gli strumenti attraverso dei **collegamenti**: i nomi che dà ai canali di cui ha bisogno, come `gate` e
`drain`. Questa scheda ha **una riga per collegamento** e nient’altro. Si sceglie il canale che svolge ogni parte; non si salva nulla finché non si
conferma. Una riga si legge così:

> gate **[ smu1 · a — gate posteriore ]** 25 V · 1 µA · passi di 1 V ogni 0.3 s

La casella propone i canali del tipo giusto, ciascuno con la sua parola **Collegato a** degli [strumenti](instruments.md#wired-to)
(«gate posteriore»), e la riga finisce con i limiti di quel canale, scritti con i prefissi SI. Un canale serve un solo collegamento, quindi
uno già preso da un altro collegamento non viene proposto. Un canale è scelto da solo soltanto se il progetto lo ha salvato, se la sua
parola coincide con il nome del collegamento o se è l’ultimo usato per questo esperimento; altrimenti la casella resta vuota e si sceglie a
mano. Un canale libero non viene mai scelto da solo.

Una conferma vale per lo strumento su cui è stata data. Se lo strumento viene rimosso e se ne aggiunge un altro con lo stesso nome, o ne
cambiano indirizzo o driver, la scheda dice «… ora è un altro strumento: conferma di nuovo»: il canale di prima è ancora nella
casella: basta premere una volta il pulsante per confermarlo. Rinominare lo strumento conserva la conferma. Una misura già in coda sul vecchio strumento viene
trattenuta al suo turno.

Quando ogni collegamento ha un canale si preme **Conferma i collegamenti**{.ui}. La scheda si ripiega allora in un
**riepilogo** («gate → smu1 · a (gate posteriore) · drain → smu1 · b») con un pulsante **Modifica**{.ui}. Finché una connessione non ha limiti e non si è accettato di lavorare senza, la scheda resta aperta (**Nascondi**{.ui} la richiude). Finché non si conferma,
**Avvia**{.ui}, **Aggiungi alla coda delle misure**{.ui} e **Ripeti come serie…**{.ui} restano disattivati e dicono **Conferma prima i collegamenti**{.ui}.
I canali si salvano solo con **Conferma i collegamenti**{.ui}: una modifica non confermata si perde quando si lascia il progetto.
Un collegamento confermato vuoto resta vuoto. Una pagina i cui collegamenti sono tutti come salvati si apre già confermata.
Nel terminale, `nanoapp run --data …` usa i canali confermati qui e non ne sceglie mai uno da solo: se mancano rifiuta
la misura, a meno che non si indichi ogni canale, per esempio con `--pick gate=smu1:a`.

??? note "Dettagli: i tipi di collegamento"
    Un collegamento può presentarsi in tre modi:

    - **Un canale**: una casella con il canale scelto, ad esempio `lockin1 · ref`.
    - **Un canale, oppure nessuno**: la stessa casella, ma con **Nessuno**{.ui} come prima voce. Scegliendolo la misura parte
      senza quello strumento e l’esperimento non scrive le colonne che lo riguardano.
    - **Un elenco**: un titolo con il numero di canali ammessi, ad esempio **Sorgenti (da 0 a 6)**, e una riga per ogni canale.
      «Aggiungi: Sorgente DC» aggiunge una riga con la casella vuota, in cui scegliere il canale, **Togli**{.ui} ne toglie uno, <kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd> lo
      spostano e <kbd>Canc</kbd> lo elimina. Quando tutti i canali di quel tipo sono occupati compare **Nessun canale libero.**{.ui}.

    ![I collegamenti della misura lock-in: un canale scelto per ogni voce, con i suoi campi](../assets/pictures/run-lockin-wires.png)

    Sotto il canale, una voce può avere anche dei **campi propri**. Nell’immagine ogni AUX OUT ha un campo **Usa come**
    (**Fisso**, **Asse interno** o **Asse esterno**) e i campi che ne dipendono: un **Valore** se la sorgente è fissa, **Inizio**,
    **Fine** e **Punti** se fa da asse (si veda [Campi che compaiono quando servono](#when)). La coda e la registrazione della misura
    li conservano come i parametri, mentre una serie può variare solo un parametro. La [misura lock-in](lockin.md#wires) li passa
    in rassegna.

    Un canale che può finire in due modi ha **Alla fine**{.ui}: **Azzera**{.ui} lo riporta a 0 V a fine misura, **Lascia acceso**{.ui} lo
    lascia dov’è. Un canale che può solo restare acceso, come il riferimento di un lock-in, non lo chiede. Un canale lasciato acceso
    riporta sulla sua riga «lasciato acceso a 0.500 V», e sugli strumenti risulta [lasciato acceso](instruments.md#kept).

??? note "Dettagli: un canale senza limiti"
    Un canale senza limiti dice, sotto la sua riga, «Questo canale non ha limiti, quindi la misura viene rifiutata.» e offre
    **Lavora senza limiti…**{.ui}; si veda [Lavorare senza limiti](instruments.md#no-limits).

### 2 Imposta la misura {#setup}

I parametri sono le impostazioni dell’esperimento per una misura (intervallo dello sweep, passo, attesa…). Ogni campo ha accanto
l’unità di misura e, spesso, una riga di spiegazione sotto. Quasi tutti sono numeri; alcuni sono una scelta, un insieme di caselle, un interruttore o un testo. L’autore del plugin li ordina
sotto dei **titoli** (si veda [Mettere i campi sotto un titolo](../write/form.md#headings)): la curva di trasferimento ha **Drain**,
**Direzione**, **Tempi** e **Sweep del gate**. I campi senza titolo vengono per primi, senza intestazione.

Ogni campo occupa una larghezza fissa, in celle, quindi scegliere un valore non sposta nulla accanto:

- **Un numero**: il campo con l’unità dentro. Dove l’autore ha dato un intervallo c’è accanto un **cursore** (sotto, in un modulo
  stretto); i due mostrano sempre lo stesso valore, e un valore scritto non viene arrotondato alle posizioni del cursore. Dove
  l’autore ha dato un passo, in fondo al campo compaiono due piccole **frecce**; fanno lo stesso <kbd>↑</kbd> <kbd>↓</kbd> nel campo e la
  rotellina del mouse. Ogni pressione somma o toglie un passo e si ferma al minimo e al massimo; quello che si scrive resta libero.
- **Una scelta**: pulsanti affiancati fino a quattro opzioni, un elenco a discesa da cinque.
- **Più scelte**: una casella per ciascuna, spuntata o no, nell’ordine dell’autore (**Leggi** del lock-in: X, Y, R, θ). Un campo
  può chiedere almeno o al massimo un certo numero di spunte («Spuntare almeno 1») e resta rosso finché non è a posto.
- **Acceso o spento**: un interruttore con la sua etichetta (**Ritorno**).
- **Un testo**: ad esempio il **Nome della colonna**.

I campi che dipendono da una scelta, come **Inizio**, **Fine** e **Punti**{.ui} sotto **Asse interno**, restano nel suo blocco:
stanno accanto quando ci stanno, altrimenti sulla riga sotto, e cresce o si riduce solo quel titolo. Un interruttore e il campo che
accende condividono una riga; se è spento, il posto del campo resta vuoto. I titoli di mezza larghezza stanno affiancati, due per
riga; uno che richiede di più, e ogni titolo quando la finestra è stretta, ha una riga tutta per sé. Le righe dentro un titolo vanno
a capo per celle.

All’apertura i campi riportano i parametri dell’ultima misura fatta con questo esperimento nel progetto (il campione, invece,
viene dalla misura più recente del progetto); se non ce ne sono, si parte dai valori predefiniti dell’esperimento.
**↺ Ripristina i valori predefiniti**{.ui}, in alto a destra nella scheda, riporta ogni parametro al suo valore predefinito e
dimentica i file scelti (un parametro file non ha un valore predefinito: va scelto di nuovo con **Scegli…**{.ui}); i
collegamenti, **Nome**, **Campione** e **Note** restano come sono.

Uno sweep ha due campi suoi. **Ritorno** è un interruttore: quando è acceso la sorgente che varia arriva in fondo e
torna al punto di partenza, e compare **Cicli**: quante volte va e torna. Un piccolo disegno del percorso mostra che cosa si è
scelto.

Sotto i parametri, prima di **Su questa misura**{.ui}, la scheda mostra **Cosa farà**{.ui} a tutta larghezza: ogni livello che la misura imposta, in ordine, con il numero di
punti e il tempo («861 punti · circa 1 min»). Segue ciò che si scrive. Un esperimento il cui autore non ha scritto un `plan` non mostra questo riquadro.

![Un’impostazione pronta a partire: titoli, anteprima sotto e pulsanti in fondo](../assets/pictures/run-confirm-form.png)

Se un valore è sbagliato, il motivo compare sotto il campo, in rosso; **Avvia**{.ui} resta disattivato e una riga indica quale
campo correggere. Quando tutto è a posto la sezione riceve una spunta, **✓ Pronto**{.ui}.

??? note "Dettagli: che cosa dice la pagina di un campo"
    | Messaggio | Che cosa è successo | Che cosa fare |
    |---|---|---|
    | **inserire un valore** | Il campo è vuoto. | Scrivere un valore. |
    | **non è un numero** | Il testo non è un numero. | Scrivere un numero; l’unità non fa parte del testo. |
    | **un numero intero** | Il parametro vuole un intero, come 21. | Scrivere un numero intero. |
    | **almeno 0.001 V** oppure **al massimo 100 V** | Il valore è sotto il minimo o sopra il massimo accettato dall’esperimento; il messaggio riporta il limite con la sua unità. | Scrivere un valore entro il limite. |
    | **scegliere uno della lista** | In un parametro scelta non c’è un’opzione valida. | Sceglierne una dalla lista. |
    | **non è un parametro di questo esperimento** | Il modulo contiene un parametro che questo esperimento non ha. | Premere **↺ Ripristina i valori predefiniti**{.ui}, oppure riaprire l’esperimento. |
    | **non è un valore valido** | Il controllo proprio dell’esperimento rifiuta questo campo; sotto un parametro il motivo scritto dall’autore non compare. | Correggere il valore e i campi da cui dipende (si veda [I controlli propri dell’esperimento](#own-problems)). |
    | **Scegliere un file per “File degli impulsi”** | Un parametro file non ha ancora un file. | Premere **Scegli…**{.ui}. |
    | **deve essere un file .csv**, **pulses.csv pesa 14 MB, oltre il limite di 10 MB**, **non si può leggere: …**, **non è un file su questo PC**, **il nome del file non può essere usato** | Il file ha l’estensione sbagliata, è troppo grande, non si è potuto aprire (segue il motivo del sistema), non è un file locale, oppure il suo nome è riservato o contiene caratteri vietati. | Scegliere un altro file, oppure correggere quello indicato. |
    | **cambiato sul disco: rileggerlo** | Il file è cambiato dopo essere stato letto. | Premere **Rileggi**{.ui}. |
    | **scegliere un canale**, **questo canale è già usato** | Un collegamento non ha nessun canale, oppure lo stesso canale è scelto due volte. | Scegliere un altro canale. |
    | **sceglierne almeno 2** oppure **sceglierne al massimo 4** | In un elenco ci sono meno o più canali di quanti l’esperimento ne accetti. | Aggiungere o togliere righe. |
    | **smu1 · ch1 non è tra gli strumenti** | Il canale scelto in precedenza non è più sugli strumenti. | Scegliere di nuovo il canale. |

    L’etichetta **Imposta la misura**{.ui} diventa rossa e dice il motivo ("2 valori da correggere" se sono più d’uno); il motivo è anche sotto il campo.

#### Su questa misura {#details}

**Su questa misura**{.ui}, seguito da **· facoltativo**{.ui}, contiene **Nome**{.ui}, **Campione**{.ui} e **Note**{.ui}; si veda [Una
misura](run.md#details). Vengono salvati con la misura e si possono modificare poi in Misure.

#### Avviare, mettere in coda, ripetere {#foot}

In fondo alla scheda:

- **Avvia**{.ui} (<kbd>Ctrl ↵</kbd>) fa partire subito una misura;
- **Aggiungi alla coda delle misure**{.ui} (<kbd>Ctrl Maiusc ↵</kbd>) tiene una copia di questa impostazione da eseguire dopo le altre: si veda [la coda](run.md#queue);
- **Ripeti come serie…**{.ui} aggiunge una voce per ogni valore di un parametro: si veda [una serie](run.md#series).

Finché i collegamenti non sono confermati sono disattivati tutti e tre e la riga **Conferma prima i collegamenti**{.ui} ne dice il motivo.

#### Campi che compaiono quando servono {#when}

Alcuni campi hanno senso solo per certi valori di un altro campo: un **Valore** per una sorgente fissa, **Inizio**, **Fine** e
**Punti** per una sorgente che fa uno sweep. Quando si cambia **Uso**, quindi, cambiano anche i campi. Un campo nascosto non viene
controllato, non viene salvato con la misura e non si può usare in una [serie](run.md#series).

#### Usare un file come parametro {#file}

Un parametro può anche essere un file, ad esempio un elenco di valori di gate. **Scegli…**{.ui} legge il file subito, in modo
che l’esperimento ne possa controllare il contenuto, e il campo mostra poi nome e dimensione del file. Se il file non si può
leggere, è troppo grande o non è del tipo giusto, la pagina lo segnala.

Quando il file viene modificato sul disco dopo essere stato letto, il campo lo segnala con "cambiato sul disco" e propone
**Rileggi**{.ui}. Finché non lo si preme non cambia nulla, perché la misura usa esattamente il contenuto che il modulo ha
controllato. Quando la misura parte, NanoApp copia il file nella sua cartella.

#### I controlli propri dell’esperimento {#own-problems}

Oltre ai limiti dei singoli campi, un esperimento può controllare il modulo nel suo complesso, per esempio verificare che
l’armonica moltiplicata per la frequenza resti entro quello che il lock-in è in grado di fare. Un problema tiene spento
**Avvia**{.ui}: sotto un collegamento compare in rosso, con il motivo scritto dall’esperimento; sotto un parametro il campo dice
soltanto "non è un valore valido", senza il motivo dell’autore. Poiché il controllo viene eseguito dal programma
dell’esperimento mentre si scrive, il messaggio può arrivare con un attimo di ritardo.

#### Confermare prima della misura {#before-run}

Alcuni esperimenti, prima di partire, mostrano un riepilogo. In questo caso **Avvia**{.ui} (o <kbd>Ctrl ↵</kbd>) apre la finestra
**Prima di questa misura**{.ui}, che elenca che cosa sta per succedere: il campione, il numero di punti, la durata, il fatto che
le uscite verranno accese. Il riepilogo lo prepara l’esperimento sul momento, mentre si aspetta.

- <kbd>Ctrl ↵</kbd> o **Avvia**{.ui} fanno partire la misura. <kbd>↵</kbd> da solo no, perché all’apertura il pulsante
  selezionato è **Annulla**{.ui}.
- **Annulla**{.ui} o <kbd>Esc</kbd> chiudono la finestra senza avviare niente.

Un esperimento senza riepilogo parte subito. Nella coda, ogni voce conserva il proprio riepilogo e lo ripropone prima di
partire, come spiegato in [quando la coda aspetta](run.md#hold).

### Durante una misura {#during}

Quando la misura parte, **Collegamenti** e **Imposta la misura** si ripiegano in righe sottili, ciascuna con il suo numero e un
riepilogo in grigio di ciò che contiene (il riepilogo compare solo su una riga ripiegata; sì e no si leggono a parole). Un clic
apre una riga dov’è, in sola lettura. Gli strumenti sono prestati alla misura e la scheda dice **Bloccato durante la misura**{.ui}.

**＋ Accoda un'altra misura**{.ui} sulla riga ripiegata dell’impostazione apre, subito sotto, una **copia modificabile** della
misura successiva. È ambra, mostra il vecchio valore accanto a ogni valore che si cambia e ha il suo
**＋ Aggiungi alla coda delle misure**{.ui}; non viene accodato nulla finché non lo si preme, e **Annulla**{.ui} la chiude. Si veda [Accodare
un’altra misura](run.md#queue-during).

**In diretta** occupa il resto della finestra. Sotto il grafico una riga mostra le letture dal vivo dei canali in uso. Si veda [Leggere
il grafico](run.md#plot).

![Una misura in corso: le righe ripiegate sotto il titolo, il grafico e le sue letture](../assets/pictures/run-running.png)

## Gli esperimenti che arrivano con NanoApp {#shipped}

NanoApp porta con sé la curva di trasferimento e la curva di uscita, le analisi FET ([Analizzare una misura](analyse.md)) e
altre due cose, descritte qui: una mappa della corrente di drain e un criostato simulato.

### Mappa gate–drain {#map}

**Mappa gate–drain** misura la corrente di drain su una griglia: il gate assume ogni valore da **Gate da** a **Gate a** e, per
ogni valore del gate, il drain viene fatto variare da **Drain da** a **Drain a**. Usa i collegamenti `gate` e `drain`, entrambi
source meter. I suoi campi stanno sotto i titoli **Gate**, **Drain**, **Linee** e **Tempi**.

| Campo | Significato |
|---|---|
| **Gate da**, **Gate a**, **Passo del gate** | I valori del gate, uno per ogni linea della mappa. |
| **Drain da**, **Drain a**, **Passo del drain** | I valori del drain su ogni linea. |
| **Linee** | **Raster**: il drain viene percorso nello stesso verso su ogni linea e riportato all’inizio tra una linea e l’altra, alla velocità dei suoi limiti (mai con un salto solo). **Serpentina**: il drain viene percorso avanti e poi indietro, linea dopo linea, e non viene mai riportato all’inizio. **Andata e ritorno**: a ogni valore del gate il drain viene percorso dall’inizio alla fine e di nuovo all’inizio, con il gate fermo; ogni punto è segnato come andata o ritorno, e la misura dà due mappe, una per l’andata e una per il ritorno, così si confrontano. Un piccolo disegno accanto a **Linee** mostra il percorso del drain nelle prime linee. |
| **Tempo di assestamento** | L’attesa dopo aver impostato ogni punto, prima di leggerlo. |
| **Tempo di assestamento per linea** | L’attesa dopo che il gate si è mosso, prima che la linea cominci. |

Una mappa ha al massimo **4 000 000 punti** (valori del gate per valori del drain). Se il modulo ne chiede di più, sotto **Passo del drain** compare
quanti sarebbero: «La mappa avrebbe 4040000 punti (2020 linee da 2000); il massimo è 4000000», e **Avvia**{.ui} resta spento. Sotto **Cosa farà** si vedono
il numero di punti e di linee e il tempo stimato; **Avvia**{.ui} apre poi **Prima di questa misura**{.ui} ([Confermare prima della misura](#before-run)) con gli stessi
numeri e i tempi di assestamento.

![La mappa che si riempie mentre la misura va](../assets/pictures/run-map.png)

Il grafico è fatto di due mappe, i<sub>ds</sub> e i<sub>g</sub>, con una scala dei colori simmetrica (la corrente cambia segno attorno
alla tensione di drain zero), poi di i<sub>ds</sub> in funzione di V<sub>ds</sub>, con una curva per ogni valore del gate, e di i<sub>ds</sub> in funzione di V<sub>g</sub>, con una curva per ogni valore del drain (si veda
[Una famiglia di curve](run.md#families)). Una misura **Andata e ritorno** ha un secondo selettore accanto ai grafici, **Andata**{.ui} e **Ritorno**{.ui}: ogni grafico mostra
allora solo i punti di quel verso, mentre la misura va e nella pagina Misure. Il file ha una colonna `leg` che dice `up` o `back` per ogni punto; un'immagine
esportata viene scritta una volta per verso. La mappa si riempie punto per punto man mano che arrivano, anche a 2000 × 2000 celle, e la finestra resta
utilizzabile; le curve tengono ogni linea,
mentre la misura va e dopo.

**Ferma**{.ui} funziona a ogni punto, non solo tra una linea e l’altra: la misura termina entro un punto e ogni canale torna poi a zero (si veda [Un canale lasciato acceso](instruments.md#kept)).

### Il criostato simulato {#cryostat}

Come il source meter simulato, **Criostato simulato** permette di provare una [serie sulla temperatura](run.md#series-temperature) senza hardware, e compare quando **Strumenti simulati**{.ui}
è **Attivo**{.ui} (si veda [Provare con gli strumenti simulati](instruments.md#simulated)). Il suo unico canale, `sample`, parte a 300 K e segue il setpoint con un ritardo
e un po’ di rumore: `CRYO::5` ritarda di 5 s e `CRYO::1` di 1 s. I limiti sono quelli di ogni controllore di temperatura: **Temperatura massima**, in K, che
nessun setpoint può superare, e **Velocità massima**, in K/min, con cui il setpoint viene portato verso un obiettivo lontano.

Prossimo passo: [fare una misura](run.md).
