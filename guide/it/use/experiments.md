# Esperimenti

Un esperimento è un tipo di misura, per esempio una curva di trasferimento. Arriva in un plugin e ha un modulo di valori e un
grafico. NanoApp include la curva di trasferimento, la curva IV e un source meter simulato; per aggiungere, aggiornare o nascondere
plugin vedi [I plugin nelle Impostazioni](plugins.md).

!!! abstract "In breve"
    La schermata Esperimenti ha una scheda per esperimento, e ogni scheda dice se l’esperimento può partire. Si apre una scheda per
    compilarne il modulo, che parte dai valori dell’ultima misura di quell’esperimento. **Avvia**{.ui} resta spento finché un campo è
    sbagliato.

## Scegliere un esperimento {#choose}

Premere **Esperimenti**{.ui} nella barra laterale, oppure <kbd>2</kbd>. Il sottotitolo conta le schede ("1 esperimento trovato") e,
se un plugin è danneggiato, dice quanti non si possono leggere.

![La lista degli esperimenti](../assets/pictures/experiments.png)

Una scheda mostra:

- il nome dell’esperimento e il suo plugin, con la versione;
- **Serve**: i ruoli che usa, raggruppati per tipo, per esempio "Serve gate e drain (source meter)". Sono i ruoli a cui sono stati
  dati dei canali sul [banco di misura](bench.md#roles);
- se può partire: **Pronto**{.ui} in verde, oppure in ambra con il motivo e un link per sistemarlo;
- l’etichetta **Ultimo aperto**{.ui} sull’esperimento eseguito per ultimo in questo progetto. La lista si apre con quella scheda
  selezionata, o con la prima se il progetto non ha ancora misure.

Si apre una scheda con un clic, oppure con <kbd>↑</kbd> <kbd>↓</kbd> e <kbd>↵</kbd>. Il grande pulsante in alto dice che cosa fa
<kbd>↵</kbd>: **Apri**{.ui} o **Prepara**{.ui}, con il nome dell’esperimento. Anche una scheda che non può partire si apre; la sua
pagina dice perché. **Vai al banco di misura**{.ui} (o <kbd>1</kbd>) porta al banco.

??? note "Dettagli: perché una scheda non può partire"
    | La scheda dice | Che cosa fare |
    |---|---|
    | **Serve gate: nessun canale scelto** | Scegliere sul banco un canale per il ruolo. |
    | **smu1 non è connesso** | Connettere lo strumento sul banco. |
    | **gate non ha limiti** oppure **ha limiti incompleti** | Impostare i tre limiti di sicurezza, oppure accettare di lavorare senza limiti. |
    | **gate è a 2.000 V: portare prima le uscite a zero** | Premere **Tutte le uscite a 0 V**{.ui}. |
    | **Sources 1 lasciato acceso a 0.500 V: azzerarlo dal banco** | Una misura precedente ha lasciato acceso quel canale. Premere **Azzera**{.ui} sul banco (vedi [Un canale lasciato acceso](bench.md#kept)). |
    | **Una misura è in corso: Curva di trasferimento** | Attendere, oppure premere **Vai alla misura**{.ui}. |
    | **NON in sicurezza: smu1 potrebbe essere ancora sotto tensione** | Controllare lo strumento e portarlo a zero sul banco. |
    | **Plugin non ancora preparato (solo la prima volta)** | Premere **Prepara**{.ui}; vedi [più sotto](#prepare). |
    | **Il banco di misura è occupato** | Ricontrollare fra un momento. |

### Filtrare la lista {#filter}

Con molti esperimenti si scrive in **Filtra gli esperimenti**{.ui}, oppure si preme <kbd>F3</kbd>. Il filtro cerca le parole del
nome dell’esperimento e del plugin (per un plugin danneggiato, il nome del file), e il sottotitolo diventa "1 su 2 esperimenti".
<kbd>Esc</kbd> svuota il filtro, un secondo <kbd>Esc</kbd> torna alla lista. Se nulla corrisponde, **Svuota il filtro**{.ui} mostra di
nuovo tutte le schede.

### Preparare un plugin la prima volta {#prepare}

Ogni plugin gira in un ambiente suo, costruito una volta sola. La scheda dice **Plugin non ancora preparato (solo la prima volta)**;
premere **Prepara**{.ui}. La scheda mostra **Preparazione del plugin (solo la prima volta)** con il tempo trascorso e un link
**Annulla**{.ui}, poi **Pronto**{.ui}. La costruzione richiede il programma `uv` ([installarlo](https://docs.astral.sh/uv/getting-started/installation/)
se manca).

### Quando non c’è niente, o qualcosa è rotto {#empty}

- **Nessun esperimento installato**{.ui}: NanoApp non ha trovato nessun plugin. La schermata indica la cartella in cui metterli;
  **Apri la cartella**{.ui} la mostra nel gestore file e **Aggiorna**{.ui} cerca di nuovo.
- **Non si può aprire**{.ui} su una scheda: il plugin è danneggiato (la scheda dice **Non elencato come esperimento**). **Dettagli**{.ui}
  (o <kbd>D</kbd>) mostra che cosa non va, da riferire a chi ha scritto il plugin.
- **I plugin si cercano in**{.ui}, sotto le schede, elenca le cartelle esistenti in cui NanoApp cerca: prima la cartella `plugins`
  di NanoApp stesso, poi quella nella cartella delle impostazioni. Ognuna è un link che la mostra nel gestore file.

## Compilare il modulo {#form}

La pagina di un esperimento ha un modulo: un campo per ogni parametro nella scheda **Parametri**{.ui}, con l’unità accanto al valore
e a volte una riga di aiuto. La maggior parte dei parametri sono numeri; alcuni sono una scelta da una lista, o un interruttore.

I campi partono dai valori dell’ultima misura di questo esperimento nel progetto (il campione, dalla misura più recente del
progetto), oppure dai valori predefiniti dell’esperimento se non ce n’è. **Predefiniti**{.ui} rimette i valori dell’esperimento.

![Il modulo di un esperimento, prima della misura](../assets/pictures/run-form.png)

Un valore sbagliato è spiegato sotto il suo campo, e **Avvia**{.ui} resta spento con una riga che nomina il campo.

??? note "Dettagli: che cosa dice il modulo di un campo"
    | Dice | Significa |
    |---|---|
    | **inserire un valore** | Il campo è vuoto. |
    | **non è un numero** | Il testo non è un numero. |
    | **un numero intero** | Il parametro deve essere un intero, come 21. |
    | **almeno 0.001 V** | Sotto il valore più basso che l’esperimento accetta. |
    | **al massimo 100 V** | Sopra il più alto che accetta. |
    | **scegliere uno della lista** | Un parametro a lista non ha una scelta valida. |

Sotto **Parametri**{.ui}, **Più di una misura?**{.ui} contiene **Aggiungi alla coda**{.ui} e **Aggiungi una serie…**{.ui}: vedi
[la coda](run.md#queue).

### Scegliere i canali {#roles-card}

Un esperimento che lavora con strumenti di più tipi, come lo sweep lock-in, ha una scheda **Canali**{.ui} sopra **Parametri**{.ui},
con un blocco per ruolo. Un ruolo offre i canali che gli sono stati dati sul [banco](bench.md#roles), con i loro limiti; qui si
sceglie quali usa questa misura. Un canale non serve mai due ruoli, quindi uno preso da un altro ruolo non viene offerto.

![Il modulo dello sweep lock-in: la scheda Canali sopra i parametri](../assets/pictures/run-lockin-form.png)

Un ruolo ha una di tre forme:

- **Un canale**: una casella con il canale, per esempio `lockin1 · ref`.
- **Un canale, oppure nessuno**: la stessa casella con **Nessuno**{.ui} per primo. Sceglierlo fa partire la misura senza quello
  strumento, e l’esperimento lascia fuori le sue colonne.
- **Una lista**: un titolo con quanti canali prende, per esempio **Sorgenti (da 0 a 6)**, e un blocco per canale. Il pulsante
  tratteggiato **Aggiungi Sorgente DC** aggiunge il prossimo canale libero, **×** toglie un blocco, <kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd>
  lo spostano e <kbd>Canc</kbd> lo rimuove. **Nessun canale libero.**{.ui} compare quando tutti i canali di quel tipo sono in uso.

Un blocco può avere **impostazioni sue** sotto il canale. Nell’immagine ogni sorgente ha **Uso** (**fixed**, **inner** o **outer**) e i
campi che ci vanno insieme: un **Valore** per una sorgente fissa, **Inizio**, **Fine** e **Punti** per un asse (vedi [campi che compaiono
quando servono](#when)). Ogni blocco ha i suoi valori. La coda, una serie e la registrazione della misura li conservano come ogni
altro valore.

Quando l’esperimento permette di scegliere che cosa succede a un canale alla fine, il blocco ha **Alla fine**{.ui}:

- **Azzera**{.ui} riporta il canale a 0 V quando la misura finisce;
- **Lascia acceso**{.ui} lo lascia alla sua tensione con l’uscita accesa. La riga del risultato lo dice ("gate lasciato acceso a 1.200 V") e
  il banco mostra il canale come [lasciato acceso](bench.md#kept).

Dove un canale può solo restare acceso, come il riferimento di un lock-in, non c’è niente da scegliere. Un canale lasciato acceso
adesso mostra "lasciato acceso a 0.500 V" nel suo blocco.

![Una misura finita che ha lasciato acceso il suo gate](../assets/pictures/run-done-kept.png)

### Chiudere i campi usati di rado {#groups}

Un modulo lungo è diviso in gruppi con un titolo (nell’immagine **Reference** e **Tempi**). Un gruppo che parte chiuso mostra il
titolo e **Mostra altro**{.ui}; **Mostra meno**{.ui} lo richiude. NanoApp ricorda ogni gruppo finché il programma resta aperto. Un
gruppo chiuso si apre da solo quando uno dei suoi campi è sbagliato.

### Campi che compaiono quando servono {#when}

Alcuni campi servono solo per certi valori di un altro: un **Valore** per una sorgente fissa, **Inizio**, **Fine** e **Punti** per una
che fa uno sweep. Cambiando **Uso** i campi cambiano. Un campo nascosto non viene controllato, non viene salvato con la misura e non
viene offerto a una [serie](run.md#series).

### Usare un file come parametro {#file}

Un parametro può essere un file, per esempio un elenco di valori di gate. **Scegli…**{.ui} lo legge subito, così l’esperimento può
controllarne il contenuto; il campo mostra poi nome e dimensione. Il modulo dice se il file non si può leggere, è troppo grande o è
di un tipo sbagliato.

Se il file cambia sul disco dopo la scelta, il campo dice "cambiato sul disco" e offre **Rileggi**{.ui}. Finché non viene premuto non
cambia niente: la misura usa esattamente ciò che il modulo ha controllato. All’avvio NanoApp copia il file nella cartella della misura.

![Un modulo con un file, e il riepilogo che chiede di confermare](../assets/pictures/run-confirm-form.png)

### Vedere che cosa scriverà la misura {#writes}

Sotto il modulo, "Scrive:" elenca le colonne della tabella della misura, per esempio "Scrive: gate, X, Y". Segue il modulo: lasciando
fuori uno strumento facoltativo, o trasformando una sorgente in un asse, le colonne cambiano. Sono le colonne del CSV e dei grafici.

### I controlli dell’esperimento {#own-problems}

Oltre ai limiti di ogni campo, un esperimento può controllare il modulo nel suo insieme, per esempio che l’armonica per la frequenza
resti entro ciò che il lock-in sa fare. Un problema compare in rosso sotto il campo che riguarda e tiene spento **Avvia**{.ui}. Il
controllo gira nel programma dell’esperimento mentre si scrive, quindi il messaggio può arrivare con un attimo di ritardo.

### Confermare prima della misura {#before-run}

Alcuni esperimenti mostrano prima un riepilogo. **Avvia**{.ui} (o <kbd>Ctrl ↵</kbd>) apre allora **Prima di questa misura**{.ui}, che
elenca che cosa sta per succedere: il campione, il numero di punti, la durata, che le uscite saranno accese. Il riepilogo lo prepara
l’esperimento mentre si aspetta.

- <kbd>Ctrl ↵</kbd> o **Avvia**{.ui} fa partire la misura. <kbd>↵</kbd> da solo no: il cursore parte su **Annulla**{.ui}.
- **Annulla**{.ui} o <kbd>Esc</kbd> chiude la finestra e non avvia niente.

Un esperimento senza riepilogo parte subito. La coda conserva il riepilogo con ogni voce e lo richiede prima che la voce parta; vedi
[quando la coda aspetta](run.md#hold).

**Dettagli (facoltativi)**{.ui} sotto il modulo dà un nome alla misura; vedi [Una misura](run.md#details).

Avanti: [fare una misura](run.md).
