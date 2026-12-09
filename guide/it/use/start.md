# Il primo avvio

NanoApp tiene il lavoro su quattro livelli: un **utente**, un **progetto**, il **banco di misura** del progetto e le sue **misure**.
Per una prima misura servono i primi due, poi il [banco di misura](bench.md).

Al primo avvio si apre **Benvenuto in NanoApp**{.ui}. **Tre passi verso la prima misura.** li elenca: **Aggiungi un utente**{.ui},
**Crea un progetto**{.ui} e **Prepara il banco di misura**{.ui}.

![La schermata di benvenuto](../assets/pictures/start-empty.png)

## Indicare chi sta misurando {#user}

Ogni utente ha i propri progetti e le proprie impostazioni, e le sue misure stanno in una cartella a parte.

1. Premere **Nuovo utente**{.ui} (<kbd>Ctrl U</kbd>).
2. Scrivere un nome in **Nome**{.ui}: serve almeno una lettera o una cifra, e non può ripetere quello di un altro utente (le maiuscole non contano).
3. Premere **Crea**{.ui} (<kbd>↵</kbd>).

Il nuovo utente è scelto subito e si aprono i suoi progetti.

![La finestra Nuovo utente](../assets/pictures/new-user.png)

Con almeno un utente, NanoApp parte da **Chi sta misurando?**{.ui}, con una scheda per utente. L'ultimo usato è selezionato e
porta l'etichetta **Ultimo usato**{.ui}. <kbd>↵</kbd>, <kbd>Spazio</kbd> o un clic scelgono una scheda; le frecce spostano tra le schede.

![Chi sta misurando](../assets/pictures/users.png)

Per cambiare utente: <kbd>Esc</kbd> sui progetti, **Cambia utente**{.ui} accanto a **Apri**{.ui}, oppure la stessa voce nel
cercatore (<kbd>Ctrl F</kbd>). Fuori da un progetto la barra laterale elenca anche tutti gli utenti sotto **Chi sta misurando?**{.ui}:
un clic su uno, oppure <kbd>↑</kbd> <kbd>↓</kbd> e <kbd>↵</kbd>.

Il menu di un utente (tre puntini, o clic destro) ha **Mostra nel gestore file**{.ui} e **Sposta nel cestino**{.ui}. Il cestino
porta nel cestino del sistema l'intera cartella, misure comprese, dopo aver chiesto conferma e detto quante misure contiene.
NanoApp non cancella mai nulla in modo definitivo.

## Creare un progetto {#project}

Un progetto è un filone di lavoro: il suo banco di misura e tutte le misure fatte al suo interno, in una sola cartella. Se ne crea
uno per studio, per esempio "Curve di trasferimento".

1. Premere **Nuovo progetto**{.ui} (<kbd>Ctrl N</kbd>).
2. Scrivere un nome in **Nome**{.ui}: serve almeno una lettera o una cifra, niente barra né barra rovesciata, e non può ripetere quello di un altro progetto dello stesso utente.
3. Premere **Crea**{.ui} (<kbd>↵</kbd>).

Il progetto compare come scheda, con il numero di misure e la data dell'ultima. **Crea**{.ui} seleziona la scheda senza aprirla.

![I progetti di un utente](../assets/pictures/start.png)

## Aprire il progetto {#open}

Un clic sulla scheda, oppure i tasti freccia e <kbd>↵</kbd>. Il progetto si apre sulla **Panoramica**{.ui}.

La Panoramica è il progetto stesso, non una quarta sezione. Una riga sotto il nome dà il numero di misure e la data dell'ultima.
Seguono tre schede, **Banco di misura**{.ui}, **Esperimenti**{.ui} e **Misure**{.ui}, nell'ordine di lavoro, ciascuna con il proprio
stato e l'azione principale: **Apri il banco**{.ui}, **Usa questi valori**{.ui} o **Scegli un esperimento**{.ui}, **Apri le misure**{.ui}.
Il pulsante in alto a destra esegue il passo successivo, come <kbd>↵</kbd>: **Apri Transfer curve**, per esempio, apre quell'esperimento
con i valori dell'ultima misura e il cursore su **Avvia**{.ui}. <kbd>←</kbd> <kbd>→</kbd> spostano tra le schede.

![La Panoramica di un progetto](../assets/pictures/overview.png)

Un progetto senza misure mostra le stesse schede come lista di controllo: **Prepara il banco di misura**{.ui},
**Scegli un esperimento**{.ui} e **Le misure appaiono qui**{.ui}. Il passo da fare è acceso, gli altri aspettano.

![La Panoramica di un progetto nuovo](../assets/pictures/overview-new.png)

Le schede sono ordinate per ultima apertura e l'ultima usata porta **Ultimo aperto**{.ui}. Con molti progetti, <kbd>F3</kbd> li filtra
per nome in **Cerca un progetto**{.ui}; <kbd>Esc</kbd> toglie il filtro.

??? note "Dettagli: il menu del progetto, la barra laterale e dove si apre un progetto"
    Il menu di un progetto (tre puntini, o clic destro) ha **Apri**{.ui}, **Rinomina…**{.ui} (<kbd>F2</kbd>),
    **Mostra nel gestore file**{.ui} e **Sposta nel cestino**{.ui} (<kbd>Canc</kbd>). Rinominare è possibile solo a progetto chiuso.
    Un progetto va nel cestino del sistema, come un utente.

    Dentro un progetto la barra laterale ha **Banco di misura**{.ui} (<kbd>1</kbd>), **Esperimenti**{.ui} (<kbd>2</kbd>) e
    **Misure**{.ui} (<kbd>3</kbd>) sotto **In questo progetto**{.ui}. L'ultima riga torna indietro: **Panoramica**{.ui} da una
    sezione, **Tutti i progetti**{.ui} dalla Panoramica. <kbd>Esc</kbd> fa lo stesso un passo alla volta (la sequenza è in
    [Tasti](keys.md#by-screen)). Se alla chiusura del progetto uno strumento non è a zero volt, NanoApp lo porta prima a zero;
    vedi [Tutte le uscite a 0 V](bench.md#zero).

    Il progetto si apre sulla Panoramica. Per cambiare, clic destro su **Banco di misura**{.ui}, **Esperimenti**{.ui} o
    **Misure**{.ui} nella barra laterale e **Aprire questa sezione all'apertura di un progetto**{.ui}, oppure 
    **Quando si apre un progetto**{.ui} in [Impostazioni](settings.md#general): **Panoramica**{.ui}, **Banco di misura**{.ui}, **Esperimenti**{.ui},
    **Misure**{.ui} o **La sezione lasciata**{.ui}. La scelta è per utente.

## Misurare senza strumenti {#simulated}

Senza hardware, il banco di misura può aggiungere un source meter simulato, e con questo funziona tutto il percorso dal banco al
grafico. La pagina del banco spiega come attivarlo ([strumenti simulati](bench.md#simulated)). Dove sono conservati i dati: [Cartella dei dati](settings.md#data-folder).

Il pulsante **?** nella barra laterale (<kbd>F1</kbd>) apre **Aiuto**{.ui}: i tasti della schermata corrente e **Apri la guida**{.ui}
per la sua pagina.

Avanti: [preparare il banco di misura](bench.md).
