# Etichette in più lingue

Ogni testo mostrato dall'app può essere un testo semplice o una tabella con un testo per codice di lingua.
L'app sceglie la lingua dell'utente.

- Un testo semplice, `"Voltage"`, si mostra in ogni lingua.
- Una tabella, `{"en": "Voltage", "it": "Tensione"}`, usa i codici brevi dell'app: `en`, `it`.

La curva IV del [primo esperimento](first-experiment.md) è scritta così dall'inizio alla fine.

## Dove si accetta una tabella {#labels}

- `name` di `@experiment`, `@analysis` e `@driver`.
- `label` di una `Column(...)` e di una `Map(...)`.
- `label`, `help` e `choice_labels` di un `Param(...)`.
- Il testo di un'intestazione `Group(...)` ([Il modulo](form.md#groups)).
- `label` e `help` di `Role(...)` e `Roles(...)`.
- `label` e `field_labels` di un tipo proprio.
- I messaggi restituiti dal `check` e le righe del `confirm` ([Il modulo](form.md)).

Un'unità non si traduce: `"V"` è `"V"` ovunque. Un testo uguale in ogni lingua non richiede una tabella. Un'etichetta
omessa non è un errore: un parametro mostra il nome del suo argomento, una colonna il nome che le è stato dato.

`label` e `help` di uno stesso parametro vanno date nelle stesse lingue, altrimenti chi legge in italiano vede
un'etichetta italiana sopra un aiuto in inglese. Un plugin con il solo `"en"` funziona in ogni lingua, in inglese.

## Il testo "en" è obbligatorio {#en-required}

`"en"` si mostra quando la lingua dell'utente non è nella tabella. Una tabella che ne è priva viene rifiutata al
caricamento del file, quindi `sync` termina con una riga `error:`:

```text
error: /tmp/transfer-curve/pyproject.toml: entry 'transfer:transfer' cannot be imported (DeclarationError: transfer.py:8: the experiment's name: the "en" text is required (the one shown when a language is missing), for example {"en": "Transfer curve"}; got languages it)
```

La riga riporta il `pyproject.toml` del plugin, la voce, il file e la riga nel codice, e cosa scrivere. `check`
stampa la stessa riga senza `error:` ed esce con 1; `testing.check_plugin()` fallisce e la elenca. Vengono
rifiutati anche un nome vuoto, un testo che non è una stringa e un codice di lingua vuoto, ciascuno con il campo
interessato.

Dopo aver cambiato una tabella si esegue `sync`: le tabelle fanno parte del manifest, e l'app legge il manifest.
`check` fallisce finché non lo si fa.
