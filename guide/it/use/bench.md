# Il banco di misura

Il **Banco di misura**{.ui} è il posto dove dici a NanoApp che cosa hai sul tavolo. Ha due parti:

- **Strumenti · questo PC**: gli strumenti collegati a questo computer. Tutti i progetti di questo computer vedono la stessa lista.
- **Ruoli · questo progetto**: quale canale di quale strumento fa quale parte in questo progetto, ciascuno con i suoi limiti di
  sicurezza. Un ruolo è un nome che un esperimento usa per qualcosa che gli serve, per esempio `gate` e `drain` per una curva di
  trasferimento.

Un esperimento parte solo quando ogni ruolo che gli serve ha un canale, lo strumento è connesso e i limiti sono impostati.
Sotto il titolo, il banco dice sempre che cosa fare dopo, per esempio **Prossimo passo: aggiungi uno strumento.**; il grande
pulsante in alto a destra fa quel passo. Su un banco vuoto i tre passi sono schede numerate: **Aggiungi uno strumento**{.ui},
**Scegli i canali**{.ui} e **Imposta limiti**{.ui}.

Quando il primo strumento è sul banco, le schede spariscono. Tre pulsanti sotto il titolo, 1 **Strumenti**{.ui},
2 **Ruoli**{.ui} e 3 **Limiti di sicurezza**{.ui}, saltano a ciascuna parte e mostrano una spunta quando quella parte è a posto;
quando tutte e tre sono a posto spariscono. Il grande pulsante cambia con il passo: **Scegli il canale**{.ui}, poi
**Imposta limiti**{.ui}, poi **Scegli un esperimento**{.ui}.

![Un banco di misura pronto](../assets/pictures/bench.png)

## Attivare gli strumenti simulati {#simulated}

Puoi imparare tutto quello che c'è in questa pagina senza hardware. NanoApp include un **source meter simulato**: uno strumento
finto che risponde come uno vero, con tre canali: `a` e `b` sono il gate e il drain di un transistor inventato, e `c` è un diodo. Tutto quello che produce porta l'etichetta **Simulato**{.ui}.

All'inizio è spento. Finché è spento e non è installato nessun altro modello di strumento, un banco vuoto dice
**Nessun modello di strumento tra cui scegliere**{.ui}. Accendilo in uno di questi due modi:

- premi **Mostra gli strumenti simulati**{.ui} su quel banco vuoto; oppure
- premi <kbd>Ctrl ,</kbd> per aprire le **Impostazioni**{.ui}, trova **Strumenti simulati**{.ui} e scegli **Attivo**{.ui}.

