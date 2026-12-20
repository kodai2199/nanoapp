# Lavorare su NanoApp

!!! abstract "In breve"
    Un unico repository raccoglie l’app, il core, l’SDK e i plugin ufficiali. Per prepararlo basta `uv sync --python 3.14`;
    poi `uv run pytest` esegue i test e `uv run ruff check` il lint. Il lavoro segue sempre lo stesso ordine (specifica,
    piano, test che falliscono, codice), con un ramo e una pull request per ogni milestone. I test non toccano mai uno
    strumento vero.

## Com’è organizzato il repository {#layout}

L’app e i due pacchetti su cui si appoggia formano un unico workspace uv, con un solo lock file. I plugin invece ne
restano fuori: ciascuno è un progetto a sé, con lock file e ambiente propri, esattamente come sarà poi su un PC di
laboratorio.

```mermaid
flowchart TB
  subgraph REPO["Repository"]
    subgraph UV["Un workspace uv, un solo lock file"]
      APP["App · src/nanoapp"]
      CORE["Core · packages/nanoapp-core"]
      SDK["SDK · packages/nanoapp-sdk"]
    end
    subgraph PL["plugins/ · ciascuno con progetto e ambiente propri"]
      P1["fet-sweeps"]:::plugin
      P2["sim-source-meter"]:::plugin
      P3["keithley e altri"]:::plugin
    end
    UV ~~~ PL
  end
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
```

| Cartella | Che cosa contiene |
|---|---|
| `src/nanoapp/` | La finestra: il QML, i bridge che la collegano al core e le traduzioni (`i18n/`). |
| `packages/nanoapp-core/` | Trova i plugin, ne costruisce gli ambienti, avvia e sorveglia i worker, conserva i dati. |
| `packages/nanoapp-sdk/` | Quello che importa chi scrive un plugin, più il worker che gira nell’ambiente del plugin. |
| `plugins/` | I plugin ufficiali, tra cui `fet-sweeps`, `keithley` e `sim-source-meter`. |
| `tests/` | I test che coinvolgono più pacchetti e quelli della finestra. Ogni pacchetto ha poi una propria cartella `tests/`. |
| `specs/` | Le specifiche di progettazione, in file HTML da aprire in un browser. |
| `guide/` | Questa guida; [Scrivere la guida](guide.md) spiega come lavorarci. |

I plugin che servono solo ai test si trovano in `packages/nanoapp-core/tests/plugins/`.

## Preparare l’ambiente ed eseguire i test {#setup}

