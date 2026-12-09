# Il banco di misura

!!! abstract "In breve"
    Gli **strumenti** sono del computer e valgono per tutti i progetti; i **ruoli** sono del progetto. A ogni ruolo
    richiesto da un esperimento (per esempio `gate` e `drain`) si assegnano un canale di uno strumento e i relativi
    limiti di sicurezza. L'esperimento parte quando tutti i suoi ruoli hanno un canale connesso e dei limiti.

```mermaid
flowchart LR
  subgraph PC["Questo PC · smu1"]
    a["canale a"]:::hw
    b["canale b"]:::hw
    c["canale c"]:::hw
  end
  subgraph PR["Questo progetto"]
    g["gate · max 25 V"]:::project
    d["drain · max 1 V"]:::project
  end
  a --> g
  b --> d
  classDef hw fill:#12926a26,stroke:#12926a
  classDef project fill:#2563eb1f,stroke:#2563eb
```

Il **Banco di misura**{.ui} ha due parti:

- **Strumenti · questo PC**: gli strumenti collegati al computer.
- **Ruoli · questo progetto**: quale canale svolge quale parte nel progetto, ciascuno con i suoi limiti. Un ruolo è il
  nome con cui un esperimento indica ciò che gli serve.

Sotto il titolo il banco indica il passo successivo, per esempio **Prossimo passo: aggiungere uno strumento.**; il grande
pulsante in alto a destra lo esegue. Su un banco vuoto i passi sono tre schede numerate (**Aggiungi uno strumento**{.ui},
**Scegli i canali**{.ui}, **Imposta limiti**{.ui}); in seguito tre pulsanti, **Strumenti**{.ui}, **Ruoli**{.ui} e
**Limiti di sicurezza**{.ui}, portano a ciascuna parte e mostrano una spunta quando è a posto.

![Un banco di misura pronto](../assets/pictures/bench.png)

## Provare con gli strumenti simulati {#simulated}

NanoApp include un **source meter simulato**, che risponde come uno strumento reale. I suoi canali: `a` e `b` sono gate e
drain di un transistor fittizio, `c` è un diodo. Tutto ciò che produce porta l'etichetta **Simulato**{.ui}.

