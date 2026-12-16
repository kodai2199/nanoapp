# Scrivere la guida

!!! abstract "In breve"
    La guida è scritta in Markdown, in `guide/en/` e `guide/it/`, e viene generata con Zensical. Le due lingue hanno le
    stesse pagine e, in ogni pagina, gli stessi id dei titoli. `uv run python scripts/guide.py check` verifica questo, i
    collegamenti, i nomi delle etichette dell’app e la regola offline, e va eseguito prima di ogni pull request.

## Generare la guida, vederla in anteprima, controllarla {#build}

Zensical è una dipendenza di sviluppo e viene installata da `uv sync`; l’app invece mostra le pagine già generate e
non ne ha bisogno.

```sh
uv run python scripts/guide.py build      # le due lingue in src/nanoapp/guide/ (--out DIR per un altro posto)
uv run python scripts/guide.py check      # costruisce in una cartella temporanea ed esegue ogni controllo; esce con 1 se c'è un problema
uv run python scripts/guide.py serve      # anteprima di una lingua mentre si scrive (--lang it)
uv run python scripts/guide.py pictures   # rifà le immagini (--only NOME ...)
```

Le pagine generate non vanno nel commit. `guide/zensical-en.toml` e `guide/zensical-it.toml` contengono le
impostazioni di ciascuna lingua, compreso il suo `nav`: una pagina nuova va aggiunta in entrambi, nella stessa
posizione. Ogni pagina ha lo stesso percorso nelle due lingue.

Le stesse regole sono presidiate anche da questi test:

```sh
uv run pytest -q tests/rules/test_guide.py tests/rules/test_retired_names.py
```

## Che cosa verifica il controllo {#checks}

- Le pagine sono le stesse nelle due lingue, compaiono nei due nav nello stesso ordine e nessuna resta fuori dal nav.
- Ogni titolo h2 e h3 ha un id esplicito, come in `## Impostare i limiti {#limits}`, e in ogni pagina gli id sono gli
  stessi nelle due lingue. Poiché gli id sono le destinazioni dei collegamenti che arrivano da altre pagine, se se ne
  rinomina uno vanno corretti tutti i collegamenti che vi puntano, in entrambe le lingue (`grep '#id' guide/`).
- I collegamenti funzionano: il file esiste e, se c’è un `#ancora`, esiste anche l’id.
- Niente viene caricato dalla rete. Solo un normale collegamento può portare fuori dalla guida, mentre script, stili,
  immagini e caratteri provengono dalla build stessa.
