# Esperimenti

Un esperimento è un tipo di misura, per esempio una curva di trasferimento. Gli esperimenti arrivano nei plugin; NanoApp elenca
quelli che trova. Ognuno ha un modulo di valori e un grafico.

NanoApp include due esperimenti, la curva di trasferimento e la curva IV, e un modello di strumento, il source meter simulato.
Sono plugin che stanno nella cartella `plugins` di NanoApp stesso, la prima voce sotto **I plugin si cercano in**{.ui} in fondo
alla schermata Esperimenti. I plugin che aggiungi tu vanno nella cartella `plugins` della tua cartella delle impostazioni, la
seconda voce. NanoApp elenca solo le cartelle che esistono.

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

Sotto il modulo, **Dettagli (facoltativi)**{.ui} ti lascia dare un nome alla misura; vedi [Una misura](run.md#details).

Avanti: [fai una misura](run.md).
