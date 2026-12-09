# Etichette in più lingue

Qualsiasi testo mostrato dall’app si può scrivere come testo semplice oppure come tabella con un testo per ogni codice di
lingua; tra questi l’app sceglie quello nella lingua dell’utente.

- Un testo semplice, come `"Voltage"`, compare uguale in tutte le lingue.
- Una tabella, come `{"en": "Voltage", "it": "Tensione"}`, usa i codici brevi dell’app: `en` e `it`.

La curva IV del [primo esperimento](first-experiment.md) usa le tabelle dall’inizio alla fine.

## Dove si può usare una tabella {#labels}

- `name` di `@experiment`, `@analysis` e `@driver`.
- `label` di una `Column(...)` e di una `Map(...)`.
- `label`, `help` e `choice_labels` di un `Param(...)`.
- Il testo del titolo di un `Group(...)`, descritto in [Il modulo](form.md#groups).
- `label` e `help` di `Role(...)` e `Roles(...)`.
- `label` e `field_labels` di un tipo dichiarato nel plugin.
- I messaggi restituiti da `check` e le righe di `confirm` ([Il modulo](form.md)).

Le unità di misura non si traducono: `"V"` resta `"V"` in ogni lingua. Un testo uguale in tutte le lingue non ha bisogno
di una tabella. Omettere un’etichetta non è un errore: in quel caso un parametro mostra il nome del suo argomento e una
colonna il nome che le è stato dato, entrambi resi leggibili (`vg_start` compare come «Vg start»).

`label` e `help` di uno stesso parametro vanno scritti nelle stesse lingue, altrimenti chi usa l’app in italiano si
trova un’etichetta in italiano sopra un testo di aiuto in inglese. Un plugin che ha solo `"en"` funziona in tutte le
lingue, ma in inglese.

## Il testo "en" è obbligatorio {#en-required}

Il testo `"en"` è quello che compare quando la lingua dell’utente manca dalla tabella. Per questo una tabella senza
`"en"` viene rifiutata quando si carica il file, e `sync` termina con una riga `error:`:

```text
error: /tmp/transfer-curve/pyproject.toml: entry 'transfer:transfer' cannot be imported (DeclarationError: transfer.py:8: the experiment's name: the "en" text is required (the one shown when a language is missing), for example {"en": "Transfer curve"}; got languages it)
```

La riga indica il `pyproject.toml` del plugin, la voce, il file e la riga del codice in cui si trova il problema, e che
cosa scrivere. `check` stampa la stessa riga, senza `error:`, ed esce con codice 1, mentre `testing.check_plugin()`
fallisce e la include nel suo elenco. Vengono rifiutati anche un nome vuoto, un testo che non è una stringa e un codice
di lingua vuoto, e in ciascun caso il messaggio indica il campo.

Dopo aver modificato una tabella bisogna eseguire `sync`, perché le tabelle fanno parte del manifest ed è il manifest che
l’app legge; finché non lo si fa, `check` fallisce.
