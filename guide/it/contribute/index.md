# Lavorare su NanoApp

!!! abstract "In breve"
    Un solo repository contiene l'app, il core, l'SDK e i plugin ufficiali. `uv sync --python 3.14` prepara
    l'ambiente, `uv run pytest` esegue i test, `uv run ruff check` controlla lo stile. Il lavoro procede per specifica,
    piano, test che falliscono, codice; un ramo e una pull request per ogni milestone. I test non toccano mai uno
    strumento vero.

## Com'è organizzato il repository {#layout}

L'app e i due pacchetti su cui poggia formano un unico workspace uv, con un solo file di lock. I plugin no: ognuno è un progetto a sé, con il
proprio file di lock e il proprio ambiente, come sarà su un PC di laboratorio.

```mermaid
flowchart TB
  subgraph REPO["Repository"]
    subgraph UV["Un workspace uv, un file di lock"]
      APP["App · src/nanoapp"]
      CORE["Core · packages/nanoapp-core"]
      SDK["SDK · packages/nanoapp-sdk"]
    end
    subgraph PL["plugins/ · ognuno un progetto e un ambiente propri"]
      P1["transfer-curve"]:::plugin
      P2["sim-source-meter"]:::plugin
      P3["iv-curve e altri"]:::plugin
    end
    UV ~~~ PL
  end
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
```

| Cartella | Contenuto |
|---|---|
| `src/nanoapp/` | La finestra: QML, i bridge che la collegano al core, le traduzioni (`i18n/`). |
| `packages/nanoapp-core/` | Trova i plugin, costruisce i loro ambienti, avvia e sorveglia i worker, conserva i dati. |
| `packages/nanoapp-sdk/` | Ciò che l'autore di un plugin importa, e il worker che gira nell'ambiente del plugin. |
| `plugins/` | I plugin ufficiali, tra cui `transfer-curve` e `sim-source-meter`. |
| `tests/` | I test che attraversano più pacchetti e quelli della finestra. Ogni pacchetto ha anche un proprio `tests/`. |
| `specs/` | Il progetto, in HTML: i file si aprono in un browser. |
| `guide/` | Questa guida. Vedere [Scrivere la guida](guide.md). |

I plugin usati solo nei test stanno in `packages/nanoapp-core/tests/plugins/`.

## Preparare l'ambiente ed eseguire i test {#setup}

