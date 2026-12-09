# Guida di NanoApp

NanoApp è un'applicazione desktop per le misure di laboratorio. Pilota gli strumenti, esegue esperimenti e analisi scritti come
plugin e conserva ogni misura insieme alle impostazioni del banco che l'hanno prodotta.

## Come si incastrano le parti {#fits}

Che cosa sta dove: plugin e strumenti appartengono al computer; il banco e le misure appartengono a un progetto, che appartiene a un utente.

```mermaid
flowchart TB
  subgraph PC["Questo computer"]
    subgraph shared["Condiviso da tutti gli utenti e i progetti"]
      I["Strumenti"]:::hw
      subgraph PL["Plugin"]
        EX["Esperimenti"]:::plugin
        AN["Analisi"]:::plugin
        DR["Driver"]:::plugin
      end
    end
    subgraph U["Utente · Anna Rossi"]
      subgraph P1["Progetto · FET di grafene"]
        B1["Banco di misura"]:::project
        R1["Misure"]:::project
      end
      subgraph P2["Progetto · Diodi di MoS2"]
        B2["Banco di misura"]:::project
        R2["Misure"]:::project
      end
    end
  end
  shared ~~~ U
  classDef hw fill:#12926a26,stroke:#12926a
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
  classDef project fill:#2563eb1f,stroke:#2563eb
```

Come nasce una misura:

```mermaid
flowchart LR
  exp[Esperimento]:::plugin --> val[Valori]
  val -- Avvia --> run[Misura]:::made
  val -- Aggiungi alla coda --> que[Coda]:::queue --> run
  bench[Banco di misura]:::project --> run
  run --> ana[Analisi]:::plugin
  run --> cmp[Confronta]
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
  classDef project fill:#2563eb1f,stroke:#2563eb
  classDef made fill:#2563eb,stroke:#2563eb,color:#ffffff,font-weight:600
  classDef queue fill:#d9770626,stroke:#c27a0e
```

Un [esperimento](use/experiments.md) viene da un plugin e ha un modulo di **valori**: i suoi parametri e le impostazioni dei
canali che usa. **Avvia** esegue subito i valori; **Aggiungi alla coda** li tiene da parte. La coda esegue le voci una dopo
l'altra e può fermarsi a un'[attesa](use/run.md#hold-points) finché non si dà il via. Una [serie](use/run.md#series) aggiunge una voce per ogni
valore di un parametro o dell'impostazione di un canale.

Una [misura](use/run.md) è ciò che ne esce: i valori, i dati, il registro e il [banco di misura](use/bench.md) com'era, conservati
nel progetto. Un'[analisi](use/analyse.md#analyse) è il fit o il calcolo di un qualunque plugin su una o più misure, e il suo
risultato è una nuova misura. [Confronta](use/analyse.md#compare) disegna su una sola figura i grafici di più misure.

## Usare NanoApp {#use}

- [Installare e aggiornare](use/install.md)
- [Il primo avvio](use/start.md)
- [Il banco di misura](use/bench.md)
- [Esperimenti](use/experiments.md)
- [Una misura](use/run.md)
- [Confrontare e analizzare le misure](use/analyse.md)
- [Le misure](use/runs.md)
- [Impostazioni e lingue](use/settings.md)
- [I plugin nelle Impostazioni](use/plugins.md)
- [Tasti](use/keys.md)
- [Quando qualcosa va storto](use/problems.md)

## Scrivere plugin {#write}

- [Un plugin è una cartella](write/index.md)
- [Il primo esperimento](write/first-experiment.md)
- [Un driver](write/driver.md)
- [Ruoli e relative impostazioni](write/roles.md)
- [Il modulo](write/form.md)
- [Colonne e grafici dai parametri](write/layout.md)
- [Collaudo](write/testing.md)
- [Etichette in più lingue](write/languages.md)
- [Riferimento](write/reference.md)
- [Riferimento dell'API](write/api.md)

## Contribuire {#contribute}

- [Lavorare su NanoApp](contribute/index.md)
- [Scrivere la guida](contribute/guide.md)
