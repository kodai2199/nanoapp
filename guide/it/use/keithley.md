# Source meter Keithley

NanoApp pilota i source meter Keithley 2400, 2420, 6430 e 2612 via GPIB, con il plugin `keithley` che si installa
insieme all’app. La pagina è per chi collega uno di questi strumenti agli strumenti: come connetterlo, il limite di corrente
che ogni misura gli invia, che cosa consente ciascun modello e le regole che il driver rispetta perché un dispositivo
collegato allo strumento non abbia mai sorprese.

!!! abstract "In breve"
    Si connette via GPIB, con una libreria VISA installata. Il **Limite di corrente (compliance)**{.ui} di ogni canale si
    imposta sugli strumenti ed è **1 µA** finché non lo si cambia. NanoApp non esegue mai il reset dello strumento: dopo una
    misura l’uscita resta accesa a 0 V.

## Connettere un Keithley {#connect}

Il driver parla con lo strumento attraverso VISA, quindi il computer deve poter raggiungere il GPIB: serve un adattatore
GPIB e, su Windows, NI-VISA con il driver dell’adattatore. Senza NI-VISA il plugin ripiega su `pyvisa-py`, che raggiunge
un adattatore GPIB solo se è installato il suo supporto GPIB (su Linux, linux-gpib); un computer che non ha né l’uno né
l’altro non trova alcuno strumento, e non segnala altri problemi.

1. Accendere lo strumento e controllarne l’indirizzo GPIB sul pannello frontale.
2. Sugli strumenti, premere **Aggiungi strumento**{.ui}. La ricerca elenca gli strumenti GPIB che VISA vede e tiene i Keithley
   che il plugin conosce, ciascuno nella forma «Keithley 2400, serial 1234567». Selezionarne uno.
