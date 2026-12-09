# Guida di NanoApp

NanoApp è un’applicazione desktop per le misure di laboratorio: pilota gli strumenti, esegue esperimenti e analisi scritti
sotto forma di plugin e conserva ogni misura insieme alle impostazioni del banco di misura con cui è stata fatta.

## Come funziona NanoApp {#fits}

Plugin e strumenti appartengono al computer e sono quindi in comune a tutti gli utenti e a tutti i progetti. Il banco di misura
e le misure appartengono invece a un progetto, che a sua volta appartiene a un utente.

```mermaid
flowchart TB
  subgraph PC["Questo computer"]
    subgraph shared["In comune a tutti gli utenti e i progetti"]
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
  exp[Esperimento]:::plugin --> val[Parametri]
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

Ogni [esperimento](use/experiments.md) è fornito da un plugin e presenta un modulo di **parametri**: le impostazioni
dell’esperimento per una misura (intervallo, passo, attesa…) e i canali che usa. Con **Avvia** la misura parte subito con
quei parametri, mentre
**Aggiungi alla coda** li mette da parte per più tardi. La coda esegue le sue voci una dopo l’altra, ma può fermarsi a un
[punto di attesa](use/run.md#hold-points) e restare lì finché non le si dà il via. Una [serie](use/run.md#series), infine,
aggiunge alla coda una voce per ciascun valore di un parametro numerico.

Ne risulta una [misura](use/run.md): il progetto ne conserva i parametri, i dati, il registro e il [banco di misura](use/bench.md)
così com’era in quel momento. Un'[analisi](use/analyse.md#analyse) applica a una o più misure un fit o un calcolo fornito da
un plugin qualsiasi, e il risultato è a sua volta una nuova misura. [Confronta](use/analyse.md#compare), invece, riporta su
un’unica figura i grafici di più misure.

## Usare NanoApp {#use}

- [Installare e aggiornare](use/install.md)
- [Primi passi](use/start.md)
- [Il banco di misura](use/bench.md)
- [Esperimenti](use/experiments.md)
- [Eseguire una misura](use/run.md)
- [Confrontare e analizzare le misure](use/analyse.md)
- [Le misure](use/runs.md)
- [Impostazioni e lingue](use/settings.md)
- [I plugin nelle Impostazioni](use/plugins.md)
- [Tasti](use/keys.md)
- [Quando qualcosa va storto](use/problems.md)

## Scrivere plugin {#write}

- [Un plugin è una cartella](write/index.md)
- [Il primo esperimento](write/first-experiment.md)
- [Scrivere un driver](write/driver.md)
- [Ruoli e impostazioni](write/roles.md)
- [Il modulo](write/form.md)
- [Colonne e grafici dai parametri](write/layout.md)
- [Test](write/testing.md)
- [Etichette in più lingue](write/languages.md)
- [Riferimento rapido](write/reference.md)
- [Riferimento delle API](write/api.md)

## Contribuire {#contribute}

- [Lavorare su NanoApp](contribute/index.md)
- [Scrivere la guida](contribute/guide.md)
