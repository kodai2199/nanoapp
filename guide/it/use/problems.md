# Quando qualcosa va storto

!!! abstract "In breve"
    NanoApp segnala un problema nel punto in cui si presenta: sotto un campo, in un avviso, nella riga sotto un pulsante.
    Un’operazione rifiutata non modifica nulla e non viene ripetuta in automatico: si elimina la causa e si ripete
    l’operazione. Qui sotto i problemi sono ordinati per sintomo; i riquadri **Dettagli** spiegano i messaggi che non si
    spiegano da soli (`%1` sta per il nome o il numero che NanoApp inserisce).

- [Gli strumenti non sono pronti](#instruments-problems): uno strumento non risponde, un canale o un limite vengono rifiutati, le uscite non
  sono a zero.
- [Una misura non parte o non va a buon fine](#run-problems): un rifiuto, un parametro, una serie, una misura che si è fermata,
  la coda, l’elenco delle misure.
- [Un’analisi o un confronto viene rifiutato](#analysis-problems): una misura ancora in registrazione, una colonna che manca, un plugin che non c’è più o che è fallito.
- [Un plugin non compare o non funziona](#plugin-problems): nessun esperimento nell’elenco, un plugin che non si apre o non si
  riesce a preparare.
- [Un aggiornamento non è riuscito](#update-problems).
- [Altri problemi](#other-problems): la cartella dei dati, i file delle impostazioni, i nomi.

## Gli strumenti non sono pronti {#instruments-problems}

### Uno strumento non si trova o non risponde {#instruments-instruments}

La scheda di uno strumento indica **Non raggiungibile**{.ui} quando la connessione non è riuscita, e **Non risponde**{.ui}
quando uno strumento già connesso ha smesso di rispondere; il motivo segue l’etichetta, in poche parole perché stia nella scheda. La frase intera è a un passo: basta fermare il
puntatore sulla riga, oppure aprire il menu della scheda (i tre puntini, o il tasto <kbd>Menu</kbd>) e leggerne la fine.
NanoApp non ritenta da solo: eliminata la causa, si preme **Connetti di nuovo**{.ui} sulla scheda.

Una ricerca che finisce con "Nessuno strumento trovato" è stata eseguita, ma nessuno strumento ha risposto. Con
**Dettagli della ricerca**{.ui} si vede che cosa ha trovato ogni driver (**Nessun risultato**{.ui}, **Non cercato**{.ui} con il
motivo, oppure **Ricerca non riuscita**{.ui} con la causa; il pannello conta i driver che non hanno potuto cercare). Si
controllano il cavo, l’alimentazione e che l’interfaccia dello strumento sia attiva, poi si ripete con **Cerca di nuovo**{.ui}
oppure si aggiunge lo strumento **Per indirizzo**{.ui}. Nel pannello **Aggiungi strumento**{.ui}, sotto ogni campo compare che
cosa manca o non è ammesso.

??? note "Dettagli: i messaggi"
    | Messaggio | Che cosa è successo | Che cosa fare |
    |---|---|---|
    | **Non raggiungibile**{.ui}: … | La connessione non è riuscita. Il motivo dice dove: nessuna risposta entro il tempo previsto (cavo, alimentazione, indirizzo), un errore del driver, oppure un ambiente del plugin che non si è potuto preparare (detto come nella sezione Plugin: file di blocco, uv assente, costruzione non riuscita, durata eccessiva). | Risolvere quanto indicato dal motivo, poi premere **Connetti di nuovo**{.ui}. Per l’ambiente si veda [Un plugin non si può preparare](#not-prepared). |
    | **Non risponde**{.ui}: … | Lo strumento era connesso e ha smesso di rispondere: un comando è andato in timeout, oppure il programma del plugin si è chiuso. Se aveva un canale fuori dallo zero, quel canale ora è **NON in sicurezza**{.ui}. | Controllare strumento e cavo, premere **Connetti di nuovo**{.ui} e poi portare le uscite a zero (si veda [Un’uscita non è a zero](#not-at-zero)). |
    | "Il processo del plugin …" (non è partito entro %1 s, è terminato prima di essere pronto, non ha risposto a “%1” entro %2 s, non ha detto nulla per %1 s, è terminato mentre gli si chiedeva “%1”) | Il programma che esegue il driver del plugin non è partito, si è chiuso o è rimasto in silenzio. La fine di ciò che ha scritto è riportata fra virgolette, come sue parole. Le stesse frasi compaiono nella finestra **Aggiungi strumento**{.ui} (sotto il modello che non si è potuto cercare), su una scheda e nel registro di una misura come “Strumento %1 non risponde più: …”. | Controllare strumento e cavo, poi **Connetti di nuovo**{.ui}. Se il motivo dice che il programma si è chiuso subito, inviare quanto riporta a chi ha scritto il plugin. |
    | "Il manifesto di “%1” non corrisponde più al suo codice (differisce in: %2). Va eseguito “uv run python -m nanoapp_sdk sync” in %3." | Il codice del plugin è stato cambiato dopo aver scritto il manifesto, quindi il suo driver non viene usato. | Chi cura il plugin esegue `uv run python -m nanoapp_sdk sync` nella sua cartella; poi **Connetti di nuovo**{.ui}. |
    | "Gli strumenti GPIB e USB non si possono cercare: scrivere l’indirizzo" | Questo modello non è in grado di cercare gli strumenti da solo, come di solito accade con GPIB e USB. | Aggiungerlo **Per indirizzo**{.ui}. |
    | "%1 ha già questo indirizzo." | Sul PC c’è già %1, uno strumento dello stesso modello con questo indirizzo. | Usare %1, oppure correggere l’indirizzo. |
    | "Un altro processo di NanoApp sta ancora usando questo strumento, o ne sta portando le uscite a zero. …" | Lo tiene ancora un altro NanoApp, oppure un programma rimasto da un NanoApp chiuso mentre un’uscita non era a zero. | Attendere che le uscite arrivino a zero o chiudere l’altro NanoApp, poi **Connetti di nuovo**{.ui}. |
    | "“%1” ha lo stesso indirizzo e sta usando questo strumento. …" | Lo strumento è nell’elenco con due nomi, e se ne usa uno alla volta. | Disconnettere %1, poi **Connetti di nuovo**{.ui}. |
    | "NanoApp non riesce a riservare per sé lo strumento, quindi non si è collegato: …" | Non è stato possibile creare o bloccare il piccolo file che tiene un secondo NanoApp lontano dallo strumento, per il motivo riportato. | Correggere ciò che dice (permessi o spazio nella cartella utente), poi **Connetti di nuovo**{.ui}. |
    | "Esiste già uno strumento chiamato “%1”. Scegliere un altro nome." | Sullo stesso PC i nomi degli strumenti sono unici, senza distinzione tra maiuscole e minuscole. | Scegliere un altro nome. |
    | "%1 è simulato: gli strumenti simulati sono disattivati nelle Impostazioni" | Il canale di un collegamento è su uno strumento simulato, e **Strumenti simulati**{.ui} è disattivato, quindi il collegamento non ha un canale. | Mettere **Strumenti simulati**{.ui} su **Attivo**{.ui} nelle [Impostazioni](settings.md#general), oppure scegliere un canale reale. |
    | "Non è stato possibile leggere l’elenco degli strumenti. Una copia è conservata in %1." | Il file con gli strumenti del PC era danneggiato. NanoApp lo ha messo da parte in %1 e ha ripreso con l’elenco vuoto. | Aggiungere di nuovo gli strumenti; la copia permette di ricostruire che cosa c’era. |
    | "Non è stato possibile aprire gli strumenti: %1" | L’apertura degli strumenti non è riuscita per il motivo %1, e gli strumenti restano chiusi: ogni operazione risponde "Gli strumenti non sono aperti." | Eliminare la causa, poi riaprire il progetto. |

### NanoApp rifiuta un canale o un limite {#instruments-limits}

Se un numero non si può usare, non viene salvato e un messaggio sotto il campo spiega perché: il **Salto massimo**{.ui} deve
essere maggiore di zero, l’**Attesa tra i passi**{.ui} non può superare 60 s, un limite non può essere negativo. Quasi tutti gli altri rifiuti
dipendono da due regole: un canale serve un solo collegamento, e finché un canale non è a zero NanoApp non ne cambia i limiti,
non ne toglie i limiti e non scollega né rimuove il suo strumento. Si veda [Impostare i limiti di sicurezza](instruments.md#limits).

??? note "Dettagli: i messaggi"
    | Messaggio | Che cosa è successo | Che cosa fare |
    |---|---|---|
    | "Attendere che il canale arrivi." | Il canale si sta ancora portando, un passo alla volta, a un valore, oppure sta tornando a zero dopo un arresto. Fino all’arrivo le sue impostazioni sono bloccate. | Attendere che sia arrivato. |
    | "Portare prima le uscite a zero." | Il canale non è a zero: è rimasto acceso dopo una misura, oppure il suo livello è sconosciuto dopo un errore. | Premere **Azzera**{.ui} sulla riga del canale, oppure **Tutte le uscite a 0 V**{.ui}, poi ripetere. |
    | "Sotto il valore attuale del canale (%1)." | La **Tensione massima**{.ui} inserita è più bassa dell’uscita attuale del canale, %1. | Abbassare prima l’uscita, poi il limite. |
    | "Oltre il limite di sicurezza (%1)." | La tensione chiesta da una misura supera in modulo la **Tensione massima**{.ui}, %1: una tensione negativa conta per il suo valore assoluto. Non è stato impostato nulla. | Chiedere meno, oppure alzare il limite se il dispositivo lo regge. |
    | "questo canale è già usato" | Un canale serve un solo collegamento, e lo ha già un altro collegamento. | Scegliere un altro canale. |
    | "Lo strumento non ha ciò che serve all’esperimento: …" | Il modello dello strumento non offre ciò che serve al collegamento. | Scegliere il canale di uno strumento adatto. |
    | "Leggere prima l’avviso." / "Non ancora: attendere il conto alla rovescia." | Per lavorare senza limiti bisogna leggere l’avviso: il suo pulsante si attiva solo a fine conto alla rovescia ("Disponibile tra 7 s"), e se nel frattempo i limiti cambiano l’avviso riparte. | Riaprire **Lavora senza limiti…**{.ui} e attendere la fine del conto alla rovescia. |

### Gli strumenti sono occupati {#instruments-busy}

Mentre una misura usa gli strumenti, o mentre le uscite vengono portate a zero, NanoApp non accetta modifiche a strumenti, canali e
limiti. Non cambia nulla e nulla viene ritentato: l’operazione si ripete quando gli strumenti sono liberi.

??? note "Dettagli: i messaggi"
    | Messaggio | Che cosa è successo | Che cosa fare |
    |---|---|---|
    | "Le uscite stanno andando a zero. Riprovare tra un momento." | È in corso un azzeramento (**Tutte le uscite a 0 V**{.ui}, oppure quello che NanoApp esegue uscendo da un progetto), che porta i canali a 0 V un passo alla volta, e l’operazione richiesta riguarda proprio quei canali. | Attendere che **Tutte le uscite a 0 V**{.ui} non mostri più il tempo residuo, poi ripetere. |
    | "Una misura è in corso: attendere che finisca." / "Una misura sta usando %1: attendere che finisca." | Gli strumenti, o %1, sono prestati all’esperimento in corso, e nessun altro può usarli finché non vengono restituiti. | Attendere la fine della misura, oppure fermarla. |
    | "Gli strumenti non sono aperti." | Gli strumenti si stanno ancora aprendo o si stanno già chiudendo, oppure l’apertura non è riuscita (il messaggio "Non è stato possibile aprire gli strumenti" spiega perché). | Attendere un momento; se gli strumenti non si aprono, eliminare la causa e riaprire il progetto. |
    | "Non è stato modificato nulla: non è stato possibile scrivere il file (%1)." / "Il sistema ha segnalato un problema: %1. Non è stato modificato nulla." | Non si è riusciti a salvare la modifica nell’elenco degli strumenti o nel file degli strumenti del progetto, per il motivo %1; NanoApp ha annullato la modifica. | Liberare spazio o sistemare i permessi della [cartella dei dati](settings.md#data-folder), poi ripetere. |

### Un’uscita non è a zero {#not-at-zero}

NanoApp segna un canale come **NON in sicurezza**{.ui} quando non può essere certo che l’uscita sia a 0 V: lo strumento ha
smesso di rispondere con il canale acceso, una misura è finita senza confermarlo in sicurezza, oppure un azzeramento non è
riuscito. L’avviso compare in ogni sezione del progetto e resta finché NanoApp non rilegge lo zero su quel canale, cosa
possibile solo attraverso uno strumento connesso.

1. Controllare lo strumento: l’uscita potrebbe avere ancora la tensione indicata nell’avviso. Se si può farlo in sicurezza,
   spegnerla dallo strumento.
2. Se lo strumento non è connesso, premere **Connetti di nuovo**{.ui} sulla sua scheda; l’avviso indica allora "%1 è di nuovo qui.".
3. Premere **Tutte le uscite a 0 V**{.ui} (il **Riprova**{.ui} dell’avviso avvia lo stesso azzeramento). L’avviso scompare
   quando i canali arrivano a zero.

Uscendo da un progetto, NanoApp porta prima da solo tutte le uscite a zero (**Uscite a zero in corso…**{.ui}). Solo se questo
azzeramento non riesce si apre **Alcune uscite non sono a zero**{.ui}: **Resta**{.ui} riporta agli strumenti, **Riprova**{.ui}
ripete l’azzeramento, **Esci comunque**{.ui} rilascia gli strumenti dopo un ultimo tentativo di ciascun driver, e le uscite
possono restare accese. Si veda [Tutte le uscite a 0 V](instruments.md#zero).

??? note "Dettagli: i messaggi"
    | Messaggio | Che cosa è successo | Che cosa fare |
    |---|---|---|
    | "Contatto con %1 perso: %2 era a %3 %4. Controllare lo strumento" | Lo strumento %1 ha smesso di rispondere mentre il ruolo %2 era impostato a %3 %4, l’ultimo valore inviato (non misurato). L’uscita potrebbe essere ancora lì. | Riconnetterlo con **Connetti di nuovo**{.ui}, controllare l’uscita, poi premere **Tutte le uscite a 0 V**{.ui}. |
    | "Il livello di %1 su %2 non è noto: controllarlo sullo strumento" | Lo strumento %2 ha smesso di rispondere, o una misura vi è finita male, prima che l’app sapesse a che livello era il canale di %1. Un’uscita potrebbe essere accesa. | Guardare lo strumento, riconnetterlo con **Connetti di nuovo**{.ui}, poi premere **Tutte le uscite a 0 V**{.ui}. |
    | "Non è stato possibile portare %1 a zero: …" | Un passo dell’azzeramento non è riuscito per il ruolo %1; il motivo è quello del driver. | Controllare lo strumento, spegnerne l’uscita se serve e azzerare di nuovo. |
    | "%1 non ha raggiunto lo zero in tempo" | Si stava uscendo dal progetto e dopo 60 s l’azzeramento di %1 non era finito. NanoApp ha rilasciato lo strumento, dopo un ultimo tentativo del driver. | Controllare l’uscita sullo strumento. |
    | "Non è stato possibile portare le uscite a zero: …" | L’azzeramento stesso non è riuscito, oppure ha superato i 90 s: NanoApp non sa quali canali siano arrivati a zero. | Controllare tutti gli strumenti, poi azzerare di nuovo. |
    | "NanoApp non ha potuto confermare che questi canali siano a zero: %1. Controllare gli strumenti." | Compare una volta, dopo essere usciti dal progetto con dei canali ancora accesi: gli strumenti sono stati rilasciati, e per i canali %1 lo zero non è confermato. | Controllare quelle uscite sugli strumenti. |
    | "Gli strumenti non si sono chiusi bene: controllare gli strumenti." / "Gli strumenti si stavano ancora chiudendo. Controllare gli strumenti." | La chiusura degli strumenti si è interrotta, oppure era ancora in corso quando il progetto si è chiuso: NanoApp non conosce lo stato delle uscite. | Controllare le uscite sugli strumenti. |

## Una misura non parte o non va a buon fine {#run-problems}

### La misura non parte {#no-start}

Il motivo è un’etichetta rossa sulla scheda che lo riguarda (**Collegamenti**{.ui} per un canale, uno strumento o i suoi
limiti, **Imposta la misura**{.ui} per un valore), con accanto il pulsante che lo risolve; un motivo che nessuna scheda
riguarda (una misura in corso altrove, un plugin non preparato) resta una riga sotto **Avvia**{.ui}. Le sue frasi sono le stesse
dell’[elenco degli esperimenti](experiments.md#choose): manca un canale, uno strumento non è connesso, mancano i limiti,
un’uscita non è a zero, c’è già una misura in corso, il plugin non è preparato oppure gli strumenti sono occupati. Un avvio rifiutato non
cambia nulla: nessuno strumento viene impegnato e non viene creata la cartella della misura.

??? note "Dettagli: gli altri motivi di rifiuto"
    | Messaggio | Che cosa è successo | Che cosa fare |
    |---|---|---|
    | "%1 lasciato acceso a %2: azzerarlo dagli strumenti" | Una misura precedente si è conclusa lasciando acceso questo canale, e la nuova misura non lo usa. NanoApp non lo azzera da solo. | Premere **Azzera**{.ui} su quel canale negli strumenti, oppure assegnare il canale a questa misura, che partirà da %2 (si veda [Un canale lasciato acceso](instruments.md#kept)). |
    | "%1 richiede questo tipo di strumento: %2 (non %3)" | Il canale assegnato al ruolo %1 appartiene a uno strumento di tipo %3, mentre l’esperimento richiede %2. | Scegliere un altro canale in [Collegamenti](experiments.md#connections). |
    | "%1 è un elenco di canali in questo esperimento; gli strumenti ne danno uno solo" / "%1 richiede almeno %2 canali; gli strumenti ne danno %3" / "%1 indica il canale “%2” di %3, che ha: %4" | Gli strumenti e l’esperimento non si accordano sul ruolo %1: un canale dove serve un elenco, troppi o troppo pochi canali, o un canale che lo strumento non ha. La stessa frase compare nell’elenco degli esperimenti e nella coda. | Correggere in [Collegamenti](experiments.md#connections). |
    | "%1 non è tra gli strumenti" / "Nessuna connessione con %1" / "%1 è legato a %2, che questo computer non ha" / "%1 ha rifiutato la misura. Lo strumento riporta: “…”" | Una misura in coda, o avviata subito dopo una modifica degli strumenti, ha trovato uno strumento scomparso, non collegato, assente da questo computer o contrario. Quanto ha detto lo strumento è riportato a parte. Non resta nulla in esecuzione. | Controllare lo strumento nella pagina [Strumenti](instruments.md) e avviare di nuovo. |
    | "La misura non si può salvare: …" / "Non si sono potute scrivere le note: il registro è chiuso" | La cartella della misura non si è potuta creare o scrivere; il motivo del sistema è riportato fra virgolette. Non è partito nulla. | Liberare spazio o correggere i permessi della cartella del progetto, poi avviare di nuovo. |
    | "Non è stato possibile avviare: una misura è in corso" | Si esegue una sola misura alla volta, e una è già in corso. | Attendere che finisca, oppure fermarla. |
    | "Questo esperimento non c’è più" / "Quell'esperimento non c'è più: aggiornare" | Dall’ultima lettura dell’elenco, il plugin dell’esperimento è stato spostato o rimosso, oppure non è più leggibile. | Premere **Aggiorna**{.ui} nell’elenco degli esperimenti; se l’esperimento non ricompare, si veda [Un plugin non si può aprire](#damaged). |
    | "Il progetto si sta chiudendo" | Si sta uscendo dal progetto, e lì non parte più nulla. | Per continuare, scegliere **Resta**{.ui} nella finestra di uscita, oppure riaprire il progetto. |
    | "Il riepilogo si è fermato con un errore: %1" | Il codice dell’esperimento che scrive **Prima di questa misura**{.ui} ha dato un errore, oppure il suo programma non ha risposto. Non è partito nulla. | Se %1 indica un file e una riga, inviarlo a chi ha scritto l’esperimento; se parla di tempi o dell’ambiente, riprovare. |
    | "Il riepilogo è stato rifiutato: %1" | L’esperimento non accetta uno dei parametri per questa misura; %1 dice quale e perché. | Correggere quel parametro e premere di nuovo **Avvia**{.ui}. |
    | "Il modulo è cambiato mentre si preparava il riepilogo: ricominciare" | Mentre si preparava **Prima di questa misura**{.ui} è cambiato un parametro, un canale o gli strumenti. | Premere di nuovo **Avvia**{.ui}. |
    | "Non è stato possibile preparare il riepilogo: %1" / "Non è stato possibile avviare: qualcosa è andato storto dentro NanoApp" | Un errore di NanoApp, non del modulo né dell’esperimento. Non è partito nulla. | Riprovare; se si ripete, passare il messaggio e il registro (Impostazioni, **Diagnostica**{.ui}) a chi si occupa di NanoApp. |

### Un parametro non viene accettato {#wrong-value}

Il messaggio compare sotto il campo del parametro, e finché un campo non è corretto **Avvia**{.ui} resta disattivato; l’etichetta **Imposta la misura**{.ui} diventa rossa e dice il motivo, o quanti valori correggere. I messaggi dicono che cosa il campo accetta:
"inserire un valore", "un numero intero", "almeno %1", "scegliere uno della lista". Per i canali: "scegliere un canale",
"questo canale è già usato", "sceglierne almeno %1". Si veda [Collegamenti](experiments.md#connections).

??? note "Dettagli: i campi file"
    - "Scegliere un file per “File degli impulsi”": un parametro di tipo file non ha un valore predefinito, quindi il file va scelto.
    - "deve essere un file .csv" e "pulses.csv pesa 14 MB, oltre il limite di 10 MB": il tipo e la dimensione che il campo accetta (sono esempi: dipendono
      dall’esperimento).
    - "non si può leggere: %1": il sistema non ha permesso di aprire il file; %1 dice perché.
    - "cambiato sul disco: rileggerlo": il file è cambiato dopo la lettura, e la misura userebbe ancora il contenuto vecchio.
      Premere **Rileggi**{.ui}.

### Una serie non è valida {#wrong-series}

La riga sotto **Valori**{.ui}, in **Aggiungi una serie**{.ui}, dice che cosa non va, e finché non è a posto non entra nulla in
coda. Un elenco si scrive `0.1, 0.2, 0.5`; con la virgola decimale gli elementi si separano con il punto e virgola:
`0,1; 0,2; 0,5`. Le virgole senza spazio dopo separano un elenco solo con tre valori o più, come `1,2,3`, o se ogni valore ha il punto, come `0.5,1.5`: `0,5` da solo viene
rifiutato, e la riga dice i due modi di scriverlo. Un intervallo si scrive `da:a:passo`, per esempio `0.1:0.5:0.1`, e comprende l’estremo finale se i passi ci
arrivano. Una serie produce al massimo 200 misure, e ogni valore deve essere accettato dal parametro.

??? note "Dettagli: i messaggi"
    - "Il passo si allontana dalla fine dell’intervallo": il segno del passo è sbagliato, come in `0.5:0.1:0.1`. Per scendere il
      passo va negativo: `0.5:0.1:-0.1`.
    - "%1 è sotto il valore minimo, %2" e "%1 è sopra il valore massimo, %2": %1 è il primo valore fuori da quanto il parametro
      accetta, %2 il limite. Restringere l’intervallo.
    - "%1 non è un parametro numerico": si possono variare solo i parametri numerici. Sceglierne un altro.

### Una misura si è fermata da sola {#stopped}

Per prima cosa si apre la misura con **Dettagli**{.ui} e se ne legge il messaggio (si veda
[Se una misura non va a buon fine](run.md#failed)). In entrambi i casi i punti acquisiti fino a quel momento restano salvati.

- **Fallita**{.ui}: l’esperimento si è chiuso con un errore. NanoApp ha poi provato a portare a zero tutte le uscite, anche quelle dei
  canali impostati su **Lascia acceso**{.ui}; l’etichetta
  **NON in sicurezza**{.ui} accanto a **Fallita**{.ui} indica che per uno non ha avuto conferma, e gli strumenti lo segnalano (si veda
  [Un’uscita non è a zero](#not-at-zero)). Il messaggio dice la causa:
    - un limite di sicurezza, come "gate: 30.0 V is beyond the limit of 25.0 V (max_voltage)" (il testo resta in inglese):
      l’esperimento ha chiesto più del limite, e lo strumento non è stato portato a quel valore. Si abbassa il parametro, oppure
      si alza il limite sugli [strumenti](instruments.md#limits) se il dispositivo lo sopporta.
    - uno strumento che ha smesso di rispondere: controllare lo strumento e il cavo.
    - un file e una riga del codice dell’esperimento: è un errore dell’esperimento. Messaggio, file e riga vanno inviati a chi lo
      ha scritto.
- **Interrotta**{.ui}: NanoApp o il computer si sono fermati durante la misura, quindi nessuno ha portato le uscite a zero.
  Controllare gli strumenti e azzerarli dagli strumenti.

??? note "Dettagli: uscire durante una misura"
    Uscendo da un progetto con una misura in corso, NanoApp chiede di fermarla (**Ferma ed esci**{.ui}). Se dopo 10 s la misura
    non è finita compare **Esci comunque**{.ui}, che chiude il programma dell’esperimento senza attendere: la misura viene
    registrata come fallita e NON in sicurezza. La finestra elenca poi che cosa va controllato:

    - "Il progetto è stato chiuso e la misura %1 è stata abbandonata.": la misura non si è conclusa ed è stata lasciata. I suoi
      punti restano.
    - "Il programma della misura non si è fermato.": non è stato possibile fermare il programma. Premendo di nuovo
      **Esci comunque**{.ui} il progetto si chiude comunque.
    - "Strumenti prestati alla misura e non restituiti: %1.": NanoApp non raggiunge più questi strumenti e non li ha azzerati.
      Le loro uscite vanno spente dagli strumenti.

### La coda non va avanti {#queue-waits}

La scheda **Coda**{.ui} dice perché è in attesa, e non viene scartato nulla: si veda [Quando la coda aspetta](run.md#hold).

??? note "Dettagli: i messaggi"
    | Messaggio | Che cosa è successo | Che cosa fare |
    |---|---|---|
    | "Non è stato possibile aggiungere alla coda: si sta lasciando il progetto" | Il progetto si sta chiudendo, quindi la coda non si può modificare. | Per continuare, scegliere **Resta**{.ui} nella finestra di uscita e aggiungere di nuovo. |
    | "Non si può modificare durante una misura: il modulo è bloccato" | Per modificare una voce bisogna caricarne i parametri nel modulo, che durante una misura è bloccato. La voce resta in coda così com’è. | Modificarla quando la misura è finita. |
    | "La voce non si è potuta rimettere nella coda ed è andata persa" | Una voce tolta dalla coda per modificarla non è rientrata, e i suoi parametri non sono neppure nel modulo. | Aggiungerla di nuovo dalla pagina dell’esperimento. |

### L’elenco delle misure {#saving}

La cartella di una misura resta anche quando i suoi dati non si possono leggere: **Mostra nel gestore file**{.ui} la apre. Per
i permessi e lo spazio libero della cartella dei dati si veda [Cartella dei dati](settings.md#data-folder).

??? note "Dettagli: i messaggi"
    | Messaggio | Che cosa è successo | Che cosa fare |
    |---|---|---|
    | "I dati della misura non si possono leggere." | Il file `run.json` della misura è danneggiato, manca, oppure viene da un’altra versione di sviluppo. NanoApp non lo ripara; i file dei dati restano. | Aprire la cartella con **Mostra nel gestore file**{.ui}. |
    | "Manca il file dei dati della misura (points.parquet). …" | Il file `points.parquet` della misura è stato spostato o rimosso fuori da NanoApp: la misura non si apre e non si esporta. | Rimettere il file nella cartella della misura. |
    | "Il sistema ha risposto: %1" | Il salvataggio dei dettagli o lo spostamento delle misure non è riuscito, per il motivo %1 dato dal sistema. Le misure già spostate restano dove sono arrivate. | Eliminare la causa (permessi, spazio libero), poi ripetere. |
    | "La misura non è più nell’elenco." | La cartella è stata spostata o rimossa fuori da NanoApp; ora l’elenco è aggiornato. | Nulla. |
    | "Una misura è in corso: non si può modificare finché non termina." | Quella misura è in corso. | Attendere che finisca. |
    | "Nome e Campione sono una sola riga di al massimo 80 caratteri." | C’è un a capo, oppure più di 80 caratteri. | Accorciarli. |
    | "La misura è già in quel progetto." / "Quel progetto non esiste più." | Una delle misure è già nel progetto scelto, quindi non si è spostato nulla; oppure il progetto è stato rimosso o rinominato nel frattempo. | Scegliere un altro progetto in **Sposta in un progetto…**{.ui}. |

### Un’analisi o un confronto viene rifiutato {#analysis-problems}

Il foglio di **Analizza…**{.ui} lo dice in una riga sotto l’elenco, il modulo di un’analisi in una riga sotto i suoi campi e un
confronto in una riga sotto i suoi pulsanti. Nomina la misura, la colonna o l’analisi di cui si tratta, nella lingua della
finestra. Un rifiuto non cambia nulla: eliminare la causa e chiedere di nuovo. Quando un’analisi parte e poi fallisce, il
modulo dice *L’analisi è fallita.* e poi, a parte e tra virgolette, ciò che ha detto il plugin stesso (*Il plugin riporta: “…”*):
quella parte è dell’autore del plugin, nella lingua in cui l’ha scritta, ed è il posto dove cercare la causa.

??? note "Dettagli: i messaggi"
    | Messaggio | Che cosa è successo | Che cosa fare |
    |---|---|---|
    | "“%1” è ancora in registrazione: analizzarla a registrazione conclusa." / "Non è stato possibile confrontare le misure: la misura %1 è ancora in registrazione: confrontarla a registrazione conclusa." | La misura %1 è ancora in corso, quindi la sua tabella non è completa. | Attendere la fine della misura e chiedere di nuovo. |
    | "“%1” richiede almeno %n misure." / "“%1” accetta al massimo %n misure." | All’analisi %1 sono state date meno misure, o più misure, di quante ne accetta. | Selezionare il numero giusto di misure. |
    | "“%1” richiede una colonna in %2 per “%3” in ogni misura." | Un ingresso dell’analisi, %3, non trova in una delle misure una colonna nell’unità %2. | Scegliere misure che l’hanno rilevato, oppure un’altra colonna nel modulo. |
    | "“%1” non ha la colonna “%2”." / "In “%1” la colonna “%2” è in %3, ma l’analisi richiede %4." / "In “%1” la colonna “%2” contiene testo, non numeri." | La colonna scelta nel modulo non è nella misura %1, è in un’altra unità, oppure non è una colonna di numeri. | Scegliere un’altra colonna nel modulo. |
    | "L’analisi non ha l’ingresso “%1”: gli ingressi sono %2." / "Non è stata scelta nessuna colonna per “%1”." | All’analisi è stato chiesto un ingresso che non dichiara, oppure un ingresso è rimasto senza colonna. | Scegliere una colonna per ogni ingresso. Se il plugin è cambiato nel frattempo, riaprire il modulo. |
    | "Non si è potuta leggere una misura. Il lettore riporta: “…”" / "Una misura è stata scritta da una versione di NanoApp che questa non sa leggere." / "“…” non c’è più." | I dati o la tabella di una misura sono danneggiati, vengono da un’altra versione di sviluppo, oppure la cartella è stata spostata. | Guardare la misura in [L’elenco delle misure](#saving); lasciarla fuori dalla selezione. |
    | "Non esiste nessun plugin chiamato “%1”. Plugin trovati: …" (e le altre righe sul plugin) | Il plugin che ha fatto l’analisi non è installato, oppure non si può usare. | Si veda [Un plugin non compare o non funziona](#plugin-problems). |
    | "Un’analisi è in corso: attendere che finisca." | Un’analisi alla volta. | Attendere, oppure premere **Ferma**{.ui} nel suo modulo. |
    | "L’analisi è fallita. Il plugin riporta: “…”" | L’analisi è partita e ha sollevato un errore. | Leggere il testo tra virgolette; inviarlo a chi ha scritto il plugin. Il risultato fallito resta con il suo registro. |

## Un plugin non compare o non funziona {#plugin-problems}

### L’elenco non mostra esperimenti o modelli di strumento {#no-plugin}

Esperimenti e modelli di strumento arrivano con i plugin. **Nessun esperimento installato**{.ui} significa che nessuno dei
plugin trovati offre un esperimento; **Nessun modello di strumento tra cui scegliere**{.ui}, sugli strumenti, che nessuno offre un
modello di strumento. Entrambe le schermate indicano le cartelle in cui NanoApp cerca: basta mettere la cartella del plugin in
una di queste e premere **Aggiorna**{.ui} (nella schermata degli esperimenti **Apri la cartella**{.ui} la apre), oppure
aggiungere il plugin dalle [Impostazioni](plugins.md#list). Il messaggio "La cartella dei plugin non esiste ancora" indica che
nessuna di quelle cartelle esiste: in questo caso la via più semplice è aggiungere il plugin dalle Impostazioni.

Un’installazione normale porta con sé i plugin di NanoApp, quindi un elenco vuoto di solito vuol dire che sono stati nascosti
nelle Impostazioni. Il source meter simulato compare solo con **Strumenti simulati**{.ui} su **Attivo**{.ui}: gli strumenti offrono
**Mostra gli strumenti simulati**{.ui}.

### Un plugin non si può aprire {#damaged}

Una scheda con **Non si può aprire**{.ui} e **Non elencato come esperimento**{.ui} appartiene a un plugin che NanoApp non è
riuscito a leggere. **Dettagli**{.ui} (o il tasto <kbd>D</kbd>) mostra il motivo e il file del plugin. I casi più comuni, per
chi gestisce il plugin:

- il `pyproject.toml` non è valido: il motivo indica la riga;
- un esperimento o un driver è nel codice ma non nel manifesto (un plugin da Git): eseguire `python -m nanoapp_sdk sync` nella cartella del
  plugin;
- due cartelle contengono un plugin con lo stesso nome: NanoApp ignora la seconda; rimuoverne o nasconderne una.

Poi si preme **Prepara di nuovo**{.ui} sulla sua riga nelle [Impostazioni](plugins.md#list). Si veda [Scrivere un plugin](../write/index.md).

### Un plugin non si può preparare {#not-prepared}

Prima del primo uso ogni plugin riceve un ambiente Python tutto suo, che `uv` costruisce a partire dal file di blocco del plugin,
`uv.lock` (si veda [Perché un plugin va preparato](plugins.md#environments)). La prima costruzione scarica dei pacchetti, quindi
serve la connessione a internet. Se non riesce, la scheda e la pagina Plugin delle Impostazioni ne dicono il motivo.

??? note "Dettagli: i messaggi"
    | Messaggio | Che cosa è successo | Che cosa fare |
    |---|---|---|
    | "Il plugin non si può preparare: uv non è installato" / "uv non è installato e NanoApp ne ha bisogno per preparare un plugin. La pagina Stato spiega come installarlo." | NanoApp non ha trovato `uv`, né accanto a sé né nel sistema. Un plugin già preparato funziona anche senza. | Installare `uv` (la pagina **Diagnostica**{.ui} spiega come), poi premere di nuovo **Prepara**{.ui}. |
    | "Il plugin non si può preparare: il file di blocco non è aggiornato" | L’`uv.lock` del plugin non corrisponde ai pacchetti richiesti dal suo `pyproject.toml`, e NanoApp costruisce solo da un lock esatto. | Chi gestisce il plugin esegue `uv lock` nella sua cartella; poi si preme di nuovo **Prepara**{.ui}. |
    | "Il plugin non si può preparare: non ha un file di blocco" | Nella cartella del plugin manca `uv.lock`. | Come sopra: `uv lock` nella sua cartella. Per un plugin da Git è l’autore ad aggiungere il file al repository. |
    | "Non è stato possibile preparare il plugin. uv riporta: “%1”" / "Non si è potuto costruire l’ambiente del plugin. uv riporta: “%1”" | `uv` non è riuscito. %1 è la parte finale del suo output, citata così come l’ha scritta (le righe su una riga sola, unite da “ / ”, dal primo “error” in poi): di solito manca la connessione, un pacchetto non si trova o non è disponibile la versione di Python richiesta. | Risolvere quanto indicato da %1 (di solito, collegarsi a internet), poi preparare di nuovo. |
    | "Non è stato possibile preparare il plugin: l’operazione è durata troppo." / "La costruzione dell’ambiente del plugin è durata troppo ed è stata interrotta." | `uv` ha impiegato più di 10 minuti; segue, citato, quanto aveva scritto fino a quel momento. | Controllare la connessione a internet, poi preparare di nuovo. |
    | "Git non è installato. Installarlo (la pagina Stato spiega come), poi riprovare." | Per aggiungere, aggiornare o controllare un plugin da Git serve il programma `git`. | Installare Git, poi ripetere. |
    | "Git non ci è riuscito: %1" | Git è partito ma non è riuscito; %1 è il suo messaggio, per esempio un indirizzo sbagliato o la rete assente. | Correggere l’indirizzo o la connessione, poi ripetere. |
    | "Si sta ancora facendo altro. Riprovare quando finisce." | La pagina Plugin svolge un lavoro alla volta, e uno è già in corso (un download, una costruzione, un controllo degli aggiornamenti). | Attendere che finisca, poi ripetere. |
    | "Una misura, la coda, un’analisi o uno strumento sta usando questo plugin. Riprovare quando finisce." | Un plugin non si può modificare mentre lo usa una misura, una voce in coda, un’analisi o, per un driver, uno strumento connesso o lasciato acceso. | Lasciar finire misura, coda e analisi; per un driver, uscire dal progetto così che gli strumenti si chiudano. Poi ripetere. |

## Un aggiornamento non è riuscito {#update-problems}

**Aggiorna**{.ui} prepara la nuova versione, chiude NanoApp e la installa; al riavvio NanoApp dice com’è andata.
"L’aggiornamento alla %1 non è riuscito: %2. La %3 è ancora qui." significa che l’installazione non è riuscita ed è stata
rimessa la versione precedente. Se invece il messaggio finisce con "non è stata rimessa: eseguire di nuovo la riga di
installazione", bisogna fare proprio questo (si veda [Aggiornare](install.md#updating)). **Mostra il registro**{.ui} apre la
cartella con il registro dell’aggiornamento.

??? note "Dettagli: i rifiuti"
    La pagina Aggiornamenti delle Impostazioni segnala un rifiuto con una riga rossa; non è stato installato nulla.

    | Messaggio | Che cosa è successo | Che cosa fare |
    |---|---|---|
    | "Una misura o la coda è in corso. Aggiornare quando finisce." | L’aggiornamento chiude NanoApp, e quindi interromperebbe la misura e la coda; viene rifiutato anche mentre si prepara un aggiornamento o si cerca una nuova versione. | Lasciar finire misura e coda, oppure attendere un momento, poi premere di nuovo **Aggiorna**{.ui}. |
    | "Non c’è una nuova versione a cui aggiornare." | Non è uscita una versione più recente, oppure è stata nascosta fino alla successiva. | Nulla. |
    | "NanoApp qui non può aggiornarsi da solo. Usare il comando o la pagina indicati." | Questa copia viene da uno zip, da un AppImage o da un gestore di pacchetti (Homebrew, AUR, winget), che la aggiornano a modo loro. | Eseguire il comando indicato, oppure scaricare la nuova versione dalla pagina. |
    | "Nessun aggiornamento era pronto a partire. Riprovare ad aggiornare." | Non c’era nulla di pronto da installare, per esempio dopo aver scelto di restare quando NanoApp ha chiesto di chiudersi. | Premere di nuovo **Aggiorna**{.ui}. |
    | "NanoApp non ha potuto ottenere ciò che serve per aggiornarsi in sicurezza: %1" | Prima di installare, NanoApp scarica l’elenco dei componenti della nuova versione e di quella attuale, per poter annullare un aggiornamento fallito. Un download non è riuscito (%1 dice quale e perché), oppure questa copia non è una release. | Controllare la connessione e riprovare. Una copia di sviluppo si aggiorna a mano. |
    | "Il sistema ha rifiutato: %1" | Il sistema ha rifiutato un passaggio dell’aggiornamento, per esempio la scrittura nella cartella temporanea. | Controllare spazio libero e permessi, poi ripetere. |

## Altri problemi {#other-problems}

??? note "Dettagli: i messaggi"
    | Messaggio | Che cosa è successo | Che cosa fare |
    |---|---|---|
    | "NanoApp non può usare la cartella dei dati. Scegliere un’altra cartella nelle Impostazioni o cambiare i permessi della cartella." | Sulla cartella dei dati, dove si trovano utenti, progetti e misure, mancano i permessi, oppure al suo posto c’è un file. Nel frattempo **Nuovo utente**{.ui} e **Nuovo progetto**{.ui} sono disattivati. | Scegliere un’altra cartella nelle [Impostazioni](settings.md#data-folder), oppure sistemarne i permessi (o collegare il disco su cui si trova). |
    | "NanoApp non può scrivere lì (%1). Scegliere un’altra cartella o cambiare i permessi di quella cartella." | La scrittura non è riuscita per il motivo %1 dato dal sistema (sola lettura, disco pieno): in una cartella appena scelta come cartella dei dati, che quindi non viene usata, oppure creando un utente o un progetto. | Scegliere un’altra cartella, oppure eliminare la causa. |
    | "Non è stato possibile leggere il file delle impostazioni, quindi NanoApp è partito con le impostazioni predefinite. Una copia del file è conservata in %1." | Il file delle impostazioni generali di NanoApp (cartella dei dati, lingua, finestra) era danneggiato. NanoApp è partito con i valori predefiniti e ha conservato il file danneggiato come %1. | Se la cartella dei dati non era quella predefinita, sceglierla di nuovo, poi le altre impostazioni; la copia contiene i valori di prima. |
    | "Il file delle impostazioni %1 non si può leggere, quindi la scelta non è stata salvata. Riparare o rimuovere quel file." | Il file delle impostazioni dell’utente, %1, è danneggiato. La scelta appena fatta vale solo fino alla chiusura di NanoApp. | Riparare il file o cancellarlo (NanoApp ne scrive uno nuovo), poi scegliere di nuovo. |
    | "“%1” esiste già qui. Scegliere un altro nome." | Esiste già un utente o un progetto con quel nome, senza distinzione tra maiuscole e minuscole. | Scegliere un altro nome. |
    | "Questo progetto è aperto. Uscire prima dal progetto, poi rinominarlo." / "Una misura sta scrivendo in questo progetto. Attendere che finisca, poi rinominarlo." | Rinominare un progetto vuol dire rinominarne la cartella, cosa impossibile mentre è aperto o mentre una misura ci scrive. | Uscire dal progetto, o attendere la fine della misura, poi rinominarlo. |
    | "Il numero di misure è cambiato mentre si decideva (ora %1). Non è stato rimosso nulla: controllare di nuovo e confermare ancora." | Tra l’apertura della rimozione e la conferma, una misura è stata creata, conclusa o rimossa. | Leggere il nuovo numero e confermare di nuovo. |
    | "Questo sistema non ha un cestino dove spostarlo (%1), quindi non è stato rimosso nulla. NanoApp non elimina mai in modo definitivo." | Rimuovere un utente o un progetto sposta la sua cartella nel cestino, e questo sistema non ne ha uno. | Se va eliminata davvero, cancellare la cartella dal gestore file. |
    | "Si è verificato un errore: %1" / "Si è verificato un errore. Non è stato modificato nulla." | Un errore imprevisto dentro NanoApp, scritto nel registro con i dettagli. | Riprovare una volta; se si ripete, passare il messaggio e il registro (Impostazioni, **Diagnostica**{.ui}) a chi si occupa di NanoApp. |
