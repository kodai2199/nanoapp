# NanoApp guide

NanoApp is a desktop app for lab measurements. It drives instruments, runs experiments and analyses written as plugins, and keeps
every run with the instruments settings that produced it.

## How NanoApp fits together {#fits}

What lives where: plugins and instruments belong to the computer; the instruments and the runs belong to a project, which belongs to a user.

```mermaid
flowchart TB
  subgraph PC["This computer"]
    subgraph shared["Shared by every user and project"]
      I["Instruments"]:::hw
      subgraph PL["Plugins"]
        EX["Experiments"]:::plugin
        AN["Analyses"]:::plugin
        DR["Drivers"]:::plugin
      end
    end
    subgraph U["User · Anna Rossi"]
      subgraph P1["Project · Graphene FETs"]
        B1["Instruments"]:::project
        R1["Runs"]:::project
      end
      subgraph P2["Project · MoS2 diodes"]
        B2["Instruments"]:::project
        R2["Runs"]:::project
      end
    end
  end
  shared ~~~ U
  classDef hw fill:#12926a26,stroke:#12926a
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
  classDef project fill:#2563eb1f,stroke:#2563eb
```

How a run comes about:

```mermaid
flowchart LR
  exp[Experiment]:::plugin --> val[Parameters]
  val -- Start --> run[Run]:::made
  val -- Add to queue --> que[Queue]:::queue --> run
  instruments[Instruments]:::project --> run
  run --> ana[Analysis]:::plugin
  run --> cmp[Compare]
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
  classDef project fill:#2563eb1f,stroke:#2563eb
  classDef made fill:#2563eb,stroke:#2563eb,color:#ffffff,font-weight:600
  classDef queue fill:#d9770626,stroke:#c27a0e
```

An [experiment](use/experiments.md) comes from a plugin and has a form of **parameters**: the experiment's settings for one
run (sweep range, step, wait…), and the channels it uses. **Start** runs it now with these parameters; **Add to queue** keeps
them for later. The queue runs its entries one after
another, and can stop at a [hold](use/run.md#hold-points) until told to go on. A [series](use/run.md#series) adds one entry for
each value of a number parameter.

A [run](use/run.md) is what comes out: the parameters, the data, the log, and the [instruments](use/instruments.md) as it was, kept in the
project. An [analysis](use/analyse.md#analyse) is any plugin's fit or computation on one or more runs, and its result is a new
run. [Compare](use/analyse.md#compare) draws the plots of several runs on one figure.

## Using NanoApp {#use}

- [Install and update](use/install.md)
- [First run](use/start.md)
- [The instruments](use/instruments.md)
- [Experiments](use/experiments.md)
- [A run](use/run.md)
- [Comparing and analysing runs](use/analyse.md)
- [Your runs](use/runs.md)
- [Settings and languages](use/settings.md)
- [Plugins in Settings](use/plugins.md)
- [Keys](use/keys.md)
- [When something goes wrong](use/problems.md)

## Writing plugins {#write}

- [A plugin is a folder](write/index.md)
- [Your first experiment](write/first-experiment.md)
- [A driver](write/driver.md)
- [Roles and their settings](write/roles.md)
- [The form](write/form.md)
- [Columns and plots from the parameters](write/layout.md)
- [Testing](write/testing.md)
- [Labels in several languages](write/languages.md)
- [Reference](write/reference.md)
- [API reference](write/api.md)

## Contributing {#contribute}

- [Working on NanoApp](contribute/index.md)
- [Writing the guide](contribute/guide.md)