Accendere o spegnere l'interruttore riapre il banco, quindi fallo prima di impostare qualsiasi cosa. L'impostazione appartiene al
computer, non a un progetto. Vedi [Impostazioni](settings.md#settings).

Se il banco dice ancora che non ci sono modelli di strumento, mancano dei plugin. I modelli di strumento arrivano nei plugin; il
banco dice in quali cartelle NanoApp cerca, e **Aggiorna**{.ui} cerca di nuovo. Vedi
[Un plugin non compare](problems.md#plugin-problems).

## Aggiungere uno strumento {#add-instrument}

1. Premi **Aggiungi strumento**{.ui} (<kbd>Ctrl I</kbd>).
2. Il pannello inizia subito la ricerca (**Ricerca in corso…**{.ui}). Ogni strumento trovato compare sotto **Trovati**{.ui} con il
   suo indirizzo. I source meter simulati sono `SIM::1` e `SIM::2`.
3. Scegline uno. Il pannello compila **Modello**{.ui}, **Indirizzo**{.ui} e un **Nome**{.ui}, `smu1` per il primo source meter.
4. Cambia il nome, se vuoi. Premi **Aggiungi**{.ui} (<kbd>↵</kbd>).

Un nuovo strumento dice **Non connesso**{.ui} finché non scegli uno dei suoi canali per un ruolo: sceglierlo connette lo
strumento (vedi [Dare un canale ai ruoli](#roles)).

![Il pannello Aggiungi strumento, qui alla seconda aggiunta: SIM::1 è già sul banco e il nome suggerito è smu2](../assets/pictures/bench-add.png)

Uno strumento già presente sul banco è segnato **già presente**{.ui} e non si può scegliere di nuovo. **Cerca di nuovo**{.ui}
ripete la ricerca.

Non tutti gli strumenti si possono trovare. Per un modello che non può cercare, come gli strumenti GPIB e USB, il pannello lo
dice. Usa invece **Per indirizzo**{.ui}: scegli il **Modello**{.ui}, scrivi l'**Indirizzo**{.ui} come lo scrive lo standard dello
strumento (per esempio `GPIB0::24::INSTR`), scrivi un **Nome**{.ui} e premi **Aggiungi**{.ui}. Un nome può usare lettere, cifre,
- e _, al massimo 40, e due strumenti non possono avere lo stesso nome né lo stesso indirizzo. Il source meter simulato risponde
solo da `SIM::1` a `SIM::4`.

La scheda di uno strumento mostra il suo nome, il modello, l'indirizzo, i canali e che cosa sta facendo:

| Dice | Significa |
|---|---|
| **Connessione in corso**{.ui} | NanoApp lo sta aprendo. |
| **Connesso**{.ui} | Risponde. Un punto verde. |
| **Non connesso**{.ui} | È nella lista ma non è aperto. |
| **Non raggiungibile**{.ui} | Nessuno risponde al suo indirizzo. Segue il motivo. |
| **Non risponde**{.ui} | C'era e ha smesso di rispondere. |

Per gli ultimi due, la scheda ha un pulsante **Riprova**{.ui}. Premi <kbd>↵</kbd> su una scheda, oppure i tre puntini, per il suo
menu: **Connetti**{.ui} o **Disconnetti**{.ui}, **Rinomina…**{.ui}, **Cambia indirizzo…**{.ui} e **Rimuovi da questo PC**{.ui}.
Rimuovere non cancella dati; le misure e i file restano dove sono, ma i progetti che usavano lo strumento ti chiederanno di
nuovo un canale. Non puoi cambiare gli strumenti mentre una misura li usa.

## Che cosa sono i canali di uno strumento {#channels}

Un source meter ha canali che fanno tutti la stessa cosa. Gli altri strumenti no. Un amplificatore lock-in ha un'uscita che
genera il segnale di riferimento, uscite ausiliarie che danno una tensione e ingressi che ne leggono una. NanoApp chiama **tipo**
quello che un canale sa fare, e la scheda dello strumento lo scrive su ogni riga.

![Uno strumento con canali di tipi diversi, e i ruoli che li usano](../assets/pictures/bench-lockin-form.png)

Ogni canale è una riga della scheda:

- il suo nome, per esempio `ref`, `aux1` o `in1`;
- il suo tipo, per esempio **Voltmetro** o **Sorgente DC**. Un canale può averne più di uno, e allora la riga li elenca, per
  esempio "Lock-in · Sorgente di frequenza";
- un'etichetta con il ruolo che usa il canale. Un canale che nessuno usa non ha etichetta;
- a destra, che cosa fa adesso: le letture di un lock-in, la "voltage 31.0 mV" di un voltmetro, il "level 0 V" di un'uscita.

I tipi, e quello che le righe mostrano, vengono dal driver dello strumento: un nuovo modello di strumento porta i suoi. Per
scriverne uno, vedi [Un driver](../write/driver.md#channel-kinds).

## Dare un canale ai ruoli {#roles}

Ogni scheda sotto **Ruoli · questo progetto**{.ui} è un ruolo. Il suo sottotitolo dice chi ne ha bisogno, per esempio **Usato da
Curva di trasferimento**. Una riga sopra le schede dice che cosa fare, per esempio "Curva di trasferimento richiede gate e
drain: scegli il canale per ciascuno."

Per ogni ruolo:

1. Apri la lista **Canale**{.ui}: la casella sotto l'etichetta **Canale**{.ui} sulla scheda del ruolo. Mostra **Nessuno**{.ui} finché il ruolo
   è vuoto. Elenca ogni canale di ogni strumento sul banco, per esempio `smu1 · canale a · Simulato`.
2. Scegline uno. NanoApp salva subito la tua scelta. Scegli **Nessuno**{.ui} per lasciare di nuovo vuoto il ruolo.

Per l'esempio, imposta `gate` su `smu1 · canale a` e `drain` su `smu1 · canale b`. Due ruoli non possono condividere un canale.
Un canale che è tenuto da un altro ruolo mostra il nome di quel ruolo tra parentesi, e i tasti freccia lo saltano. Per la curva IV, dai a `smu` il canale `c` del source meter simulato, il diodo.

Non puoi cambiare il canale di un ruolo mentre la sua uscita è lontana da zero volt, o mentre si sta muovendo. Porta prima
l'uscita a zero; vedi [Tutte le uscite a 0 V](#zero).

Se lo strumento di un ruolo non è più su questo computer, oppure è simulato e hai spento gli strumenti simulati, la scheda lo
dice in ambra.

### Un ruolo che prende più canali {#list-roles}

Alcuni ruoli prendono più di un canale, o nessuno. Lo sweep lock-in ha un ruolo di sorgenti, una lista di sorgenti DC. La sua
scheda dice che cosa contiene ("Sorgente DC · da 1 a 6": almeno una, al massimo sei) e chi lo usa.

![Un ruolo con una lista di canali: due sorgenti, ciascuna con i suoi limiti](../assets/pictures/bench-lists.png)

Sotto il titolo, ogni canale della lista è una riga: il suo posto nella lista, il canale (`lockin1 · aux1`), i suoi limiti su
una riga (per esempio "5 V · 0.1 V · 0.05 s"), che cosa fa adesso, **Modifica limiti**{.ui} e una **×**.

- **Aggiungere.** La casella sotto le righe dice **Aggiungi Sorgente DC**. Aprila e scegli uno dei canali liberi di quel tipo.
  Quando la lista è piena lo dice ("Pieno: al massimo 6."); quando non c'è nessun canale libero dice **Nessun canale libero.**{.ui}.
  Se il ruolo ne vuole almeno uno, la scheda dice "Servono almeno 1." finché non c'è.
- **Togliere.** La **×** in fondo alla riga toglie il canale dalla lista. Il canale torna libero e le righe sotto salgono.
- **Spostare.** L'ordine è quello che vede l'esperimento. Premi <kbd>Alt ↑</kbd> o <kbd>Alt ↓</kbd> su una riga per spostarla.
- **Limiti per ogni canale.** **Modifica limiti**{.ui} apre nella riga i tre limiti di sicurezza [di quel canale](#limits). Ogni canale ha i
  suoi limiti, quindi una seconda sorgente può averne di più bassi della prima. Mentre i campi sono aperti il pulsante dice
  **Fatto**{.ui}. Un canale appena aggiunto non ha ancora limiti, quindi la sua riga si apre subito.

Come per un ruolo singolo, niente di questo si può cambiare mentre una misura usa gli strumenti.

Un ruolo può anche essere facoltativo: **Nessuno**{.ui} nella sua casella **Canale**{.ui} lo lascia vuoto, e l'esperimento parte senza.

## Impostare i limiti di sicurezza {#limits}

Un source meter può dare qualsiasi tensione tu gli chieda. I limiti di sicurezza sono il massimo che NanoApp chiederà a un canale,
qualunque cosa dica un esperimento. NanoApp rifiuta un esperimento che chiede di più. Ogni ruolo ne ha tre, conservati per questo
progetto:

| Campo | Significato |
|---|---|
| **Tensione massima**{.ui} | La tensione più grande, positiva o negativa. Niente oltre questo valore viene mai inviato. |
| **Salto massimo**{.ui} | La variazione singola più grande. Una variazione più grande viene fatta a passi non più grandi di questo valore. Non può essere zero. |
| **Attesa tra i passi**{.ui} | La pausa tra due passi, in secondi, al massimo 60. |

Scrivi un numero in ogni campo e premi <kbd>↵</kbd>, oppure esci dal campo. Il numero viene salvato. Finché non sono impostati
tutti e tre, la scheda ha l'etichetta **Senza limiti**{.ui} o **Limiti incompleti**{.ui}, e ogni esperimento che richiede il ruolo
dice che non ha limiti, o che ha limiti incompleti, e non parte. Con tutti e tre impostati l'etichetta è **Limiti impostati**{.ui}.

L'immagine all'inizio di questa pagina mostra un esempio che funziona con il source meter simulato e la curva di trasferimento:

| Ruolo | Tensione massima | Salto massimo | Attesa tra i passi |
|---|---|---|---|
| `gate` | 25 | 1 | 0.01 |
| `drain` | 1 | 0.1 | 0.01 |

Un esperimento che chiede più di un limite finisce **Fallita**{.ui}, e il suo errore nomina il limite. La curva di trasferimento
fa variare il gate da -20 V a 20 V per impostazione predefinita, quindi una **Tensione massima**{.ui} del gate sotto 20 la fa
fallire. Vedi [Una misura è fallita](problems.md#stopped).

Non puoi impostare la **Tensione massima**{.ui} sotto il valore a cui il canale si trova adesso, e non puoi togliere un limite
mentre il canale è lontano da zero.

### Lavorare senza limiti {#no-limits}

Se vuoi davvero un ruolo senza limiti, premi **Lavora senza limiti…**{.ui} sulla sua scheda. NanoApp ti avverte:

> NanoApp invierà a gate qualsiasi tensione richieda un esperimento, senza rampa, in un solo passo.

La finestra ha **Annulla**{.ui}, **Imposta limiti**{.ui} (ti porta al primo campo dei limiti) e un pulsante grigio che conta alla
rovescia per 10 secondi. Quando il conto finisce il pulsante diventa **Lavora senza limiti**{.ui}; premilo per accettare.
L'attesa serve perché tu non lo faccia per sbaglio.

![L'avviso sul lavorare senza limiti](../assets/pictures/bench-warning.png)

Dopo questo la scheda ha l'etichetta **Senza limiti (accettato)**{.ui}, la riga di stato in basso lo dice in ambra, e ogni
misura che fai in questo stato ha l'etichetta **Senza limiti**{.ui} nella lista delle misure. L'eccezione finisce quando imposti
tutti e tre i limiti, quando scegli un altro canale per il ruolo e quando lasci il progetto; la volta dopo devi accettarla di
nuovo.

## Leggere il monitor {#monitor}

La parte bassa di ogni scheda di ruolo è un monitor in tempo reale del suo canale.

- **imposta** è la tensione che NanoApp ha messo per ultima sul canale. **misurato** è quello che legge lo strumento. Ognuno
  mostra la sua unità. Un trattino vuol dire che non c'è ancora una lettura.
- La riga sotto dice dove si trova il canale: **in diretta** e l'ora dell'ultima lettura, **non connesso**, **va a** un valore
  mentre il canale si sta muovendo (con una stima del tempo), oppure **impostato a** un valore quando il canale è lontano da
  zero.
- L'intestazione dice in una riga se il banco è pronto, per esempio "Pronto · gate smu1·a, drain smu1·b · limiti impostati". Se
  no, dice **Non pronto** e perché: "gate non ha limiti", "smu1 non connesso", "nessun canale scelto" e così via.
- A destra della riga di stato in basso c'è l'elenco di ogni strumento in uso, con un punto: verde se connesso, ambra se c'è
  qualcosa da guardare, rosso se c'è un problema. Un ruolo lontano da zero compare lì, per esempio "gate a 2.000 V".

Puoi anche impostare un canale a mano. Scrivi una tensione in **Valore**{.ui} e premi <kbd>↵</kbd> o **Imposta**{.ui}. NanoApp
rispetta i limiti: un valore oltre la tensione massima viene rifiutato con **Oltre il limite di sicurezza**, e una variazione grande
viene fatta a passi. Mentre il canale si muove, **Imposta**{.ui} diventa **Ferma**{.ui} (oppure premi <kbd>Esc</kbd>); il canale
torna a zero. Il campo è grigio quando il canale non si può impostare (nessun canale scelto, strumento non connesso, nessun
limite); mettici sopra il puntatore per leggere il motivo.

## Un canale lasciato acceso {#kept}

Un esperimento può finire una sorgente in due modi: **Azzera**{.ui}, che la riporta a 0 V, oppure **Lascia acceso**{.ui}, che la lascia
dov'è (vedi [il modulo](experiments.md#roles-card)). Un canale lasciato acceso tiene la sua tensione e l'uscita accesa, così puoi guardare
il campione con il campo ancora applicato.

Il banco lo dice ovunque compaia il canale:

- sulla scheda dello strumento la riga dice **lasciato acceso a 0.500 V**, in ambra, con un pulsante **Azzera**{.ui};
- sulla scheda del ruolo lo stesso, nella riga del canale;
- la riga sotto il titolo e la riga di stato in basso nominano il canale, per esempio "Sources 1 a 0.500 V".

**Azzera**{.ui} riporta quel solo canale a 0 V, a passi non più grandi del **Salto massimo**{.ui}. **Tutte le uscite a 0 V**{.ui} lo fa per
ogni canale. Entrambi sono grigi durante una misura.

Un canale lasciato acceso appartiene alla prima misura che lo sceglie: quella misura parte dal valore lasciato, e la sua registrazione lo
dice. Ogni altra misura viene rifiutata finché non azzeri il canale; la scheda dell'esperimento dice, per esempio, "Sources 1
lasciato acceso a 0.500 V: azzerarlo dal banco". Una coda aspetta per lo stesso motivo. Finché non lo azzeri non puoi dare al ruolo un altro
canale.

## Tutte le uscite a 0 V {#zero}

**Tutte le uscite a 0 V**{.ui} (in alto a destra nel banco) riporta ogni canale a zero, a passi non più grandi del
**Salto massimo**{.ui}. Il pulsante mostra una stima del tempo mentre lavora. È grigio quando non c'è niente di connesso o mentre
una misura ha gli strumenti.

NanoApp lo fa anche da solo quando lasci un progetto. Se un canale è lontano da zero, il banco lo porta a zero prima di lasciare
gli strumenti, e un pannello lo dice (**Uscite a zero in corso…**{.ui}). Se un canale non si riesce a mettere in sicurezza, il
pannello lo dice e puoi scegliere **Resta**{.ui} per restare sul banco, **Riprova**{.ui} per riprovare oppure
**Esci comunque**{.ui}. Esci comunque lascia gli strumenti come sono, ciascuno con un ultimo tentativo di andare a zero. Fallo
solo dopo aver guardato gli strumenti.

Un canale lasciato acceso non è un problema per il banco, ma lo è per l'uscita. Se lasci il progetto mentre una misura lascia acceso un
canale, NanoApp chiede prima (**Uscire adesso?**{.ui}): dice quanti canali sono lasciati accesi e che uscendo vanno a zero. **Resta**{.ui} lascia
il progetto aperto e il canale lasciato acceso. **Esci**{.ui} lo porta a zero, come sopra, ed esce.

![Uscire da un progetto mentre un canale è lasciato acceso](../assets/pictures/leaving-kept.png)

Un avviso **NON in sicurezza** compare in ogni sezione del progetto finché un canale può essere ancora sotto tensione. Vedi
[Quando qualcosa va storto](problems.md#bench-problems).

Avanti: [scegli un esperimento](experiments.md).
