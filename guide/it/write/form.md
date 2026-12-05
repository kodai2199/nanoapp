# Il modulo

Il modulo è ciò che l'utente compila prima di una misura. Viene disegnato dalle tue dichiarazioni,
quindi non scrivi nessun codice di finestra. Questa pagina mostra come dargli forma: raggruppare i
campi, mostrarne alcuni solo quando servono, prendere un file come parametro, aggiungere un
controllo tuo e chiedere una conferma prima che la misura parta.

## Gruppi {#groups}

Un lungo elenco di campi è difficile da leggere. Dai a ogni `Param` un `group` e il modulo mette i
campi sotto un titolo, nell'ordine in cui li hai scritti. Lo sweep lock-in ha un gruppo
**Reference** e un gruppo **Timing**:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:declaration"
```

`group="Reference"` è un titolo semplice, un testo o un testo per lingua. Un gruppo scritto come
testo parte aperto. Per farlo partire chiuso scrivi `Group(testo, folded=True)`:

```python
--8<-- "packages/nanoapp-sdk/tests/test_group_folded.py:folded"
```

Il modulo mostra un gruppo chiuso come il suo titolo con **Mostra altro**{.ui}; l'utente lo apre e
vede **Mostra meno**{.ui}. Usalo per le impostazioni che la maggior parte delle persone non tocca.

- Ogni campo che nomina lo stesso gruppo deve essere d'accordo su `folded`. Una risposta diversa
  viene rifiutata quando il file si carica, con un messaggio che lo dice.
- `Group` funziona anche sulle impostazioni di un ruolo e su un `File`.

## Campi mostrati quando servono {#when}

`when=(altro, valore)` mostra un campo solo quando un altro campo ha quel valore.
`when=(altro, [a, b])` lo mostra per uno qualsiasi dei due. Le impostazioni di una sorgente lo
usano:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:settings"
```

"Valore" compare per una sorgente fissa, e "Inizio", "Fine" e "Punti" per un asse.

- `altro` è il nome di un altro campo dello stesso modulo, o della stessa classe `Settings`.
- Un campo nascosto non viene controllato, non viene registrato nella misura e non viene offerto a
  una serie. La tua funzione riceve `None` per un parametro nascosto, e un'impostazione nascosta non
  ha nessun attributo, quindi leggila solo con la stessa condizione.

Perché: un campo che l'utente non vede non deve fermare la misura per un valore sbagliato.

## Nomi per le scelte {#choice-labels}

Un parametro `str`, `int` o `float` con `choices` mostra le sue scelte come un elenco. Di
norma ogni scelta è mostrata come il suo valore. `choice_labels` dà ad alcune un nome leggibile, un
testo o un testo per lingua ("en" è obbligatorio). Le chiavi sono le scelte stesse; una scelta
omessa è mostrata come il suo valore. Lo sweep lock-in nomina così l'uso di ogni sorgente:

- `choice_labels` vale solo per un campo che ha `choices`, e ogni chiave deve essere una di esse.
- L'etichetta è solo ciò che si vede. Il valore che la tua funzione riceve, e quello registrato
  nella misura, resta la scelta.

```python
Param(
    "fixed",
    choices=("fixed", "inner", "outer"),
    choice_labels={
        "fixed": {"en": "Fixed", "it": "Fisso"},
        "inner": {"en": "Inner axis", "it": "Asse interno"},
    },
)
```

Funziona anche sulle impostazioni di un ruolo. Per dare un nome a una lettura, a un limite o
all'impostazione di un tipo, vedi [Un tipo tutto tuo](driver.md#own-kind).

## Un file come parametro {#files}

