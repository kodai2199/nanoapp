# Primi passi

In NanoApp il lavoro è organizzato su tre livelli: l’**utente**, il **progetto** e le sue **misure**. Gli [strumenti](instruments.md)
appartengono invece al computer e servono per tutti. Per una prima misura bisogna quindi avere un utente, un progetto e uno strumento.

Al primo avvio si apre la schermata **Benvenuto in NanoApp**{.ui}, che sotto **Tre passi verso la prima misura.** elenca proprio
questi passaggi: **Aggiungi un utente**{.ui}, **Crea un progetto**{.ui} e **Prepara gli strumenti**{.ui}.

![La schermata di benvenuto](../assets/pictures/start-empty.png)

## Indicare chi sta misurando {#user}

Ogni utente ha i propri progetti e le proprie impostazioni, e le misure di ciascuno sono conservate in una cartella a parte.

1. Premere **Nuovo utente**{.ui} (<kbd>Ctrl U</kbd>).
2. Scrivere il nome in **Nome**{.ui}. Deve contenere almeno una lettera o una cifra e non può coincidere con quello di un altro
   utente, senza distinzione tra maiuscole e minuscole.
3. Premere **Crea**{.ui} (<kbd>↵</kbd>).

Il nuovo utente viene selezionato subito e si apre l’elenco dei suoi progetti.

![La finestra Nuovo utente](../assets/pictures/new-user.png)

Quando esiste almeno un utente, NanoApp si apre su **Chi sta misurando?**{.ui}, dove ogni utente ha una scheda. Quello usato per
ultimo è già selezionato e porta l’etichetta **Ultimo usato**{.ui}. Per scegliere una scheda basta un clic, <kbd>↵</kbd> o
<kbd>Spazio</kbd>, mentre con le frecce ci si sposta da una scheda all’altra.

![La scelta dell’utente](../assets/pictures/users.png)

Per cambiare utente si può premere <kbd>Esc</kbd> dall’elenco dei progetti, usare **Cambia utente**{.ui} accanto ad
**Apri**{.ui} oppure cercare lo stesso comando nel campo di ricerca (<kbd>Ctrl F</kbd>). Quando non c’è un progetto aperto,
inoltre, la barra laterale elenca tutti gli utenti sotto **Chi sta misurando?**{.ui}: se ne sceglie uno con un clic, oppure
spostandosi con <kbd>↑</kbd> <kbd>↓</kbd> e premendo <kbd>↵</kbd>.

Il menu di un utente (i tre puntini, oppure il clic destro) contiene **Mostra nel gestore file**{.ui} e
**Sposta nel cestino**{.ui}. Quest’ultimo sposta nel cestino del sistema l’intera cartella dell’utente, misure comprese, ma prima chiede
conferma e indica quante misure contiene. NanoApp non cancella mai nulla in modo definitivo.

## Creare un progetto {#project}

Un progetto raccoglie un filone di lavoro: in un’unica cartella stanno gli strumenti e tutte le misure fatte nel progetto.
Conviene quindi crearne uno per ogni studio, ad esempio "Curve di trasferimento".

