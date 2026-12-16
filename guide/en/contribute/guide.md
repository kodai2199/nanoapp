# Writing the guide

!!! abstract "At a glance"
    The guide is Markdown under `guide/en/` and `guide/it/`, built by Zensical. Both languages carry the same pages and
    the same heading ids. `uv run python scripts/guide.py check` enforces that, the links, the app's label names and
    the offline rule; run it before every pull request.

## Build, preview, check {#build}

Zensical is a dev dependency: `uv sync` installs it. The app shows the built pages without it.

```sh
uv run python scripts/guide.py build      # both languages into src/nanoapp/guide/ (--out DIR for another place)
uv run python scripts/guide.py check      # build to a temporary folder and run every check; exit 1 on a problem
uv run python scripts/guide.py serve      # preview one language while writing (--lang it)
uv run python scripts/guide.py pictures   # remake the pictures (--only NAME ...)
```

The build output is not committed. `guide/zensical-en.toml` and `guide/zensical-it.toml` hold each language's settings
and its `nav`; a new page goes into both, in the same place. Pages keep the same path in both languages.

The tests that guard the same rules:

```sh
uv run pytest -q tests/rules/test_guide.py tests/rules/test_retired_names.py
```

## What the check enforces {#checks}

- Same pages in both languages, listed in both navs in the same order, and no page left out of the nav.
- Every h2 and h3 carries an explicit id, `## Set the limits {#limits}`, and the two languages have the same ids on
  each page. Ids are the targets of links from other pages: renaming one means fixing every link to it in both
  languages (`grep '#id' guide/`).
- Links resolve: the file exists and, with an `#anchor`, the id exists.
- Nothing loads from the network. Only a plain link may lead outside; scripts, styles, pictures and fonts come from
  the build itself.
- Every label marked as the app's is a text of the app ([next section](#ui-names)).
- No retired name comes back: the check in `tests/rules/test_retired_names.py` searches the guide too, against the
  glossary in `specs/m6_words.html`. A word of a tool that happens to match needs an entry in that test, with the reason.

## Quote the app's own words {#ui-names}

A label the app shows is written as `**Name**{.ui}`. It must be a source text of `src/nanoapp/i18n/app_en.ts` on an
English page, and a finished translation in `app_it.ts` on an Italian one, mnemonics (`&`) removed. Bold without
`{.ui}` is for anything else. An unfinished translation is not accepted: the guide may not quote a text the app lacks.

Keys are `<kbd>Ctrl F</kbd>`, `<kbd>Shift A</kbd>`, `<kbd>F3</kbd>`.

When the QML wording changes, run the check: it names every page that quotes the old text.

## Structure of a page {#structure}

- A page with a lot to take in opens with an at-a-glance box (`!!! abstract "At a glance"`, in Italian `"In breve"`),
  two to four lines, body indented four spaces. A short, simple page goes without.
- Exhaustive detail goes in a collapsible block inside the section it belongs to: `??? note "Details: <what>"`
  (`"Dettagli: <cosa>"`). Status tables, exact messages and edge cases live there; the main text stays readable.
- Headings say the task: "Set the safety limits", not "Safety limits".
- Code samples in the plugin pages are not typed: a line of the form `--8<-- "plugins/fet-sweeps/fet_sweeps.py"` pulls
  them from the plugin's files, so the page cannot drift from code that is tested. A missing file or section fails
  the build.

## Pictures {#pictures}

Pictures are views of the app drawn offscreen, one per colour scheme and language. `guide/pictures.toml` maps each
picture name to a view of the picture tool (`python -m tools.shots`); `scripts/guide.py pictures` remakes them into
`guide/assets/pictures/<lang>/`.

A page uses only names listed in `pictures.toml`, by relative path, whatever the language:

```text
![The instruments with two channels](../assets/pictures/instruments.png)
```

From `index.md` the path starts at `assets/`. Write alt text that says what the picture shows. After a change to the
screen a picture shows, remake it; a picture whose text no longer matches the app is a bug.

## Diagrams {#diagrams}

Mermaid diagrams are drawn from a copy of the library inside the guide, so they work offline. Use one wherever a
relation between things is hard to say in words.

- Containment ("what belongs to what"): nested `subgraph` boxes in a `flowchart TB`. Write no `direction` lines;
  boxes inside a subgraph then line up in a row. To stack two rows, link the subgraphs invisibly: `shared ~~~ U`.
- Flows: `flowchart LR`, or `TB` if tall and narrow. At most six boxes across, labels of one to three words, no
  crossing arrows. The sentences under the diagram carry the detail.
- Colour only when it means something: to show what belongs together or to make a difference visible. A diagram whose
  boxes are all of one kind stays uncoloured. Add `:::class` to the nodes and paste only the `classDef` lines used:

```text
classDef hw fill:#12926a26,stroke:#12926a
classDef plugin fill:#8b3fd926,stroke:#8b3fd9
classDef project fill:#2563eb1f,stroke:#2563eb
classDef made fill:#2563eb,stroke:#2563eb,color:#ffffff,font-weight:600
classDef queue fill:#d9770626,stroke:#c27a0e
```

| Class | Means |
|---|---|
| `hw` | instruments and channels |
| `plugin` | plugins, experiments, analyses, drivers |
| `project` | instruments, roles, parameters, projects, users |
| `made` | a run, the thing produced |
| `queue` | queue, series, holds |

A node that fits none stays unclassed. The Italian page gets the same diagram with Italian labels.

## Tone {#tone}

Readers are physicists and lab users: peers. Write direct, concise, task-first prose.

- Explain progressively: the idea, then the steps, then the detail. One idea per paragraph.
- Steps are imperative: "Press **Confirm limits**{.ui}". Descriptions are plain present. Say "you" only where
  unavoidable.
- No hand-holding: no "you must", no reassurance ("this is expected", "don't worry"). Warn once. Do not explain
  obvious interface, such as where a field is or that a click saves.
- No robotic patterns: "X is the place where you...", "This does five things".
- Cut. Keep every fact a user needs and drop the rest.

## Italian register {#italian}

The Italian pages are written natively, not translated from the English.

- Impersonal register, no second person: no tu, ti, tuo, "premi", "scegli", "puoi".
- Steps in the infinitive: `Premere **Conferma i limiti**{.ui}`, "Selezionare il canale". Descriptions with the
  impersonal "si" ("Si apre un avviso") or the third person ("Gli strumenti indicano il passo successivo").
- The register of an Italian physics lab. No calques ("linea di lavoro", "fare un passo", "il posto dove...",
  "contro" for "versus"). Accepted English lab words stay: source meter, lock-in, sweep, gate, drain.
- Quote labels exactly as `app_it.ts` has them, even when a label is a second-person command. A label that reads
  badly is changed in the app, then in the guide.