Un parametro può essere un file. Annotalo `File` e dai i suffissi che accetta e la dimensione
massima in kilobyte. Un `File` non ha un valore predefinito.

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulses/pulses.py:declaration"
```

- `suffixes` sono in minuscolo e cominciano con un punto.
- `max_kb` vale 512 se non dici altro, e al massimo 1024. Un file più grande viene rifiutato.

Il modulo mostra **Scegli…**{.ui} e il nome del file. Il file viene letto quando lo scegli. Se poi
cambia sul disco, il modulo dice "è cambiato sul disco" e offre **Rileggi**{.ui}. Non cambia nulla
finché l'utente non lo preme: la misura usa esattamente ciò che il controllo ha visto.

Il tuo codice riceve un oggetto `File`:

- `file.name` è il nome semplice del file.
- `file.text` è il contenuto come testo UTF-8. Un segno d'ordine dei byte all'inizio viene tolto.
  Ciò che non è UTF-8 solleva `ParameterError`.
- `file.data` sono i byte, `file.size` il loro numero e `file.sha256` il loro hash.

La misura tiene una copia del file nella cartella `inputs/` della sua cartella, e la registrazione
tiene l'hash. Non apri nulla sul disco: il file è quello che è stato scelto, con gli stessi byte nel
controllo, nella conferma e nella misura.

Leggere il file, e che cosa significano le sue righe, è codice tuo: l'SDK non conosce il CSV.
L'esperimento degli impulsi ha una breve funzione per farlo, e la usa nel suo controllo qui sotto.

## Un controllo tuo {#check}

`min`, `max` e `choices` di un `Param` controllano un campo alla volta. Per controllare i campi uno
contro l'altro, o il contenuto di un file, dai all'esperimento una funzione `check`. Riceve il
modulo, con ogni parametro, i ruoli scelti e le loro impostazioni, e restituisce i problemi, ognuno
legato a un campo.

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulses/pulses.py:check"
```

- Restituisci un dizionario le cui chiavi sono campi e i cui valori sono il messaggio, oppure `None`
  (o un dizionario vuoto) se tutto va bene.
- `form.field("voltages")` nomina un parametro. `pick.field()` nomina il canale del ruolo e
  `pick.field("use")` una sua impostazione.
- Un messaggio è un testo, o un testo per lingua.

Lo sweep lock-in controlla le sorgenti una contro l'altra. Questo è l'inizio della sua funzione:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:check-axes"
```

Il resto della funzione fa lo stesso per l'asse esterno, poi controlla l'armonica rispetto alla
frequenza e finisce con `return problems`.

Il modulo mostra i problemi come mostra un numero fuori intervallo, sul campo, e **Avvia**{.ui}
resta spento finché non spariscono. Se la tua funzione solleva un errore, il modulo mostra l'errore
e anche **Avvia**{.ui} resta spento.

Il controllo gira nel worker del plugin, quindi è codice tuo e mai dell'app. Gira in secondo piano
mentre l'utente scrive, quindi tienilo veloce. Gira di nuovo, con gli stessi valori, quando la
misura parte: l'utente non può avviare una misura che il tuo controllo rifiuta.

## Prima di questa misura {#confirm}

Certe misure meritano un'ultima occhiata: quali livelli verranno applicati, quanti punti, quanto
tempo, quali uscite si accendono. Dai all'esperimento una funzione `confirm` che restituisce un
breve riepilogo, un elenco di righe:

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulses/pulses.py:summary"
```

Allora **Avvia**{.ui} del modulo apre **Prima di questa misura**{.ui} con il riepilogo, **Avvia**{.ui}
e **Annulla**{.ui}. <kbd>Invio</kbd> da solo non conferma: conferma <kbd>Ctrl ↵</kbd>.

- Una riga è un testo, o un testo per lingua.
- La tua funzione riceve lo stesso modulo di `check`, che ha già superato il controllo.
- Una misura aggiunta alla coda mostra il suo riepilogo quando viene aggiunta. Una serie mostra un
  solo riepilogo per tutte le sue misure, e la coda non si ferma più per questo.
- La registrazione della misura conserva il riepilogo.

Un esperimento senza `confirm` parte subito, come prima.

Colleghi tutte e due nel decoratore, come fa la dichiarazione degli impulsi qui sopra con
`check=check` e `confirm=summary`.

Avanti: [colonne e grafici dai parametri](layout.md).
