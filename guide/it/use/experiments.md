# Esperimenti

Un esperimento è un tipo di misura, per esempio una curva di trasferimento. Gli esperimenti arrivano nei plugin; NanoApp elenca
quelli che trova. Ognuno ha un modulo di valori e un grafico.

NanoApp include due esperimenti, la curva di trasferimento e la curva IV, e un modello di strumento, il source meter simulato.
Sono plugin che stanno nella cartella `plugins` di NanoApp stesso, la prima voce sotto **I plugin si cercano in**{.ui} in fondo
alla schermata Esperimenti. I plugin che aggiungi tu vanno nella cartella `plugins` della tua cartella delle impostazioni, la
seconda voce. NanoApp elenca solo le cartelle che esistono. Per aggiungere, aggiornare o nascondere plugin senza maneggiare una cartella,
usa **Impostazioni**{.ui}, **Plugin**{.ui} (vedi [I plugin nelle Impostazioni](plugins.md)).

## Scegliere un esperimento {#choose}

Premi **Esperimenti**{.ui} nella barra laterale, oppure premi <kbd>2</kbd>. La schermata elenca una scheda per ogni esperimento. Il
sottotitolo li conta, per esempio "1 esperimento trovato".

![La lista degli esperimenti](../assets/pictures/experiments.png)

Una scheda mostra:

