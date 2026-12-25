# Etichette in più lingue

Qualsiasi testo mostrato dall’app può essere un testo semplice, che compare uguale in tutte le lingue, oppure un testo per
ogni lingua; tra questi l’app sceglie quello nella lingua dell’utente. Il testo inglese si scrive nella dichiarazione e le
traduzioni in un solo file, `strings.toml`, accanto a `pyproject.toml`.

La curva IV del [primo esperimento](first-experiment.md) non ha un `strings.toml`, quindi in ogni lingua compare in
inglese; la tabella [qui sotto](#strings) le dà il suo italiano. La curva di uscita di
[Ferma, Pausa e tempo](pacing.md#sweep) ne ha uno, in `plugins/fet-sweeps/strings.toml`.

## La tabella dei testi {#strings}

`strings.toml` ha una tabella per ogni lingua e per ogni dichiarazione, chiamata `[<lingua>."<voce>"]`, dove la voce è
quella elencata in `entries` (`"iv_curve:iv_curve"`). All’interno si scrive:

```toml
[it."iv_curve:iv_curve"]
name = "Curva IV"
params.start = { label = "Tensione iniziale", help = "Tensione del primo punto." }
params.stop = { label = "Tensione finale", help = "Tensione dell'ultimo punto." }
params.points = { label = "Punti", help = "Quante tensioni misurare, la prima e l'ultima comprese." }
columns.v = "Tensione"
columns.i = "Corrente"
```

| Chiave | Che cosa traduce |
| --- | --- |
| `name` | il `name` della dichiarazione |
| `params.<argomento>` | l’etichetta di un parametro, oppure `{ label, help, choices.<valore> }` per etichetta, aiuto ed etichetta di ogni scelta |
| `columns.<colonna>` | l’etichetta di una colonna |
| `roles.<ruolo>` | l’etichetta di un ruolo, oppure `{ label, help }` |
| `headings.<titolo>` | il titolo, indicato con il suo testo inglese |

Una traduzione ha bisogno del testo che traduce. Un parametro senza `label` mostra il nome del suo argomento reso
leggibile (`vg_start` compare come «Vg start»), e quello è il testo inglese; gli altri testi (`help`, l’etichetta di un
ruolo) si scrivono nella dichiarazione oppure nella tabella `[en."<voce>"]`, che accoglie gli aiuti inglesi più lunghi
senza appesantire la funzione. Il comando `sync` unisce la tabella al manifest, che conserva un testo per lingua, e
quindi l’app non deve sapere niente di nuovo.

I comandi `sync` e `check` rifiutano una tabella sbagliata, e la riga indica il file e la chiave:

```text
/home/ada/transfer-curve/strings.toml: [it."transfer_curve:transfer_curve"] params: 'vg_strat' names nothing declared; the nearest param is 'vg_start'
```

- Una chiave che non indica niente di dichiarato: una voce, un argomento, una colonna, un ruolo, un titolo o una scelta
  che la dichiarazione non ha. La riga dà il nome più vicino.
- Lo stesso testo scritto due volte: l’etichetta `it` di un parametro presente sia nella dichiarazione sia nella tabella.
  Se ne tiene una sola.

Un plugin con il solo inglese funziona in tutte le lingue, ma in inglese. Le unità di misura non si traducono: `"V"`
resta `"V"` in ogni lingua.

## Le tabelle nel codice {#labels}

Ogni testo di una dichiarazione accetta anche una tabella, `{"en": "Voltage", "it": "Tensione"}`, con i codici brevi
dell’app, `en` e `it`: `name`, `label`, `help`, `choice_labels` e il titolo di un `Heading(...)`. Una lingua data nel
codice non si può dare di nuovo in `strings.toml`. La tabella dei testi non arriva ai testi del codice vero e proprio,
che restano nel codice:

- `label` e `field_labels` di un tipo dichiarato nel plugin, e `label` di una `Map(...)`.
- I messaggi restituiti da `check` e le righe di `confirm` ([Il modulo](form.md)).

## Il testo "en" è obbligatorio {#en-required}

Il testo `"en"` è quello che compare quando la lingua dell’utente manca dalla tabella. Per questo una tabella nel codice
senza `"en"` viene rifiutata quando si carica il file, e `sync` termina con una riga `error:`:

```text
error: /tmp/transfer-curve/pyproject.toml: entry 'transfer:transfer' cannot be imported (DeclarationError: transfer.py:8: the experiment's name: the "en" text is required (the one shown when a language is missing), for example {"en": "Transfer curve"}; got languages it)
```

La riga indica il `pyproject.toml` del plugin, la voce, il file e la riga del codice in cui si trova il problema, e che
cosa scrivere. `check` stampa la stessa riga, senza `error:`, ed esce con codice 1, mentre `testing.check_plugin()`
fallisce e la include nel suo elenco. Vengono rifiutati anche un nome vuoto, un testo che non è una stringa e un codice
di lingua vuoto, e in ciascun caso il messaggio indica il campo.

Dopo aver modificato `strings.toml` si chiude NanoApp e la si riapre. I testi fanno parte del manifest: si esegue
`sync` prima di condividere il plugin, prima di `nanoapp run` e prima dei suoi test.
