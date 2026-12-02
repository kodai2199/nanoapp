# Etichette in più lingue

L'app mostra il tuo esperimento nella lingua scelta dall'utente: il nome dell'esperimento,
l'etichetta e l'aiuto di ogni parametro, l'etichetta di ogni colonna. Ognuno di questi testi lo
scrivi in uno dei due modi:

- Un testo semplice, per esempio `"Voltage"`. L'app lo mostra in ogni lingua.
- Una tabella con un testo per ogni codice di lingua, per esempio
  `{"en": "Voltage", "it": "Tensione"}`.

I codici sono quelli brevi delle lingue dell'app: `en`, `it`. La curva IV del
[tuo primo esperimento](first-experiment.md) è scritta così dall'inizio alla fine.

## Tabelle di etichette {#labels}

Puoi dare una tabella in questi posti:

- `name` di `@experiment` e di `@driver`.
- `label` di una `Column(...)`.
- `label` e `help` di un `Param(...)`.

Un'unità non si traduce: `"V"` è `"V"` in ogni lingua.

Il testo `"en"` è obbligatorio. È quello che l'app mostra quando la lingua dell'utente non è nella
tua tabella. Una tabella senza di esso viene rifiutata quando il file è caricato. Vedi l'errore
appena esegui `sync`: finisce con una riga che comincia con `error:`.

```text
error: /tmp/transfer-curve/pyproject.toml: entry 'transfer:transfer' cannot be imported (DeclarationError: transfer.py:8: the experiment's name: the "en" text is required (the one shown when a language is missing), for example {"en": "Transfer curve"}; got languages it)
```

Il percorso è il `pyproject.toml` della cartella del tuo plugin. Poi viene la voce, il file e la
riga della funzione nel tuo codice, e cosa scrivere. `check` trova lo stesso errore e stampa la
stessa riga senza la parola `error:`; esce con 1. Il test `testing.check_plugin()` fallisce e lo
elenca.

Vengono rifiutati anche un nome vuoto, un testo che non è una stringa e un codice di lingua vuoto,
ognuno con un messaggio che dice di quale campo si tratta.

Un'etichetta che lasci fuori non è un errore. Un parametro mostra allora il nome del suo
argomento, e una colonna il nome che le hai dato. Scrivi un'etichetta appena il nome non è quello
che diresti a voce.

Qualche punto da ricordare:

- Puoi dare solo le lingue che sai scrivere. Un plugin con il solo `"en"` funziona in ogni lingua
  dell'app, in inglese.
- Un testo uguale in ogni lingua non ha bisogno di una tabella.
- Dai `label` e `help` di un parametro nelle stesse lingue. Se solo l'etichetta ha un testo in
  italiano, chi legge l'italiano vede un'etichetta italiana sopra un aiuto in inglese.
- Dopo aver cambiato una tabella, esegui `sync`: le tabelle fanno parte del manifest, e l'app
  legge il manifest, non il tuo codice. `check` fallisce finché non lo fai.