- il nome dell'esperimento, e il plugin da cui viene, con la sua versione;
- **Serve**: i ruoli che usa e il loro tipo, per esempio "Serve gate e drain (source meter)". Sono i ruoli a cui hai dato dei
  canali sul [banco di misura](bench.md#roles);
- una riga che dice se può partire, con un punto: **Pronto**{.ui} in verde, oppure in ambra con il motivo per cui non può, e un
  link che ti porta a sistemarlo;
- l'etichetta **Ultimo aperto**{.ui} sull'esperimento che hai eseguito per ultimo in questo progetto. La lista si apre con quella scheda
  selezionata, o con la prima se il progetto non ha ancora misure (le schede seguono l'ordine dei nomi dei plugin). Potrebbe non essere
  quella che vuoi: fai clic sulla scheda, oppure spostati con <kbd>↑</kbd> <kbd>↓</kbd>.

I motivi che puoi incontrare, e che cosa fare:

| La scheda dice | Che cosa fare |
|---|---|
| **Serve gate: nessun canale scelto** | Scegli un canale per il ruolo sul banco. |
| **smu1 non è connesso** | Connetti lo strumento sul banco. |
| **gate non ha limiti** oppure **ha limiti incompleti** | Imposta i tre limiti di sicurezza, oppure accetta di lavorare senza limiti. |
| **gate è a 2.000 V: porta prima le uscite a zero** | Premi **Tutte le uscite a 0 V**{.ui}. |
| **Sources 1 lasciato acceso a 0.500 V: azzerarlo dal banco** | Una misura precedente ha lasciato acceso quel canale. Premi **Azzera**{.ui} sul banco (vedi [Un canale lasciato acceso](bench.md#kept)). |
| **Una misura è in corso: Curva di trasferimento** | Aspetta che finisca, oppure vai alla misura con **Vai alla misura**{.ui}. |
| **NON in sicurezza: smu1 potrebbe essere ancora sotto tensione** | Guarda lo strumento e portalo a zero sul banco. |
| **Plugin non ancora preparato (solo la prima volta)** | Premi **Prepara**{.ui}; vedi sotto. |
| **Il banco di misura è occupato** | Aspetta un momento e guarda di nuovo. |

Il link sulla scheda, **Vai al banco di misura**{.ui}, ti porta al banco (puoi anche premere <kbd>1</kbd>). Una scheda che non può
partire si può comunque aprire; la sua pagina dice perché.

Apri un esperimento facendo clic sulla sua scheda, oppure spostandoti su di essa con <kbd>↑</kbd> <kbd>↓</kbd> e premendo
<kbd>↵</kbd>. Il grande pulsante in alto dice che cosa fa <kbd>↵</kbd>: c'è scritto **Apri**{.ui} e il nome dell'esperimento,
oppure **Prepara**{.ui} e il suo nome.

### La prima volta: preparare un plugin {#prepare}

Ogni plugin gira in un ambiente suo. La prima volta che apri un esperimento, NanoApp deve costruirlo. La scheda dice
**Plugin non ancora preparato (solo la prima volta)**, e il pulsante dice **Prepara**{.ui}. Premilo. Mentre lavora, la scheda dice
**Preparazione del plugin (solo la prima volta)** con il tempo trascorso, e un link **Annulla**{.ui}. Serve il programma `uv`
installato sul computer; se non ce l'hai, [installa prima uv](https://docs.astral.sh/uv/getting-started/installation/). Quando ha
finito la scheda dice **Pronto**{.ui}. Non dovrai aspettare di nuovo.

### Quando non c'è niente, o qualcosa è rotto {#empty}

- **Nessun esperimento installato**{.ui}: NanoApp non ha trovato nessun plugin. La schermata dice in quale cartella metterli.
  **Apri la cartella**{.ui} la mostra nel gestore file e **Aggiorna**{.ui} cerca di nuovo.
- Una scheda con l'etichetta **Non si può aprire**{.ui}: il suo plugin è danneggiato. La scheda dice
  **Non elencato come esperimento**. Premi **Dettagli**{.ui} (oppure <kbd>D</kbd>) per leggere che cosa non va, e mostralo a chi
  ha scritto il plugin.
- La riga **I plugin si cercano in**{.ui} sotto le schede elenca le cartelle in cui NanoApp cerca. Ognuna è un link che mostra la
  cartella nel gestore file.

## Compilare il modulo {#form}

La pagina di un esperimento ha un modulo: un campo per ogni parametro, in una scheda chiamata **Parametri**{.ui}. Ogni campo mostra
la sua unità accanto al valore e può avere una riga di aiuto sotto. I campi partono con i valori predefiniti dell'esperimento.
**Predefiniti**{.ui} li rimette.

![Il modulo di un esperimento, prima della misura](../assets/pictures/run-form.png)

La maggior parte dei parametri sono numeri. Alcuni sono una scelta da una lista, o un interruttore. Se un valore è sbagliato, il
modulo dice perché sotto il campo:

| Dice | Significa |
|---|---|
| **inserisci un valore** | Il campo è vuoto. |
| **non è un numero** | Hai scritto qualcosa che non è un numero. |
| **un numero intero** | Il parametro deve essere un numero intero, come 21. |
| **almeno 0.001 V** | Il valore è sotto il più basso che l'esperimento accetta. |
| **al massimo 100 V** | Il valore è sopra il più alto che accetta. |

Finché un campo è sbagliato, **Avvia**{.ui} è spento e una riga sotto dice quale campo non è valido.

### La scheda Canali {#roles-card}

Un esperimento che lavora con strumenti di più tipi, come lo sweep lock-in, ha una seconda scheda sopra **Parametri**{.ui}:
**Canali**{.ui}. Contiene un blocco per ogni ruolo dell'esperimento. I canali che offre sono quelli che hai dato al ruolo sul
[banco](bench.md#roles), con i loro limiti; qui scegli quali di essi usa questa misura.

![Il modulo dello sweep lock-in: la scheda Canali sopra i parametri](../assets/pictures/run-lockin-form.png)

Un ruolo ha tre forme:

- **Un canale.** Una casella con il canale, per esempio `lockin1 · ref`. C'è sempre.
- **Un canale, oppure nessuno.** La stessa casella, con **Nessuno**{.ui} per primo nella lista. Scegli **Nessuno**{.ui} per far
  partire la misura senza quello strumento; l'esperimento lascia fuori le sue colonne.
- **Una lista.** Un titolo con quanti canali prende, per esempio **Sorgenti (da 0 a 6)**, e un blocco per ogni canale scelto.
  Premi il pulsante tratteggiato **Aggiungi Sorgente DC** per aggiungere il prossimo canale libero, e la **×** su un blocco per
  toglierlo. Premi <kbd>Alt ↑</kbd> o <kbd>Alt ↓</kbd> su un blocco per spostarlo, <kbd>Canc</kbd> per rimuoverlo. Quando tutti i canali di quel
  tipo sono in uso, una riga sotto dice **Nessun canale libero.**{.ui}. Un canale non serve mai due ruoli, quindi un canale preso da un altro
  ruolo non viene offerto.

Un blocco può avere **impostazioni sue**, in una riga sotto il canale. Nell'immagine ogni sorgente ha **Uso**
(**fixed**, **inner** o **outer**) e poi i campi che ci vanno insieme: un **Valore** per una sorgente fissa, **Inizio**, **Fine** e
**Punti** per un asse (vedi [Campi che compaiono quando servono](#when)). Ogni blocco ha i suoi valori, quindi due sorgenti possono fare
cose diverse. La coda, una serie e la registrazione della misura li conservano come ogni altro valore.

Quando l'esperimento ti lascia scegliere che cosa succede a un canale alla fine, il blocco ha **Alla fine**{.ui} con
**Azzera**{.ui} e **Lascia acceso**{.ui}. **Azzera**{.ui} riporta il canale a 0 V quando la misura finisce, come sempre. **Lascia acceso**{.ui} lo
lascia alla sua tensione con l'uscita accesa; la riga del risultato lo dice ("gate lasciato acceso a 1.200 V") e il banco mostra il canale come
[lasciato acceso](bench.md#kept). Quando un canale può solo essere lasciato acceso, come il riferimento di un lock-in, non c'è niente da scegliere.
Sotto un canale lasciato acceso adesso, il blocco dice "lasciato acceso a 0.500 V".

![Una misura finita che ha lasciato acceso il suo gate](../assets/pictures/run-done-kept.png)

### Gruppi {#groups}

Un modulo lungo è diviso in gruppi, ognuno con un titolo: nell'immagine, **Reference** e **Tempi**. Un gruppo che parte chiuso mostra solo il
titolo e **Mostra altro**{.ui}; premilo per aprire i campi, e **Mostra meno**{.ui} li richiude. Serve per le impostazioni che tocchi di rado.
NanoApp ricorda come hai lasciato ogni gruppo finché il programma resta aperto. Un gruppo chiuso si apre da solo quando uno dei suoi
campi è sbagliato, così non ti sfugge mai il motivo per cui **Avvia**{.ui} è spento.

### Campi che compaiono quando servono {#when}

Alcuni campi servono solo per certi valori di un altro campo. Compaiono quando servono e spariscono quando non servono: un
**Valore** per una sorgente fissa, **Inizio**, **Fine** e **Punti** per una che fa un sweep. Cambia **Uso** e i campi cambiano. Un campo che non vedi
non viene controllato, non viene salvato con la misura e non viene offerto a una [serie](run.md#series).

### Un file {#file}

Un parametro può essere un file, per esempio un elenco di valori di gate. Il campo ha **Scegli…**{.ui} e, dopo che hai scelto, il nome del
file e la sua dimensione. NanoApp legge il file in quel momento, così l'esperimento può controllare che cosa contiene; il modulo dice se
non riesce a leggerlo, se è troppo grande o di un tipo sbagliato.

Se il file cambia sul disco dopo che l'hai scelto, il campo dice "cambiato sul disco" e offre **Rileggi**{.ui}. Non cambia niente finché
non lo premi: la misura usa esattamente quello che il modulo ha controllato. Quando la misura parte, NanoApp tiene una copia del file nella
cartella della misura, così puoi sempre vedere che cosa ha usato.

![Un modulo con un file, e il riepilogo che chiede di confermare](../assets/pictures/run-confirm-form.png)

### Che cosa scriverà la misura {#writes}

Sotto il modulo una riga che comincia con "Scrive:" elenca le colonne della tabella della misura, per esempio "Scrive: gate, X, Y". Segue
il modulo: lascia fuori uno strumento facoltativo, o trasforma una sorgente in un asse, e le colonne cambiano. È quello che troverai nel
CSV e nei grafici.

### I problemi dell'esperimento {#own-problems}

Oltre ai limiti di ogni campo, un esperimento può controllare il modulo nel suo insieme: per esempio che l'armonica per la frequenza
resti sotto quello che il lock-in sa fare. Un problema che trova compare sotto il campo che riguarda, in rosso, come gli altri (vedi la
tabella sopra), e **Avvia**{.ui} resta spento finché non sparisce. Il controllo gira nel programma dell'esperimento mentre scrivi, quindi il
messaggio può arrivare un attimo dopo che ti sei fermato.

### Prima di questa misura {#before-run}

Alcuni esperimenti ti chiedono di guardare ancora una volta prima di partire. Premi **Avvia**{.ui} (o <kbd>Ctrl ↵</kbd>) e una finestra,
**Prima di questa misura**{.ui}, elenca che cosa sta per succedere: il campione, quanti punti, quanto durerà, che le uscite saranno accese.

- <kbd>Ctrl ↵</kbd> o **Avvia**{.ui} fa partire la misura. <kbd>↵</kbd> da solo no: il cursore parte su **Annulla**{.ui}, così un tocco veloce su
  <kbd>↵</kbd> non può avviare una misura.
- **Annulla**{.ui} o <kbd>Esc</kbd> chiude la finestra e non avvia niente.
- Il riepilogo lo prepara l'esperimento mentre aspetti; se ci mette un attimo, la finestra lo dice.

Quando invece aggiungi la misura alla coda, o [una serie](run.md#series), il riepilogo resta con ogni voce e la coda non si ferma a
chiedere. Vedi [La coda](run.md#queue).

Se l'esperimento non ha un riepilogo, **Avvia**{.ui} parte subito, come prima.

Sotto il modulo, **Dettagli (facoltativi)**{.ui} ti lascia dare un nome alla misura; vedi [Una misura](run.md#details).

Avanti: [fai una misura](run.md).