L’unico prerequisito è [uv](https://docs.astral.sh/uv/), che si procura Python da solo.

```sh
uv sync --python 3.14
uv run pytest
```

`--python 3.14` va indicato esplicitamente perché `.python-version`, il file che fissa la versione, non è sotto
controllo di versione: in un worktree appena creato un `uv sync` senza opzioni potrebbe scegliere un interprete più
recente.

`uv run pytest` raccoglie i test di `tests/` e di `packages/`. Non serve uno schermo, perché Qt gira offscreen (è la
preparazione dei test a impostare `QT_QPA_PLATFORM`).

- `--quick` lascia fuori i test che in CI hanno richiesto più di un secondo: è l’opzione adatta al lavoro in locale,
  mentre la CI li esegue tutti.
- `-n 8 --dist loadgroup` distribuisce i test su otto processi (pytest-xdist), tenendo sullo stesso worker quelli che
  condividono una build. Conviene non esagerare con il numero, perché i test Qt sono pesanti e con un worker per core
  (`-n auto`) la memoria di un computer da scrivania può esaurirsi.
- Con `NANOAPP_REQUIRE_DRAW=1` un test di schermata che non è riuscito a disegnare la finestra fallisce, invece di
  essere saltato. La CI imposta questa variabile, ed è bene impostarla anche in locale prima di fidarsi di un test di
  schermata verde.
- `NANOAPP_REQUIRE_PYARROW=1` fa lo stesso per il test di schermata degli impulsi, che ha bisogno di pyarrow dalla cache
  offline di uv. L'esecuzione notturna riscalda quella cache e imposta la variabile.

??? note "Dettagli: test con processi worker veri"
    I test del core avviano processi worker veri, collegati a strumenti finti. Aspettano eventi e mai pause di durata
    fissa, e alla fine non lasciano in giro nessun processo `nanoapp_sdk worker`. Alcuni file, che pilotano processi di
    plugin reali attraverso la finestra, in CI vengono eseguiti da soli: sotto carico le loro tempistiche cambiano, e
    non sono quelle l’oggetto del test.

    La preparazione dei test (`conftest.py`) fa puntare `HOME` e le cartelle dell’utente a una cartella temporanea e
    rifiuta qualsiasi scrittura nella home vera. Tutto ciò che si trova nella home di un utente sono dati reali, in uso:
    un test non vi scrive mai.

??? note "Dettagli: i plugin e l’SDK sul Python più vecchio"
    Ogni plugin si collauda nel proprio ambiente, lanciando i comandi dalla sua cartella:

    ```sh
    cd plugins/fet-sweeps
    uv run pytest
    uv run python -m nanoapp_sdk check
    ```

    L’SDK deve funzionare con Python 3.11 e successivi, quindi i suoi test si eseguono sulla versione più vecchia:

    ```sh
    uv run --no-project --python 3.11 --with pytest --with-editable packages/nanoapp-sdk pytest packages/nanoapp-sdk/tests
    ```

    Il manifest di un plugin è generato. Dopo aver modificato una dichiarazione `@experiment` o `@driver`, quindi,
    eseguire `uv run python -m nanoapp_sdk sync` nella cartella del plugin.

## Superare il lint {#lint}

```sh
uv run ruff check
uv run ruff format
```

Il codice che gira nell’ambiente di un plugin (l’SDK e i plugin stessi) deve poter essere letto dal Python più vecchio
ammesso per i plugin. Per questo ruff fissa la versione di riferimento cartella per cartella, e `ruff format` non vi
introduce sintassi valida solo dalla 3.14. Quanto allo stile, ci si adegua a quello delle righe intorno a quelle
modificate, e un diff non contiene rifacimenti estranei alla modifica.

Oltre a questi due, la CI esegue altri controlli, che vanno lanciati anche in locale quando la modifica tocca ciò che
verificano:

- QML: `git ls-files 'src/nanoapp/qml/**/*.qml' | xargs uv run pyside6-qmllint --max-warnings 0 -I src/nanoapp/qml`.
  Individua una proprietà o un metodo del bridge scritti male, ma non controlla quanti argomenti riceve una chiamata.
- `uv run python scripts/translations.py --check` e `uv run python scripts/bridge_types.py --check` falliscono se un
  file generato non è aggiornato (si veda [Tradurre l’app](#translate)).
- `uv run python scripts/guide.py check` controlla la guida.

QML e Python sono legati dai nomi delle context property e dei segnali, e se si rinomina qualcosa da una parte l’altra
si rompe senza alcun avviso. Prima di rinominare, quindi, si cercano le occorrenze in entrambi gli alberi.

## Rispettare i confini {#boundaries}

```mermaid
flowchart LR
  APP["App"] -->|importa| CORE["Core"]
  CORE -->|importa| SDK["SDK"]
  PLUGIN["Plugin"]:::plugin -->|importa| SDK
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
```

- L’SDK importa soltanto la libreria standard, così a chi scrive un plugin bastano Python e l’SDK.
- Il core può importare anche l’SDK, ma mai Qt né codice dei plugin, che girano in processi worker.
- L’app importa il core e Qt, mai l’SDK né un plugin.
- Un plugin importa qualsiasi cosa contenga il suo ambiente, ma di NanoApp soltanto l’SDK.

`tests/rules/test_boundaries.py` legge le istruzioni `import` e, se un confine viene violato, fa fallire la build.

## Come procede una modifica {#flow}

```mermaid
flowchart LR
  S["Specifica"] --> P["Piano"] --> T["Test che falliscono"] --> C["Codice"] --> PR["Pull request"] --> CI["CI verde"]
```

1. Prima la specifica, poi il codice: ogni milestone ha una specifica, poi un piano, poi dei test che falliscono e solo
   alla fine il codice. Per orientarsi si leggono prima `specs/constitution.html`, `tech_stack.html` e `roadmap.html`,
   poi la specifica e il piano della milestone in corso (`specs/m<N>_*.html`).
2. A ogni milestone corrispondono un ramo e una pull request (`m0-foundations` e così via), che viene unita a `master`
   quando la CI è verde. Per una piccola correzione è sufficiente un ramo dedicato.
3. Il messaggio di commit ha la forma `type(scope): summary`, all’imperativo e lungo al massimo 72 caratteri, mentre il
   corpo spiega il perché della modifica. Ogni commit riguarda una sola questione.

??? note "Dettagli: che cosa esegue la CI"
    - Per una pull request, e per un push su master, girano il lint e `pytest --quick` su Linux: pochi minuti.
    - L’esecuzione notturna, quella per un tag e quella manuale (workflow «Full CI and release») eseguono tutto:
      la suite completa su Windows, Linux e macOS, l’SDK su Python dalla 3.11 alla 3.14 e i plugin sulla 3.11 e
      sulla 3.14, ciascuno nel proprio ambiente, e i pacchetti (wheel, zip, installatori, verifiche dei gestori di
      pacchetti). Un tag pubblica la release solo dopo che tutto questo è passato. Su Windows e macOS il codice si
      può provare soltanto attraverso questa esecuzione.
    - Il lint comprende ruff, qmllint, il controllo della guida e la verifica dei file generati: traduzioni e tipi
      dei bridge.

    Va rilanciata soltanto l’esecuzione dell’ultimo commit di un ramo, perché rilanciarne una più vecchia annulla quella
    in corso.

## Niente strumenti veri nei test {#instruments}

Il codice degli strumenti comunica con hardware di laboratorio reale, tramite VISA o collegamenti di tipo GPIB. Per
questo i test usano strumenti finti: per ogni tipo di strumento esiste un driver simulato, e quello a cui ricorrere è
`sim-source-meter`. Nessun test apre mai una sessione con uno strumento vero.

## Tradurre l’app {#translate}

L’app è disponibile in inglese e in italiano. Nel QML ogni testo visibile è racchiuso in `qsTr`, e le traduzioni si
trovano in `src/nanoapp/i18n/app_en.ts` e `app_it.ts`, che vengono compilati in file `.qm`.

1. Modificare o aggiungere il testo nel QML.
2. Eseguire `uv run python scripts/translations.py`. Lo script lancia `pyside6-lupdate` sul QML e poi
   `pyside6-lrelease`: in questo modo i file `.ts` conservano le traduzioni già fatte, mentre un testo nuovo vi compare
   come non finito.
3. Scrivere la traduzione in `app_it.ts`, con Qt Linguist o con un editor di testo, e rilanciare lo script per
   compilarla.
4. Mettere nel commit i file `.ts` e `.qm` insieme alla modifica del QML. Con `--check` lo script non modifica nulla ed
   esce con codice 1 se i file non sono aggiornati; è questo il controllo che esegue la CI.

La guida cita i testi dell’app, e ogni etichetta marcata `**Nome**{.ui}` deve esistere in questi file: se cambia la
formulazione di un testo, quindi, la modifica si riflette anche sulla guida (si veda
[Scrivere la guida](guide.md#ui-names)). Le etichette fornite da un plugin, invece, si traducono nel plugin stesso, come
spiegato in [Etichette in più lingue](../write/languages.md).
