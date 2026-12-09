# Il primo avvio

NanoApp tiene il tuo lavoro su quattro livelli: un **utente**, un **progetto**, un **banco di misura** e le sue **misure**. I
primi due li crei ora. Il [banco di misura](bench.md) viene dopo.

La prima volta che avvii NanoApp la schermata si chiama **Benvenuto in NanoApp**{.ui}. Dice **Tre passi verso la tua prima misura.**
e li elenca: **Aggiungi un utente**{.ui}, **Crea un progetto**{.ui} e **Prepara il banco di misura**{.ui}.

![La schermata di benvenuto](../assets/pictures/start-empty.png)

## Scegliere o creare un utente {#user}

Un utente è chi sta misurando. Ogni utente ha i propri progetti e le proprie impostazioni, e le sue misure stanno in una cartella
tutta sua.

1. Premi **Nuovo utente**{.ui}, oppure premi <kbd>Ctrl U</kbd>.
2. Scrivi il tuo nome in **Nome**{.ui}. Il campo suggerisce "Per esempio Anna Rossi".
3. Premi **Crea**{.ui}, oppure premi <kbd>↵</kbd>.

NanoApp sceglie subito il nuovo utente e mostra i suoi progetti.

![La finestra Nuovo utente](../assets/pictures/new-user.png)

Un nome ha bisogno di almeno una lettera o una cifra. Se esiste già un utente con quel nome (le maiuscole non contano), NanoApp
te lo dice: scegli un altro nome.

NanoApp non sceglie un utente al posto tuo: quando ce n'è almeno uno, si apre su **Chi sta misurando?**{.ui}, con una scheda per
ogni utente. Quello usato per ultimo è selezionato e porta l'etichetta **Ultimo usato**{.ui}. Premi <kbd>↵</kbd>, premi
<kbd>Spazio</kbd> o fai clic su una scheda per scegliere quell'utente e vedere i suoi progetti; ti sposti tra le schede con le
frecce. Per aggiungere un'altra persona, premi la scheda **Nuovo utente**{.ui} oppure <kbd>Ctrl U</kbd>.

![Chi sta misurando](../assets/pictures/users.png)

Per tornare a questa schermata premi <kbd>Esc</kbd> sui progetti, premi **Cambia utente**{.ui} accanto a **Apri**{.ui}, oppure
scegli **Cambia utente**{.ui} nel cercatore (<kbd>Ctrl F</kbd>). L'utente che hai lasciato è di nuovo selezionato.

Dopo aver scelto un utente, e finché non sei dentro un progetto, la barra laterale elenca tutti gli utenti sotto
**Chi sta misurando?**{.ui}. Fai clic su un utente, oppure spostati su uno con <kbd>↑</kbd> <kbd>↓</kbd> e premi <kbd>↵</kbd>,
per vedere i suoi progetti: l'utente cambia subito. Per aggiungere un'altra persona, premi di nuovo **Nuovo utente**{.ui}.

Ogni utente della lista ha un menu (i tre puntini, oppure il clic destro). Offre **Mostra nel gestore file**{.ui} e
**Sposta nel cestino**{.ui}. La voce del cestino manda l'intera cartella dell'utente, misure comprese, nel cestino del tuo
sistema. NanoApp chiede prima conferma e ti dice quante misure contiene la cartella. Non cancella mai nulla in modo definitivo.

## Creare un progetto {#project}

Un progetto è una linea di lavoro. Contiene il suo banco di misura e tutte le misure che fai al suo interno, insieme in una
sola cartella. Creane uno per ogni studio, per esempio "Curve di trasferimento".

1. Premi **Nuovo progetto**{.ui}, oppure premi <kbd>Ctrl N</kbd>.
2. Scrivi un nome in **Nome**{.ui}.
3. Premi **Crea**{.ui}, oppure premi <kbd>↵</kbd>.