1. Premere **Nuovo progetto**{.ui} (<kbd>Ctrl N</kbd>).
2. Scrivere il nome in **Nome**{.ui}. Deve contenere almeno una lettera o una cifra, non può contenere barre (`/` o `\`) e non
   può coincidere con quello di un altro progetto dello stesso utente.
3. Premere **Crea**{.ui} (<kbd>↵</kbd>).

Il progetto compare come scheda, con il numero di misure e la data dell’ultima. **Crea**{.ui} seleziona la scheda, ma non apre
il progetto.

![I progetti di un utente](../assets/pictures/start.png)

## Aprire il progetto {#open}

Per aprire un progetto si fa clic sulla sua scheda, oppure la si raggiunge con le frecce e si preme <kbd>↵</kbd>. Il progetto si
apre sulla **Panoramica**{.ui}.

La Panoramica non è una quarta sezione, ma il progetto stesso. Sotto il nome, una riga riporta il numero di misure e quando è
stata fatta l’ultima. Seguono tre schede, nell’ordine in cui si lavora: **Strumenti**{.ui}, **Esperimenti**{.ui} e
**Misure**{.ui}. Ciascuna ne mostra lo stato e offre l’azione principale, cioè **Apri gli strumenti**{.ui},
**Riusa i parametri**{.ui} o **Scegli un esperimento**{.ui}, e **Apri le misure**{.ui}. Il pulsante in alto a destra, come pure
<kbd>↵</kbd>, esegue il passo successivo: **Apri Curva di trasferimento**, ad esempio, apre quell’esperimento con i parametri
dell’ultima misura e il cursore già su **Avvia**{.ui}. Con <kbd>←</kbd> <kbd>→</kbd> ci si sposta tra le schede. Ogni scheda è un breve riassunto: **Strumenti**{.ui} dice quanti strumenti sono collegati e quanti canali hanno, **Esperimenti**{.ui} nomina l’ultimo esperimento con il suo stato ed elenca gli ultimi tre, ciascuno con il giorno dell’ultima misura, e **Misure**{.ui} elenca le ultime tre misure. Strumenti, canali e parametri si vedono nelle rispettive sezioni.

![La Panoramica di un progetto](../assets/pictures/overview.png)

In un progetto ancora senza misure le stesse schede diventano una lista di cose da fare: **Prepara gli strumenti**{.ui},
**Scegli un esperimento**{.ui} e **Le misure appaiono qui**{.ui}. Il passo da fare è evidenziato, mentre gli altri restano in
attesa.

![La Panoramica di un progetto nuovo](../assets/pictures/overview-new.png)

Le schede dei progetti sono ordinate in base all’ultima apertura, e quella aperta per ultima porta l’etichetta
**Ultimo aperto**{.ui}. Quando i progetti sono molti, con <kbd>F3</kbd> li si filtra per nome in **Cerca un progetto**{.ui};
<kbd>Esc</kbd> toglie il filtro.

??? note "Dettagli: menu del progetto, barra laterale e sezione di apertura"
    Il menu di un progetto (i tre puntini, oppure il clic destro) contiene **Apri**{.ui}, **Rinomina…**{.ui} (<kbd>F2</kbd>),
    **Mostra nel gestore file**{.ui} e **Sposta nel cestino**{.ui} (<kbd>Canc</kbd>). Un progetto si può rinominare solo quando
    è chiuso e, come un utente, finisce nel cestino del sistema.

    Dentro un progetto, la barra laterale mostra sotto **In questo progetto**{.ui} i tre passi numerati **Strumenti**{.ui}
    (<kbd>1</kbd>), **Esperimenti**{.ui} (<kbd>2</kbd>) e **Misure**{.ui} (<kbd>3</kbd>) (si veda [La finestra e i suoi passi](#window)). L’ultima riga serve a tornare
    indietro: da una sezione porta alla **Panoramica**{.ui}, dalla Panoramica a **Tutti i progetti**{.ui}. <kbd>Esc</kbd> fa lo
    stesso, un passo alla volta (la sequenza completa è in [Tasti](keys.md#by-screen)). Se, quando si chiude il progetto, uno
    strumento non è a zero volt, NanoApp lo porta prima a zero, come descritto in [Tutte le uscite a 0 V](instruments.md#zero).

    Normalmente un progetto si apre sulla Panoramica. Per cambiare, si fa clic destro su **Strumenti**{.ui},
    **Esperimenti**{.ui} o **Misure**{.ui} nella barra laterale e si sceglie
    **Aprire questa sezione all'apertura di un progetto**{.ui}; in alternativa si imposta
    **Quando si apre un progetto**{.ui} nelle [Impostazioni](settings.md#general) su **Panoramica**{.ui},
    **Strumenti**{.ui}, **Esperimenti**{.ui}, **Misure**{.ui} o **La sezione lasciata**{.ui}. La scelta vale per il
    singolo utente.

## La finestra e i suoi passi {#window}

All’apertura dell’app il logo compare nella finestra principale stessa, mai in una seconda, mentre NanoApp carica le impostazioni, i plugin
e le schermate; il logo occupato (il segno animato che sostituisce i semplici indicatori di attesa) gira accanto, e poi le schermate compaiono
nella finestra già pronte. Il testo di questa prima vista non cambia mai.

Dentro un progetto la barra laterale mostra i tre passi del lavoro, **numerati**, ciascuno con una riga che ne dice lo scopo:

| Passo | Scopo |
|---|---|
| **1 Strumenti** | Cosa è collegato |
| **2 Esperimenti** | Imposta e misura |
| **3 Misure** | Risultati e note |

Sotto i 1100 px circa la barra laterale si riduce alle tre icone (il nome compare fermando il puntatore). Ogni pagina si legge dall’alto in basso, nell’ordine del
lavoro, e tiene il suo stato nella riga del titolo, sempre nello stesso posto: i segnali accanto al titolo della pagina e i pulsanti
principali a destra.

Finché la [coda delle misure](run.md#queue-where) contiene qualcosa, una riga sotto i tre passi lo dice («Coda misure · 2 di 5»), e la stessa
lista si apre da un segnale nella riga del titolo. Un clic su uno dei due apre la lista.

La finestra è progettata e provata in tre dimensioni: 1024 × 768 (la più piccola possibile), 1280 × 800 e 2560 × 1440. Il testo
mantiene la sua dimensione; lo spazio in più va al grafico.

## Misurare senza strumenti {#simulated}

Anche senza strumenti a disposizione si può provare tutto il percorso, dagli strumenti fino al grafico, aggiungendo agli strumenti
un source meter simulato. Come attivare gli strumenti simulati è spiegato in [Provare con gli strumenti simulati](instruments.md#simulated),
mentre [Cartella dei dati](settings.md#data-folder) indica dove viene conservato il lavoro.

Il pulsante **?** nella barra laterale (<kbd>F1</kbd>) apre **Aiuto**{.ui}, che elenca i tasti della schermata corrente e, con
**Apri la guida**{.ui}, porta alla pagina di questa guida che la descrive.

Il passo successivo è [preparare gli strumenti](instruments.md).
