# Scrivere la guida

!!! abstract "In breve"
    La guida è Markdown sotto `guide/en/` e `guide/it/`, costruita con Zensical. Le due lingue hanno le stesse pagine e
    gli stessi id dei titoli. `uv run python scripts/guide.py check` lo verifica, insieme a collegamenti, nomi delle
    etichette dell'app e regola offline; eseguirlo prima di ogni pull request.

## Costruire, vedere in anteprima, controllare {#build}

Zensical è una dipendenza di sviluppo: `uv sync` la installa. L'app mostra le pagine già costruite e non la richiede.

```sh
uv run python scripts/guide.py build      # le due lingue in src/nanoapp/guide/ (--out DIR per un altro posto)
uv run python scripts/guide.py check      # costruisce in una cartella temporanea ed esegue ogni controllo; esce con 1 se c'è un problema
uv run python scripts/guide.py serve      # anteprima di una lingua mentre si scrive (--lang it)
uv run python scripts/guide.py pictures   # rifà le immagini (--only NOME ...)
```

Il risultato della costruzione non è nel repository. `guide/zensical-en.toml` e `guide/zensical-it.toml` contengono le
impostazioni di ciascuna lingua e il suo `nav`; una pagina nuova va in entrambi, nello stesso punto. Le pagine hanno lo
stesso percorso nelle due lingue.

I test che presidiano le stesse regole:

```sh
uv run pytest -q tests/test_guide.py tests/test_retired_names.py
```

## Che cosa impone il controllo {#checks}

- Le stesse pagine nelle due lingue, elencate nei due nav nello stesso ordine, e nessuna pagina fuori dal nav.
- Ogni titolo h2 e h3 ha un id esplicito, `## Impostare i limiti {#limits}`, e le due lingue hanno gli stessi id in ogni
  pagina. Gli id sono la destinazione dei collegamenti da altre pagine: rinominarne uno significa correggere ogni
  collegamento che lo cita, in entrambe le lingue (`grep '#id' guide/`).
- I collegamenti si risolvono: il file esiste e, con un `#ancora`, esiste l'id.
- Nulla si carica dalla rete. Solo un normale collegamento può uscire dal sito; script, stili, immagini e caratteri
  vengono dalla costruzione stessa.
