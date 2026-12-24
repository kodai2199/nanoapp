# La misura lock-in

!!! abstract "In breve"
    **Misura lock-in** è un solo esperimento per tutto ciò che un lock-in fa in laboratorio: una combinazione qualsiasi di
    **sorgenti** (SINE OUT, AUX OUT, la frequenza di riferimento, canali Keithley) e di **letture** (X, Y, R e θ del lock-in,
    AUX IN, canali Keithley, un multimetro), come punto singolo, sweep lungo un asse o mappa su due. Si collega ciò che si ha,
    si imposta la misura e si preme **Avvia**{.ui}. Servono l’SR830 e, se si usano, il 34401A o un Keithley (si veda
    [Gli strumenti](instruments.md#sr830)).

L’esperimento di per sé non esegue reset né accende nulla: un canale che non si sceglie non viene toccato, e sensibilità,
riserva, accoppiamento e massa dell’SR830 restano come impostati sul suo pannello.

## Collegamenti {#wires}

La prima scheda, **Collegamenti**{.ui}, ha una riga per ogni tipo di canale che l’esperimento può usare. Ognuno è facoltativo,
e una misura richiede almeno una sorgente o una lettura. Alcuni prendono un canale (**Lock-in**, **SINE OUT**), altri un
elenco a cui si aggiunge (**AUX OUT**, fino a quattro; **Sorgenti Keithley**; **Misuratori Keithley**; **AUX IN**,
fino a quattro; **Multimetri**). Come si sceglie e si aggiunge un canale è in [Collegamenti](experiments.md#connections).

Ogni canale scelto porta con sé le sue impostazioni, in un riquadro suo con il titolo del canale. Un riquadro abbastanza stretto
da stare in metà scheda si affianca a un altro.

![I collegamenti della misura lock-in: la lettura del lock-in, due AUX OUT e un AUX IN, ciascuno con le sue impostazioni](../assets/pictures/run-lockin-wires.png)

- **Una sorgente** (SINE OUT, AUX OUT, una sorgente Keithley) ha **Usa come**: **Fisso** imposta un solo **Valore**{.ui};
  **Asse interno** la fa passare da **Inizio** a **Fine** in **Punti**{.ui}, ed è l’asse più veloce; **Asse esterno**
  fa un passo per ogni riga di una mappa. **Alla fine**{.ui} (dove il canale lo offre) dice se torna a 0 V o resta acceso.
  **Tempo di assestamento** è l’attesa dopo l’impostazione di questa sorgente, prima di ogni altra cosa; **Rapporto campione/sorgente** dice quanto toglie un partitore tra sorgente e campione (1 se è diretta), e la misura registra allora
  anche la tensione sul campione.
- **Il lock-in** ha **Nome della colonna** (se vuoto, il nome del canale), **Leggi** con le caselle **X**, **Y**, **R** e
  **θ** (almeno una spuntata; una grandezza senza spunta non ha colonna; X e Y si leggono nello stesso istante) e
  **Converti la lettura**.
- **Una sorgente Keithley** può anche leggere: **Leggi la corrente** e **Leggi la tensione**, ciascuna con il nome di una
  colonna. **Un misuratore Keithley** è un canale usato solo per misurare, con **Modo del misuratore**: voltmetro, amperometro o
  lettura così com’è (si veda [Source meter Keithley](keithley.md#meter)).
- **Un AUX IN** e **un multimetro** hanno un **Nome della colonna**; il multimetro ha anche **Misura**{.ui} (tensione DC o AC) con
  il suo **NPLC** o la sua **Banda AC**.

??? note "Dettagli: convertire una lettura"
    **Converti la lettura** trasforma una tensione nel segnale fisico. **Amplificatore di corrente SR570** richiede la
    **Sensibilità SR570** (A/V) e la **Polarità SR570** scritte sull’amplificatore; **Partitore o guadagno di tensione**
    richiede un **Moltiplicatore di guadagno**. NanoApp non controlla mai un SR570: si dice solo come è impostato. Il valore
    convertito va nella colonna e la lettura grezza accanto, in una colonna che finisce con `_raw`. Una lettura di corrente (una
    corrente Keithley, o il lock-in su un ingresso in corrente) non si converte, e una lettura AC non ha **Zero di tensione**
    né offset: quei campi non vengono offerti.

## Imposta la misura {#setup}

La seconda scheda ha tre titoli:

- **Sequenza**: **Punto singolo** (nessun asse), **Sweep 1D** (esattamente una sorgente su **Asse interno**) o
  **Mappa a serpentina** (una sull’asse interno e una sull’esterno; l’esterno fa un passo per ogni riga, l’interno va avanti e
  indietro a righe alterne). **Attesa prima delle letture** si conta dopo l’impostazione dell’ultima sorgente del punto.
- **Rilevazione**: **Ingresso del lock-in** (A, A − B, oppure I a 1 MΩ o 100 MΩ), **Costante di tempo** e **Pendenza del filtro**. Un ingresso in corrente legge sul connettore A, e X, Y e R sono allora in ampere mentre AUX IN resta in volt.
  La misura viene rifiutata se l’SR830 sceglie un ingresso diverso da quello chiesto.
- **Riferimento**: **Uso della frequenza** (**Fisso**, **Asse interno** o **Asse esterno**), poi **Frequenza**
  se è fissa, oppure **Inizio**, **Fine**, **Punti**{.ui} e **Tempo di assestamento** se fa da asse; e **Armonica**. La
  frequenza conta come una sorgente: può essere l’asse di uno sweep. Armonica × frequenza non può superare 102 kHz.
  Se dal pannello dell’SR830 si passa al riferimento esterno dopo aver impostato una frequenza, il valore
  lasciato acceso e la colonna della frequenza mostrano ancora quello impostato.

I campi del riferimento ci sono sempre. Senza un lock-in scelto non vengono usati, e **Cosa farà**{.ui} lo dice.

![La misura lock-in: Sequenza, Rilevazione e Riferimento, con la frequenza sull’asse interno](../assets/pictures/run-lockin-form.png)

Il modulo si controlla mentre si scrive, e ogni problema colora di rosso il suo campo con il motivo: uno sweep senza sorgente
sull’asse interno («Uno sweep 1D richiede una sorgente su Asse interno: impostala, o scegli Punto singolo.»), una sorgente
fatta variare tra due valori uguali, due letture con lo stesso nome di colonna, una conversione su una corrente, SINE OUT fuori
da 4 mV a 5 V. **Avvia**{.ui} resta spento finché tutto è a posto.

## Che cosa mostra la misura {#result}

Prima del primo punto il registro dice lo stato di ogni canale scelto e dei SINE OUT e dei quattro AUX OUT dell’SR830, e che cosa
l’SR830 riferisce dopo aver impostato il riferimento. Ogni punto è poi una riga. Contiene la frequenza, ogni sorgente come
chiesta e come riletta (la seconda colonna finisce con `_read`), la tensione sul campione se c’è un rapporto, e ogni lettura con il
suo nome: quelle del lock-in con il nome seguito da `_X`, `_Y`, `_R` e `_phase`, quelle di un Keithley con `_V` o `_I`. Una lettura
convertita ha anche la sua colonna `_raw`.

- Un **punto singolo** non ha grafico: le sue letture stanno nella riga delle letture.
- Uno **sweep 1D** disegna ogni lettura rispetto all’asse interno: X e Y insieme, poi R e θ, poi le altre.
- Una **mappa** disegna una mappa di R, X e θ (e di ogni altra lettura) sui due assi, riempiendola cella per cella.

Se l’SR830 segnala un sovraccarico (ingresso, filtro o uscita) il registro lo dice con il numero del punto, e la misura prosegue.
Alla fine una sorgente impostata su **Azzera**{.ui} torna a 0 V, come in ogni misura; il riferimento del lock-in resta all’ultima
frequenza. Si veda [Eseguire una misura](run.md).