- Ogni etichetta marcata come testo dell’app esiste davvero tra i testi dell’app ([sezione seguente](#ui-names)).
- Non ricompare nessun nome ritirato: il controllo di `tests/rules/test_retired_names.py` cerca anche nella guida,
  confrontandola con il glossario di `specs/m6_words.html`. Se la parola di uno strumento coincide per caso con un
  nome ritirato, serve una voce in quel test che ne spieghi il motivo.

## Citare le parole dell’app {#ui-names}

Un’etichetta che l’app mostra si scrive `**Nome**{.ui}`. In una pagina inglese deve essere un testo sorgente di
`src/nanoapp/i18n/app_en.ts`, in una pagina italiana una traduzione finita di `app_it.ts`, in entrambi i casi senza i
mnemonici (`&`). Il grassetto senza `{.ui}` serve per tutto il resto. Le traduzioni non finite non sono accettate,
perché la guida non può citare un testo che l’app non ha.

I tasti si scrivono così: `<kbd>Ctrl F</kbd>`, `<kbd>Shift A</kbd>`, `<kbd>F3</kbd>`.

Quando la formulazione nel QML cambia, basta lanciare il controllo: indica tutte le pagine che citano ancora il vecchio
testo.

## Struttura di una pagina {#structure}

- Una pagina densa di contenuti si apre con un riquadro di sintesi (`!!! abstract "In breve"`, in inglese
  `"At a glance"`) di due-quattro righe, con il corpo rientrato di quattro spazi. Una pagina breve e semplice ne fa a
  meno.
- I dettagli esaustivi vanno in un blocco comprimibile, all’interno della sezione a cui si riferiscono:
  `??? note "Dettagli: <cosa>"` (`"Details: <what>"`). Lì trovano posto le tabelle degli stati, i messaggi esatti e i
  casi limite, così il testo principale resta scorrevole.
- I titoli indicano il compito: «Impostare i limiti di sicurezza», non «Limiti di sicurezza».
- Gli esempi di codice nelle pagine sui plugin non si ricopiano a mano: una riga come
  `--8<-- "plugins/fet-sweeps/fet_sweeps.py"` li preleva dai file del plugin, e così la pagina non può allontanarsi da
  codice che viene collaudato. Se il file o la sezione mancano, la build fallisce.

## Immagini {#pictures}

Le immagini sono viste dell’app disegnate offscreen, una per ciascuno schema di colori e per ciascuna lingua.
`guide/pictures.toml` associa ogni nome di immagine a una vista dello strumento che le produce
(`python -m tools.shots`), e `scripts/guide.py pictures` le rigenera in `guide/assets/pictures/<lingua>/`.

Una pagina usa soltanto i nomi elencati in `pictures.toml`, con un percorso relativo che è lo stesso in qualunque
lingua:

```text
![Gli strumenti con due canali](../assets/pictures/instruments.png)
```

Da `index.md` il percorso parte da `assets/`. Il testo alternativo descrive che cosa mostra l’immagine. Quando cambia
la schermata ritratta in un’immagine, l’immagine va rigenerata: se il suo testo non corrisponde più all’app, è un
difetto.

## Diagrammi {#diagrams}

I diagrammi Mermaid vengono disegnati da una copia della libreria inclusa nella guida, quindi funzionano anche offline.
Conviene usarne uno ogni volta che una relazione tra le cose è difficile da spiegare a parole.

- Contenimento («che cosa appartiene a che cosa»): riquadri `subgraph` annidati in un `flowchart TB`. Non si scrivono
  righe `direction`, così i riquadri dentro un subgraph si dispongono in fila. Per avere due file una sopra l’altra si
  collegano i subgraph con un legame invisibile: `shared ~~~ U`.
- Flussi: `flowchart LR`, oppure `TB` se il diagramma è alto e stretto. Al massimo sei riquadri in orizzontale,
  etichette da una a tre parole e nessuna freccia che ne incrocia un’altra. I dettagli vanno nelle frasi sotto il
  diagramma.
- Il colore si usa solo quando ha un significato, cioè per mostrare che cosa va insieme o per far risaltare una
  differenza. Se tutti i riquadri sono dello stesso tipo, il diagramma resta senza colori. Si aggiunge `:::classe` ai
  nodi e si incollano soltanto le righe `classDef` effettivamente usate:

```text
classDef hw fill:#12926a26,stroke:#12926a
classDef plugin fill:#8b3fd926,stroke:#8b3fd9
classDef project fill:#2563eb1f,stroke:#2563eb
classDef made fill:#2563eb,stroke:#2563eb,color:#ffffff,font-weight:600
classDef queue fill:#d9770626,stroke:#c27a0e
```

| Classe | Significato |
|---|---|
| `hw` | strumenti e canali |
| `plugin` | plugin, esperimenti, analisi, driver |
| `project` | strumenti, ruoli, parametri, progetti, utenti |
| `made` | una misura, cioè il risultato prodotto |
| `queue` | coda, serie, punti di attesa |

Un nodo che non rientra in nessuna classe resta senza classe. Le due lingue hanno lo stesso diagramma, ciascuna con le
etichette nella propria lingua.

## Tono {#tone}

Chi legge è un fisico o comunque lavora in laboratorio: un collega, alla pari. La prosa è diretta, concisa e parte da
ciò che c’è da fare.

- Spiegare per gradi: prima l’idea, poi i passi, infine i dettagli. Un’idea per paragrafo.
- I passi sono comandi (nelle pagine italiane all’infinito, come spiegato in [Registro italiano](#italian)), mentre le
  descrizioni sono al presente indicativo. Nelle pagine inglesi il «you» compare solo dove è inevitabile.
- Niente accompagnamento del lettore: nessun «si deve», nessuna rassicurazione («è normale», «nessun problema»). Gli
  avvertimenti si danno una volta sola, e non si spiega l’interfaccia ovvia, come dove si trova un campo o il fatto che
  un clic salva.
- Niente formule meccaniche: «X è il posto dove...», «Questo fa cinque cose».
- Tagliare: restano tutti i fatti che servono a chi usa l’app, il resto si elimina.

## Registro italiano {#italian}

Le pagine italiane nascono in italiano, non sono traduzioni dell’inglese.

- Registro impersonale e mai la seconda persona: niente tu, ti, tuo, «premi», «scegli», «puoi».
- I passi vanno all’infinito (`Premere **Conferma i limiti**{.ui}`, «Selezionare il canale»), mentre le descrizioni
  usano il «si» impersonale («Si apre un avviso») o la terza persona («Gli strumenti indicano il passo successivo»).
- Il registro è quello di un laboratorio di fisica italiano, senza calchi («linea di lavoro», «fare un passo», «il
  posto dove...», «contro» per «versus»). Restano in inglese le parole che nei laboratori si usano così: source meter,
  lock-in, sweep, gate, drain.
- Le etichette si citano esattamente come compaiono in `app_it.ts`, anche quando sono un comando alla seconda persona.
  Se un’etichetta suona male, si corregge prima nell’app e poi nella guida.