- Ogni etichetta marcata come dell'app è un testo dell'app ([sezione seguente](#ui-names)).
- Nessun nome ritirato ritorna: `tests/test_retired_names.py` cerca anche nella guida, secondo il glossario di
  `specs/m6_words.html`. Una parola di uno strumento che coincide per caso richiede una voce in quel test, con il
  motivo.

## Citare le parole dell'app {#ui-names}

Un'etichetta mostrata dall'app si scrive `**Nome**{.ui}`. Deve essere un testo sorgente di
`src/nanoapp/i18n/app_en.ts` in una pagina inglese, e una traduzione finita di `app_it.ts` in una pagina italiana,
senza i mnemonici (`&`). Il grassetto senza `{.ui}` è per tutto il resto. Una traduzione non finita non è accettata: la
guida non può citare un testo che l'app non ha.

I tasti si scrivono `<kbd>Ctrl F</kbd>`, `<kbd>Shift A</kbd>`, `<kbd>F3</kbd>`.

Quando cambia la formulazione nel QML, il controllo indica ogni pagina che cita il vecchio testo.

## Struttura di una pagina {#structure}

- Una pagina con molto da assimilare si apre con un riquadro di sintesi (`!!! abstract "In breve"`, in inglese
  `"At a glance"`), da due a quattro righe, corpo rientrato di quattro spazi. Una pagina breve e semplice ne fa a meno.
- I dettagli esaustivi vanno in un blocco comprimibile dentro la sezione a cui appartengono:
  `??? note "Dettagli: <cosa>"` (`"Details: <what>"`). Tabelle di stati, messaggi esatti e casi limite stanno lì; il
  testo principale resta scorrevole.
- I titoli dicono il compito: «Impostare i limiti di sicurezza», non «Limiti di sicurezza».
- Gli esempi di codice nelle pagine sui plugin non si digitano: una riga del tipo `--8<-- "plugins/iv-curve/iv_curve.py"`
  li prende dai file del plugin, così la pagina non si discosta da codice che viene provato. Un file o una sezione
  mancante fa fallire la costruzione.

## Immagini {#pictures}

Le immagini sono viste dell'app disegnate offscreen, una per schema di colori e per lingua. `guide/pictures.toml`
associa ogni nome di immagine a una vista dello strumento delle immagini (`python -m nanoapp.shots`);
`scripts/guide.py pictures` le rifà in `guide/assets/pictures/<lingua>/`.

Una pagina usa solo i nomi elencati in `pictures.toml`, con percorso relativo, qualunque sia la lingua:

```text
![Il banco con due canali](../assets/pictures/bench.png)
```

Da `index.md` il percorso parte da `assets/`. Il testo alternativo dice che cosa mostra l'immagine. Dopo una modifica
della schermata che un'immagine mostra, rifarla: un'immagine il cui testo non corrisponde più all'app è un difetto.

## Diagrammi {#diagrams}

I diagrammi Mermaid sono disegnati da una copia della libreria contenuta nella guida, quindi funzionano offline. Se ne
usa uno dove una relazione tra cose è difficile da dire a parole.

- Contenimento («che cosa appartiene a che cosa»): riquadri `subgraph` annidati in un `flowchart TB`. Niente righe
  `direction`; i riquadri dentro un subgraph si dispongono allora in fila. Per impilare due file si collegano i
  subgraph con un legame invisibile: `shared ~~~ U`.
- Flussi: `flowchart LR`, o `TB` se alto e stretto. Al massimo sei riquadri in fila, etichette di una-tre parole, nessuna
  freccia che si incrocia. Il dettaglio sta nelle frasi sotto il diagramma.
- Il colore solo quando significa qualcosa: per mostrare ciò che sta insieme o per rendere visibile una differenza. Un
  diagramma i cui riquadri sono tutti dello stesso tipo resta senza colore. Si aggiunge `:::classe` ai nodi e si
  incollano solo le righe `classDef` usate:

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
| `project` | banco, ruoli, valori, progetti, utenti |
| `made` | una misura, ciò che viene prodotto |
| `queue` | coda, serie, attese |

Un nodo che non rientra in nessuna classe resta senza classe. La pagina inglese ha lo stesso diagramma con le
etichette inglesi.

## Tono {#tone}

I lettori sono fisici e utenti di laboratorio: pari. Prosa diretta, concisa, orientata al compito.

- Spiegare per gradi: l'idea, poi i passi, poi il dettaglio. Un'idea per paragrafo.
- Niente accompagnamento: nessuna rassicurazione («è normale», «nessun problema»). Avvertire una volta sola. Non
  spiegare l'interfaccia ovvia, come dov'è un campo o che un clic salva.
- Niente schemi da automa: «X è il posto dove...», «Questo fa cinque cose».
- Tagliare. Restano tutti i fatti utili a chi legge, il resto cade.

## Registro italiano {#italian}

Le pagine italiane sono scritte in italiano, non tradotte dall'inglese.

- Registro impersonale, mai la seconda persona: né tu, ti, tuo, né «premi», «scegli», «puoi».
- I passi all'infinito: Premere **Conferma i limiti**{.ui}, «Selezionare il canale». Le descrizioni con il «si»
  impersonale («Si apre un avviso») o la terza persona («Il banco indica il passo successivo»).
- Il registro di un laboratorio di fisica italiano. Niente calchi («linea di lavoro», «fare un passo», «il posto dove...»,
  «contro» per «versus»). Restano le parole inglesi di uso corrente in laboratorio: source meter, lock-in, sweep, gate,
  drain.
- Le etichette si citano esattamente come le ha `app_it.ts`, anche quando un'etichetta è un comando alla seconda
  persona. Un'etichetta che suona male si cambia nell'app, poi nella guida.