All'inizio è spento. Si attiva con **Mostra gli strumenti simulati**{.ui} sul banco vuoto, oppure dalle
**Impostazioni**{.ui} (<kbd>Ctrl ,</kbd>), voce **Strumenti simulati**{.ui}, **Attivo**{.ui}. L'impostazione vale per tutto il
computer, non per un progetto, e riapre il banco: conviene farlo prima di ogni altra cosa. Vedi
[Impostazioni](settings.md#settings).

Se il banco non elenca ancora modelli, mancano dei plugin: il banco indica le cartelle in cui NanoApp cerca e
**Aggiorna**{.ui} ripete la ricerca. Vedi [Un plugin non compare](problems.md#plugin-problems).

## Aggiungere uno strumento {#add-instrument}

1. Premere **Aggiungi strumento**{.ui} (<kbd>Ctrl I</kbd>). Il pannello avvia subito la ricerca ed elenca ciò che trova sotto
   **Trovati**{.ui}. I source meter simulati vanno da `SIM::1` a `SIM::4`.
2. Selezionare uno strumento. Il pannello compila **Modello**{.ui}, **Indirizzo**{.ui} e un **Nome**{.ui} (`smu1` per il
   primo source meter).
3. Se serve, modificare il nome e premere **Aggiungi**{.ui} (<kbd>↵</kbd>).

![Il pannello Aggiungi strumento, qui alla seconda aggiunta: SIM::1 è già sul banco e il nome suggerito è smu2](../assets/pictures/bench-add.png)

Un nuovo strumento risulta **Non connesso**{.ui} finché non viene connesso: dal suo menu (**Connetti**{.ui}) oppure
scegliendo uno dei suoi canali per un ruolo (vedi [Assegnare i canali ai ruoli](#roles)). Il menu della scheda
(<kbd>↵</kbd> sulla scheda, o i tre puntini) ha anche **Disconnetti**{.ui}, **Rinomina…**{.ui}, **Cambia indirizzo…**{.ui} e
**Rimuovi da questo PC**{.ui}; rimuovere non cancella dati, e i progetti che usavano lo strumento chiederanno di nuovo un
canale. Finché una misura usa gli strumenti non si può cambiare nulla.

??? note "Dettagli: per indirizzo, e che cosa dice la scheda di uno strumento"
    Un modello che non sa cercare (strumenti GPIB e USB) lo segnala; si usa **Per indirizzo**{.ui}: scegliere il
    **Modello**{.ui}, scrivere l'**Indirizzo** come lo scrive lo standard dello strumento (per esempio `GPIB0::24::INSTR`),
    scrivere un **Nome**{.ui} e premere **Aggiungi**{.ui}. Il nome ammette lettere, cifre, - e _, al massimo 40; due
    strumenti non possono avere lo stesso nome né lo stesso indirizzo.

    | Dice | Significa |
    |---|---|
    | "Preparazione (solo la prima volta) · 0:12" | Si sta costruendo l'ambiente del plugin. |
    | **Connessione in corso**{.ui} | NanoApp lo sta aprendo. |
    | **Connesso**{.ui} | Risponde (punto verde). |
    | **Non connesso**{.ui} | In elenco, non aperto. |
    | **Non raggiungibile**{.ui} | Nessuna risposta all'indirizzo; segue il motivo. |
    | **Non risponde**{.ui} | C'era e ha smesso di rispondere. |

    Gli ultimi due aggiungono il pulsante **Riprova**{.ui}. Uno strumento già sul banco è segnato **già presente**{.ui} nel
    pannello; **Cerca di nuovo**{.ui} ripete la ricerca. Se un driver richiede software sul computer (per esempio NI-VISA), la
    scheda aggiunge una riga "Richiede NI-VISA: …" con il motivo e un link.

## Che cosa sono i canali di uno strumento {#channels}

I canali di un source meter fanno tutti la stessa cosa; quelli di un amplificatore lock-in no (uscita di riferimento, uscite
ausiliarie, ingressi). Ciò che un canale sa fare è il suo **tipo**: determina quali ruoli accettano il canale e di quali limiti
ha bisogno.

![Uno strumento con canali di tipi diversi, e i ruoli che li usano](../assets/pictures/bench-lockin-form.png)

Se il driver dichiara i tipi, ogni canale è una riga della scheda: nome, tipo (**Voltmetro**, **Sorgente DC**), ruolo che lo usa e
ciò che fa adesso. Senza tipi, come nel source meter simulato, i canali sono piccole etichette (`a`, `b`). Per scrivere i tipi vedi
[Un driver](../write/driver.md#channel-kinds).

## Assegnare i canali ai ruoli {#roles}

Ogni scheda sotto **Ruoli · questo progetto**{.ui} è un ruolo, con il suo tipo (per esempio SourceMeter) e chi lo richiede
("Usato da Curva di trasferimento"). La scheda esiste finché un esperimento ha bisogno del ruolo.

Si sceglie nell'elenco **Canale**{.ui} di ogni ruolo, che propone i canali del banco adatti al tipo del ruolo
(`smu1 · canale a · Simulato`). **Nessuno**{.ui} svuota il ruolo, e un esperimento che lo considera facoltativo parte senza.

Per la curva di trasferimento: `gate` su `smu1 · canale a`, `drain` su `smu1 · canale b`. Per la curva IV: `smu` sul
canale `c`, il diodo. Un canale serve un solo ruolo: se è preso da un altro ruolo, ne mostra il nome e i tasti freccia lo saltano.

Il canale di un ruolo non si cambia mentre l'uscita è lontana da zero o in movimento: prima la si porta a zero (vedi
[Tutte le uscite a 0 V](#zero)).

### Un ruolo che prende più canali {#list-roles}

Alcuni ruoli prendono un elenco di canali, o nessuno. Lo sweep lock-in ha un ruolo di sorgenti DC, "Sorgente DC · da 1
a 6" (almeno una, al massimo sei). Ogni canale dell'elenco ha i suoi limiti.

```mermaid
flowchart LR
  subgraph PC["Questo PC · lockin1"]
    x1["aux1"]:::hw
    x2["aux2"]:::hw
    x3["aux3"]:::hw
  end
  subgraph S["Ruolo · Sorgenti (da 1 a 6)"]
    m1["1 · aux1 · 5 V"]:::project
    m2["2 · aux2 · 2 V"]:::project
  end
  x1 --> m1
  x2 --> m2
  classDef hw fill:#12926a26,stroke:#12926a
  classDef project fill:#2563eb1f,stroke:#2563eb
```

![Un ruolo con una lista di canali: due sorgenti, ciascuna con i suoi limiti](../assets/pictures/bench-lists.png)

- **Aggiungere** dalla casella sotto le righe (**Aggiungi Sorgente DC**), che propone i canali liberi di quel tipo; **×** toglie un canale.
- **Spostare** con <kbd>Alt ↑</kbd> e <kbd>Alt ↓</kbd>. L'ordine è quello che vede l'esperimento.
- **Modifica limiti**{.ui} apre nella riga i [limiti](#limits) di quel canale, quindi una seconda sorgente può averli più bassi
  della prima.

??? note "Dettagli: messaggi dell'elenco"
    Un elenco pieno dice "Pieno: al massimo 6."; senza canali liberi la casella dice **Nessun canale libero.**{.ui}; se il ruolo
    ne richiede almeno uno, finché manca compare "Servono almeno 1." Ogni riga mostra i limiti su una riga ("5 V · 0.1 V ·
    0.05 s"). Niente di questo cambia mentre una misura usa gli strumenti.

## Impostare i limiti di sicurezza {#limits}

I limiti sono il massimo che NanoApp invia a un canale, qualunque cosa chieda l'esperimento; un esperimento che chiede di più
viene rifiutato. Sono conservati per progetto e **dipendono dal tipo del canale**. Una sorgente di tensione ne ha tre:

| Campo | Significato |
|---|---|
| **Tensione massima**{.ui} | Tensione più grande, positiva o negativa. |
| **Salto massimo**{.ui} | Variazione singola più ampia, maggiore di zero. Le variazioni maggiori si fanno a passi di questa ampiezza al massimo. |
| **Attesa tra i passi**{.ui} | Pausa tra due passi, in secondi, al massimo 60. |

Un ruolo che si limita a leggere (un voltmetro, un ingresso lock-in) non ne ha bisogno e non blocca mai un esperimento.

Scrivere i valori e premere **Conferma i limiti**{.ui}, che li invia tutti insieme; <kbd>↵</kbd> o l'uscita dal campo invia quel
campo da solo, <kbd>Esc</kbd> ripristina l'ultimo valore accettato. Un campo vuoto (trattino ambra) è un limite mancante: finché
ne manca uno la scheda ha l'etichetta **Senza limiti**{.ui} o **Limiti incompleti**{.ui} e gli esperimenti che richiedono il ruolo
non partono. A limiti completi l'etichetta è **Limiti impostati**{.ui}.

Valori adatti al source meter simulato e alla curva di trasferimento: `gate` 25 V, 1 V, 0.01 s; `drain` 1 V, 0.1 V, 0.01 s
(massimo, salto, attesa).

Un esperimento che chiede più di un limite termina **Fallita**{.ui} e l'errore indica il limite. La curva di trasferimento porta
il gate da -20 V a 20 V per impostazione predefinita: con una **Tensione massima**{.ui} del gate sotto 20 fallisce. Vedi
[Una misura è fallita](problems.md#stopped).

??? note "Dettagli: quando un limite viene rifiutato"
    La **Tensione massima**{.ui} non può scendere sotto il valore attuale del canale, e un limite non si può togliere finché il
    canale è lontano da zero. Durante una misura i limiti sono bloccati. La frase sotto il campo dice perché un valore è stato
    rifiutato:

    | Messaggio | Causa |
    |---|---|
    | Serve un numero. | Non è un numero. |
    | Maggiore di zero. | **Salto massimo**{.ui} uguale a zero. |
    | Al massimo 60 s. | **Attesa tra i passi**{.ui} troppo lunga. |
    | Sotto il valore attuale del canale (x). | **Tensione massima**{.ui} sotto l'uscita presente. |
    | Portare prima le uscite a zero. | Limite tolto con il canale lontano da zero. |
    | Attendere che il canale raggiunga il valore. | Il canale è in movimento. |

### Lavorare senza limiti {#no-limits}

**Lavora senza limiti…**{.ui} sulla scheda di un ruolo apre un avviso: NanoApp invierà al canale qualsiasi tensione richieda un
esperimento, in un solo passo. **Annulla**{.ui} e **Imposta limiti**{.ui} tornano indietro; un pulsante grigio conta alla
rovescia ("Disponibile tra 7 s") e poi diventa **Lavora senza limiti**{.ui}.

![L'avviso sul lavorare senza limiti](../assets/pictures/bench-warning.png)

La scheda risulta allora **Senza limiti (accettato)**{.ui}, la riga di stato lo mostra in ambra e ogni misura eseguita così è
contrassegnata **Senza limiti**{.ui} nell'elenco delle misure.

??? note "Dettagli: fin quando vale l'eccezione"
    Decade quando si impostano tutti i limiti, quando il ruolo cambia canale e quando si chiude il progetto; poi va accettata di
    nuovo.

## Leggere il monitor {#monitor}

La parte bassa di ogni scheda di ruolo monitora il canale: **imposta** è l'ultima tensione che NanoApp ha messo sul canale,
**misurato** ciò che legge lo strumento. L'intestazione dice se il banco è pronto ("Pronto · limiti impostati"); altrimenti
**Non pronto** e il primo motivo ("gate non ha limiti", "smu1 non connesso", "nessun canale scelto"). La riga di stato elenca gli
strumenti in uso: verde se connesso, ambra se c'è qualcosa da guardare, rosso se c'è un problema.

??? note "Dettagli: l'intestazione e altri motivi di Non pronto"
    Un canale lontano da zero viene per primo ("Pronto · gate a 2.000 V · limiti impostati"), un canale lasciato acceso è contato
    ("Pronto · 1 canale lasciato acceso · limiti impostati") e i ruoli accettati senza limiti compaiono come "senza limiti, accettato" o
    "gate senza limiti". La riga sotto **imposta** e **misurato** dice **in diretta**, **non connesso**, **va a** un valore o
    **impostato a** un valore. Altri motivi: "in pausa per una misura", "una misura è in corso", "uscite a zero in corso", "gate non è a zero", "2 strumenti non raggiungibili", "Sources richiede almeno 1".

Un canale si può anche impostare a mano: scrivere una tensione in **Valore**{.ui} e premere <kbd>↵</kbd> o **Imposta**{.ui}. I
limiti valgono: un valore oltre il massimo è rifiutato (**Oltre il limite di sicurezza**) e una variazione grande si fa a passi.
Mentre il canale si muove, **Ferma**{.ui} (o <kbd>Esc</kbd>) lo riporta a zero.

## Un canale lasciato acceso {#kept}

Un esperimento termina una sorgente in due modi: **Azzera**{.ui}, che la riporta a 0 V, oppure **Lascia acceso**{.ui}, che la
lascia dov'è con l'uscita accesa (vedi [il modulo](experiments.md#roles-card)), per osservare il campione con il campo
applicato.

La riga del canale dice **lasciato acceso a 0.500 V** in ambra, con un pulsante **Azzera**{.ui} che lo riporta a 0 V a passi non più
ampi del **Salto massimo**{.ui} (grigio durante una misura).

Un canale lasciato acceso appartiene alla prima misura che lo sceglie, che parte dal valore a cui era rimasto (la registrazione lo
riporta). Ogni altra misura viene rifiutata ("Sources 1 lasciato acceso a 0.500 V: azzerarlo dal banco"), e così una coda,
finché il canale non è azzerato. Nel frattempo il ruolo non può cambiare canale.

## Tutte le uscite a 0 V {#zero}

**Tutte le uscite a 0 V**{.ui} (in alto a destra) riporta a zero ogni canale che si può azzerare, a passi non più ampi del
**Salto massimo**{.ui}, con una stima del tempo. Un canale che può solo restare acceso, come il riferimento di un lock-in,
viene saltato.

Lasciare un progetto fa lo stesso (**Uscite a zero in corso…**{.ui}). Se un canale non si riesce a mettere in sicurezza, il
pannello "Alcune uscite non sono a zero" offre **Resta**{.ui}, **Riprova**{.ui} ed **Esci comunque**{.ui}, che rilascia gli
strumenti come sono dopo un ultimo tentativo di andare a zero. Prima conviene controllare gli strumenti. Uscire mentre una
misura lascia acceso un canale richiede prima conferma (**Uscire adesso?**{.ui}): **Esci**{.ui} azzera i canali lasciati accesi ed esce.

![Uscire da un progetto mentre un canale è lasciato acceso](../assets/pictures/leaving-kept.png)

Finché un canale può essere ancora sotto tensione, in ogni sezione del progetto compare l'avviso **NON in sicurezza**.
Vedi [Quando qualcosa va storto](problems.md#bench-problems).

Avanti: [scegliere un esperimento](experiments.md).