3. Un Keithley che non si trova (collegamento USB o LAN, ricerca senza risultati) si aggiunge **Per indirizzo**{.ui}:
   scegliere il **Modello**{.ui}, scrivere l’indirizzo VISA come lo si scrive di solito (`GPIB0::24::INSTR`) e premere
   **Aggiungi**{.ui} ([Aggiungere uno strumento](instruments.md#add-instrument)).

Un 2400, un 2420 o un 6430 ha un solo canale, `out`; un 2612 ne ha due, `a` e `b`, configurati e limitati in modo
indipendente.

### Lo strumento parla in modo 488.1 {#mode}

Uno strumento della famiglia 2400 può rispondere in due linguaggi: **SCPI**, che il driver usa, e il modo 488.1, più
vecchio. In modo 488.1 la ricerca lo trova comunque, ma lo segnala come inutilizzabile: «Keithley 2400, serial 1234567
(488.1 mode: switch it to SCPI in MENU › COMMUNICATION)». Si fa come dice, dal pannello frontale dello strumento, lo si
spegne e riaccende se il menu lo chiede, e si preme **Cerca di nuovo**{.ui}.

Se lo strumento non risponde affatto, si veda [Uno strumento non si trova o non risponde](problems.md#instruments-instruments).

## Il limite di corrente {#limit}

Ogni misura invia a ogni canale del source meter il suo **Limite di corrente (compliance)**{.ui} prima della prima
tensione, così è lo strumento stesso a tenere la corrente sotto quel valore, qualunque cosa faccia l’esperimento
([Gli strumenti](instruments.md#current-limit)). Il limite si imposta per canale sugli strumenti, insieme agli altri
[limiti di sicurezza](instruments.md#limits), e **vale 1 µA finché non lo si cambia**. Va bene per un gate e troppo poco per un
canale che porta corrente: un drain a decine di microampere legge una riga piatta a 1 µA, non un numero sbagliato, e il
rimedio è un limite più alto. Conviene sceglierlo poco sopra la corrente massima che ci si aspetta, non la massima che lo
strumento può dare.

Il driver controlla inoltre il valore con la tabella del modello qui sotto e rifiuta quello che ne sta fuori, prima di
inviare qualunque cosa. Limite e tensione dipendono poi l’uno dall’altra: un 2400 dà 1.05 A fino a 21 V ma solo 105 mA
fino a 210 V, quindi un limite di 0.5 A con un livello di 100 V viene rifiutato, con un messaggio che dice di abbassare
prima il limite di corrente.

## Che cosa consente ciascun modello {#models}

Sono i valori che il driver fa rispettare, ricavati dai fogli dati degli strumenti. Un livello o un limite fuori da
questi valori viene rifiutato e non si invia nulla.

| Modello | Tensione e corrente che può dare | Limite di corrente accettato |
|---|---|---|
| 2400 | fino a ±21 V con ±1.05 A; fino a ±210 V con ±105 mA | da 1 nA a 1.05 A |
| 2420 | fino a ±21 V con ±3.15 A; fino a ±63 V con ±1.05 A | da 10 nA a 3.15 A |
| 6430 | fino a ±210 V con ±105 mA | da 1 fA a 105 mA |
| 2612, 2612A, 2612B (ogni canale) | fino a ±20.2 V con ±1.5 A; fino a ±202 V con ±100 mA | da 10 nA a 1.5 A |

!!! warning "La riga del 6430 non è confermata"
    Il foglio dati del 6430 non si è potuto recuperare quando il driver è stato scritto, quindi le sue cifre vanno
    ancora controllate sul manuale. La [verifica sugli strumenti](#lab-check) del laboratorio li conferma o li corregge.

La tabella limita lo strumento, non l’esperimento. La **Tensione massima**{.ui} degli strumenti è 200 V per impostazione
predefinita (la regola della vecchia app per un back gate): si può abbassare, o alzare fino al limite del modello.

## Usato come misuratore {#meter}

Un canale Keithley si può usare anche solo per misurare, in un esperimento che lo offre come misuratore (la
[misura lock-in](lockin.md#wires) lo fa, con **Misuratori Keithley**). Il suo **Modo del misuratore** è uno di tre:

- **Voltmetro (sorgente 0 A)**: il canale eroga 0 A sotto un **Limite di tensione** (10 V all’inizio) e legge la tensione.
  Il limite deve essere uno di quelli che il modello consente; l’uscita deve essere spenta quando la misura parte, altrimenti la
  misura viene rifiutata («Spegnere l’uscita prima di usarla come voltmetro»).
- **Amperometro (sorgente 0 V)**: il canale eroga 0 V sotto il suo limite di corrente e legge la corrente. Se l’uscita è già
  accesa a una tensione, prima va a 0 V con i passi del canale; un’uscita che eroga corrente viene rifiutata.
- **Leggi com’è**: nulla viene cambiato e si leggono sia la tensione sia la corrente. Un’uscita spenta viene rifiutata («L’uscita
  è spenta: usarla come voltmetro o amperometro»).

Alla fine della misura il canale viene rimesso come era: un’uscita accesa dalla misura va a 0 V e si spegne; una già accesa va a
0 V e resta accesa. In una misura un canale è sorgente o misuratore, non entrambi. Nessun reset, come sempre.

## Le regole di sicurezza {#safety}

Il driver rispetta le regole della vecchia app del laboratorio, e le porta un passo più in là:

- **Non esegue mai il reset dello strumento.** Un reset porta l’uscita a 0 V in un solo salto e fa perdere la tensione
  impostata di proposito; un salto sul gate può danneggiare il dispositivo. Connettere e identificare lo strumento
  significa solo leggere. Il primo uso di un canale in una misura imposta la sorgente su tensione, la lettura di corrente
  sulla portata automatica e il limite di corrente, tutto in modo esplicito, così il reset non serve per arrivare a uno
  stato noto.
- **Una sorgente di corrente spenta resta come è stata lasciata.** L’azzeramento, **Ferma**{.ui} e un valore di 0 V non vi
  cambiano nulla: non esce niente. Viene impostata su tensione, con il suo limite di corrente, solo quando le si chiede
  una tensione diversa da 0.
- **Dopo una misura l’uscita resta accesa a 0 V.** La misura riporta la tensione a 0 V a passi, entro i limiti degli strumenti,
  e lascia l’uscita accesa; una misura non spegne mai un’uscita che era accesa. Un canale [lasciato acceso](instruments.md#kept) resta alla tensione
  scelta.
- **Una sorgente impostata a mano a 0 A viene spenta** da **Azzera**{.ui}, da **Tutte le uscite a 0 V**{.ui} e dalla chiusura
  degli strumenti, su un canale usato da un ruolo.
- **Un valore che lo strumento non sa dare viene rifiutato prima di inviarlo.** Una tensione oltre il campo del modello,
  un limite di corrente fuori dalla sua tabella e una tensione che il limite di corrente in uso non consente fanno
  terminare la misura con un messaggio che nomina il modello e il limite.
- **Un’uscita accesa che eroga corrente viene rifiutata.** Se il canale è acceso e impostato per erogare corrente, non
  tensione, la misura non lo tocca: termina con «channel out's output is on and sourcing current: nothing was changed».
  Si spegne l’uscita dallo strumento oppure si usa un altro canale.
- **Gli errori dello strumento vengono mostrati.** Dopo aver configurato un canale il driver legge la coda degli errori, e
  un’impostazione che lo strumento ha rifiutato fa terminare la misura con il testo dello strumento.

Il driver non passa dai morsetti frontali a quelli posteriori e viceversa: restano come li ha lo strumento.

## Fermare la misura se l’uscita si spegne {#output-check}

Ogni canale Keithley ha un interruttore, **Ferma la misura se questa uscita si spegne**, negli strumenti, spento all’inizio.
Se è attivo, il driver chiede allo strumento a ogni lettura se l’uscita è ancora accesa. Se non lo è, la misura si ferma con
«The gate's output was switched off during the run» (il messaggio è in inglese, con il nome del ruolo) e ogni canale torna a 0 V, come in ogni errore. La domanda aggiunge qualche
millisecondo a ogni lettura: si lascia l’interruttore spento, a meno che una misura non debba mai continuare con l’uscita spenta.
L’interruttore si legge all’avvio di una misura; è disattivato (in grigio) mentre una misura usa gli strumenti.

## Il salto diretto massimo {#edge}

Un canale Keithley invia un livello con un solo comando solo se si è impostato il suo **Salto diretto massimo** negli strumenti
([Impostare i limiti di sicurezza](instruments.md#limits)) e la variazione non lo supera. Il driver controlla anche il livello
rispetto alla tabella del modello e al limite di corrente, come per ogni livello. Senza un salto impostato, una misura che
chiede un salto diretto è rifiutata prima di partire ([Impulsi](pulses.md#edges)).

## Che cosa confermerà la verifica sugli strumenti {#lab-check}

I test del plugin girano su uno strumento simulato da uno script, mai su uno vero. Quello che non possono mostrare si
controlla in laboratorio, con l’app installata e un Keithley vero:

- la ricerca trova ogni Keithley, e un 2400 in modo 488.1 viene segnalato;
- connettere un Keithley con l’uscita accesa ne lascia invariato il livello (lo mostra il pannello frontale);
- una curva di trasferimento e una curva di uscita su un dispositivo noto, con le impostazioni di una vecchia misura,
  coincidono con quelle della vecchia misura, affiancate in [Confronta](analyse.md), compresi il ritorno della scansione e un dispositivo
  trattenuto dal limite di 1 µA;
- le due curve si analizzano nell’app;
- i valori della tabella qui sopra sono confermati o corretti.