Il nuovo progetto compare come una scheda, con il numero di misure e la data dell'ultima. Crea non apre il progetto: seleziona
la nuova scheda. Premi <kbd>↵</kbd> o fai clic sulla scheda per aprirlo (vedi [Aprire un progetto](#open)). Un nome ha bisogno
di almeno una lettera o una cifra, non può contenere una barra o una barra rovesciata e non può ripetere il nome di un altro
progetto dello stesso utente.

![I progetti di un utente](../assets/pictures/start.png)

## Aprire un progetto {#open}

Fai clic sulla scheda di un progetto, oppure spostati su di essa con i tasti freccia e premi <kbd>↵</kbd>. La schermata mostra
la **Panoramica**{.ui} del progetto.

La Panoramica è il progetto stesso, non una quarta sezione. Sotto il nome del progetto una riga dice quante misure contiene e
quando è stata l'ultima. Seguono tre schede, **Banco di misura**{.ui}, **Esperimenti**{.ui} e **Misure**{.ui}, nell'ordine in cui
lavori, ognuna con il suo stato e la sua azione principale: **Apri il banco**{.ui}, **Usa questi valori**{.ui} o **Scegli un esperimento**{.ui},
**Apri le misure**{.ui}. Il pulsante in alto a destra fa il passo successivo, e lo fa anche <kbd>↵</kbd>: per esempio
**Apri Transfer curve** apre la pagina di quell'esperimento con i valori dell'ultima misura e il cursore su
**Avvia**{.ui}. Ti sposti tra le schede con <kbd>←</kbd> <kbd>→</kbd>.

![La Panoramica di un progetto](../assets/pictures/overview.png)

Un progetto senza misure mostra le stesse schede come una lista di passi: **Prepara il banco di misura**{.ui},
**Scegli un esperimento**{.ui} e **Le misure appaiono qui**{.ui}. Il passo da fare è acceso; gli altri aspettano.

![La Panoramica di un progetto nuovo](../assets/pictures/overview-new.png)

Le schede sono ordinate per data dell'ultima apertura, e l'ultima che hai usato porta l'etichetta **Ultimo aperto**{.ui}. Con
molti progetti, premi <kbd>F3</kbd> e scrivi in **Cerca un progetto**{.ui}: le schede che non corrispondono spariscono. Premi
<kbd>Esc</kbd> per togliere il filtro.

Il menu di un progetto (i tre puntini, oppure il clic destro) ha **Apri**{.ui}, **Rinomina…**{.ui} (<kbd>F2</kbd>),
**Mostra nel gestore file**{.ui} e **Sposta nel cestino**{.ui} (<kbd>Canc</kbd>). Puoi rinominare un progetto solo quando non è
aperto. Come un utente, anche un progetto va nel cestino del sistema e non sparisce per sempre.

Dentro un progetto la barra laterale mostra tre sezioni sotto **In questo progetto**{.ui}: **Banco di misura**{.ui} (<kbd>1</kbd>),
**Esperimenti**{.ui} (<kbd>2</kbd>) e **Misure**{.ui} (<kbd>3</kbd>). L'ultima riga della barra laterale torna indietro: dentro una
sezione dice **Panoramica**{.ui} e porta alla Panoramica; sulla Panoramica dice **Tutti i progetti**{.ui} e lascia il progetto.
<kbd>Esc</kbd> fa lo stesso un passo alla volta: dalla pagina di un esperimento alla lista degli esperimenti, e da una misura
aperta in Misure alla lista delle misure (poi toglie la selezione e il filtro); dal Banco di misura, dalla lista degli esperimenti e
dalla lista delle misure alla Panoramica; dalla Panoramica fuori dal progetto. Anche il percorso **Progetto: …** sopra il titolo
torna alla Panoramica. Se quando lasci il progetto uno strumento non è a zero volt, NanoApp lo porta prima a zero e ti fa
vedere che lo sta facendo; vedi [Tutte le uscite a 0 V](bench.md#zero).

Un progetto non deve per forza aprirsi sulla Panoramica. Fai clic destro su **Banco di misura**{.ui}, **Esperimenti**{.ui} o
**Misure**{.ui} nella barra laterale e scegli **Aprire questa sezione all'apertura di un progetto**{.ui}, oppure scegli
**Quando si apre un progetto**{.ui} in [Impostazioni](settings.md#general). Le scelte sono **Panoramica**{.ui},
**Banco di misura**{.ui}, **Esperimenti**{.ui}, **Misure**{.ui} e **La sezione lasciata**{.ui}. Ogni utente ha la sua scelta.

Se dimentichi come stanno insieme i pezzi, premi il pulsante **?** nella barra laterale (<kbd>F1</kbd>). **Aiuto**{.ui} li
spiega in cinque righe ed elenca i tasti della schermata in cui ti trovi. Il suo pulsante **Apri la guida**{.ui} apre questa
guida alla pagina di quella schermata.

Avanti: [prepara il banco di misura](bench.md).