Serve soltanto [uv](https://docs.astral.sh/uv/), che scarica Python da sé.

```sh
uv sync --python 3.14
uv run pytest
```

Indicare sempre `--python 3.14`: la versione fissata in `.python-version` non è tracciata, e un semplice `uv sync` in
un worktree nuovo può scegliere un interprete più recente.

`uv run pytest` raccoglie `tests/` e `packages/`. Qt gira offscreen (la preparazione dei test imposta
`QT_QPA_PLATFORM`), quindi non serve uno schermo.

- `--quick` esclude i test che in CI hanno impiegato più di un secondo. Va bene per il ciclo locale; la CI li esegue
  tutti.
- `-n 8 --dist loadgroup` distribuisce i test su otto processi (pytest-xdist) e tiene sullo stesso processo i test che
  condividono una build. Tenere il numero basso: i test Qt sono pesanti, e un processo per core (`-n auto`) può
  esaurire la memoria del computer.
- `NANOAPP_REQUIRE_DRAW=1` trasforma in errore un test di schermata che non è riuscito a disegnare la finestra, invece
  di saltarlo. La CI lo imposta; impostarlo anche in locale prima di fidarsi di un test di schermata verde.

??? note "Dettagli: test con processi worker veri"
    I test del core avviano veri processi worker su strumenti finti. Attendono eventi, mai pause fisse, e non lasciano
    processi `nanoapp_sdk worker` in giro. Pochi file che pilotano plugin reali attraverso la finestra girano da soli in
    CI, perché sotto carico i loro tempi non sono l'oggetto del test.

    La preparazione dei test (`conftest.py`) punta `HOME` e le cartelle per utente a una cartella temporanea e rifiuta
    ogni scrittura sotto la vera home. Tutto ciò che sta nella home di un utente è dato vivo: un test non vi scrive mai.

??? note "Dettagli: plugin, e l'SDK sul Python più vecchio"
    Un plugin si prova nel proprio ambiente, dalla propria cartella:

    ```sh
    cd plugins/transfer-curve
    uv run pytest
    uv run python -m nanoapp_sdk check
    ```

    L'SDK deve girare su Python 3.11 e successivi. I suoi test si eseguono sul più vecchio:

    ```sh
    uv run --no-project --python 3.11 --with pytest --with-editable packages/nanoapp-sdk pytest packages/nanoapp-sdk/tests
    ```

    Il manifest di un plugin è generato. Dopo aver cambiato una dichiarazione `@experiment` o `@driver`, eseguire
    `uv run python -m nanoapp_sdk sync` nella cartella del plugin.

## Tenere pulito il lint {#lint}

```sh
uv run ruff check
uv run ruff format
```

Il codice che gira nell'ambiente di un plugin (SDK, plugin) deve essere letto dal Python più vecchio dei plugin. Ruff
lo prende di mira cartella per cartella, così `ruff format` non vi scrive sintassi solo 3.14. Si segue lo stile del
codice circostante; un diff non porta rifacimenti collaterali.

La CI esegue più controlli di questi due, da lanciare quando la modifica tocca ciò che coprono:

- QML: `git ls-files 'src/nanoapp/qml/**/*.qml' | xargs uv run pyside6-qmllint --max-warnings 0 -I src/nanoapp/qml`.
  Coglie una proprietà o un metodo del bridge scritto male; non controlla il numero di argomenti di una chiamata.
- `uv run python scripts/translations.py --check` e `uv run python scripts/bridge_types.py --check` falliscono quando
  un file generato è vecchio (vedere [Tradurre l'app](#translate)).
- `uv run python scripts/guide.py check` per la guida.

QML e Python sono legati dai nomi delle context property e dei segnali. Rinominare da un lato rompe l'altro senza
avvisi: cercare in entrambi gli alberi prima di rinominare.

## Rispettare i confini {#boundaries}

```mermaid
flowchart LR
  APP["App"] -->|importa| CORE["Core"]
  CORE -->|importa| SDK["SDK"]
  PLUGIN["Plugin"]:::plugin -->|importa| SDK
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
```

- L'SDK importa solo la libreria standard. All'autore di un plugin servono Python e l'SDK, nient'altro.
- Il core può importare anche l'SDK. Non importa mai Qt né codice dei plugin: i plugin girano in processi worker.
- L'app importa il core e Qt, mai l'SDK né un plugin.
- Un plugin importa ciò che contiene il suo ambiente e, di NanoApp, solo l'SDK.

`tests/test_boundaries.py` legge le istruzioni `import` e fa fallire la build se un confine è violato.

## Come procede una modifica {#flow}

```mermaid
flowchart LR
  S["Specifica"] --> P["Piano"] --> T["Test che falliscono"] --> C["Codice"] --> PR["Pull request"] --> CI["CI verde"]
```

1. Prima la specifica, poi il codice: una milestone ha una specifica, poi un piano, poi test che falliscono, poi il
   codice. Si leggono prima `specs/constitution.html`, `tech_stack.html` e `roadmap.html`, poi specifica e piano della
   milestone in lavorazione (`specs/m<N>_*.html`).
2. Un ramo e una pull request per ogni milestone (`m0-foundations`, e così via). La pull request entra in `master`
   quando la CI è verde. Per una correzione piccola basta un ramo proprio.
3. I messaggi di commit hanno la forma `type(scope): summary`, all'imperativo, al massimo 72 caratteri; il corpo spiega
   il perché. Una sola questione per commit.

??? note "Dettagli: che cosa esegue la CI"
    `scripts/ci_plan.py` decide che cosa serve a ogni esecuzione.

    - Una pull request esegue lint, SDK, plugin e test su Linux. Una modifica che tocca solo le specifiche o file
      Markdown fuori dalla guida non esegue alcun test.
    - Windows e macOS partono anche se la modifica tocca codice specifico di un sistema o il packaging, o se la pull
      request porta l'etichetta `full-ci`. Si possono provare solo attraverso la CI.
    - Master, l'esecuzione notturna e un tag eseguono tutto, sui tre sistemi.
    - L'SDK gira su Python dal 3.11 al 3.13 e i plugin su 3.11 e 3.14, ciascuno nel proprio ambiente.
    - Il lint comprende ruff, qmllint, traduzioni, tipi dei bridge e file del logo generati, e il controllo della guida.

    Rilanciare solo l'ultimo commit di un ramo: rilanciare un'esecuzione più vecchia annulla quella in corso.

## Mai toccare uno strumento vero {#instruments}

Il codice degli strumenti parla con hardware di laboratorio reale, via VISA o collegamenti tipo GPIB. I test usano
strumenti finti: ogni tipo ha un driver simulato, e `sim-source-meter` è quello a cui ricorrere. Un test non apre mai
una sessione con uno strumento vero.

## Tradurre l'app {#translate}

L'app parla inglese e italiano. Ogni testo visibile in QML è racchiuso in `qsTr`; le traduzioni stanno in
`src/nanoapp/i18n/app_en.ts` e `app_it.ts`, compilate in file `.qm`.

1. Cambiare o aggiungere il testo nel QML.
2. Eseguire `uv run python scripts/translations.py`: lancia `pyside6-lupdate` sul QML e `pyside6-lrelease`. I file
   `.ts` conservano le traduzioni esistenti e un testo nuovo arriva non finito.
3. Scrivere la traduzione in `app_it.ts` (Qt Linguist o un editor di testo) ed eseguire di nuovo lo script per
   compilarla.
4. Includere nel commit i file `.ts` e `.qm` insieme alla modifica del QML. `--check` non cambia nulla ed esce con 1
   se sono vecchi; la CI lo esegue.

La guida cita i testi dell'app: un'etichetta marcata `**Nome**{.ui}` deve esistere in questi file, quindi un cambio di
formulazione si ripercuote sulla guida ([Scrivere la guida](guide.md#ui-names)). Le etichette fornite da un plugin si
traducono nel plugin stesso ([Etichette in più lingue](../write/languages.md)).
