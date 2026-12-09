# Il modulo

!!! abstract "In breve"
    Il modulo si disegna dalle dichiarazioni `Param`, senza codice di finestra. `group` ordina i campi sotto
    un titolo, `when` mostra un campo solo quando serve, `choice_labels` dà un nome alle scelte, un parametro
    `File` prende un file. Due funzioni facoltative, `check` e `confirm`, controllano i campi uno rispetto
    all'altro e riassumono la misura prima dell'avvio. Firme: [riferimento delle API](api.md).

## Raggruppare i campi {#groups}

Dando a ogni `Param` un `group`, il modulo mette i campi sotto un titolo, nell'ordine in cui sono scritti.
Lo sweep lock-in ha un gruppo **Reference** e un gruppo **Timing**:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:declaration"
```

`group="Reference"` è un titolo semplice: un testo, o un testo per lingua. Un gruppo scritto come testo parte
aperto. `Group(testo, folded=True)` lo fa partire chiuso, come un titolo con **Mostra altro**{.ui}
(**Mostra meno**{.ui} una volta aperto). Va bene per le impostazioni che la maggior parte degli utenti non
tocca.

```python
--8<-- "packages/nanoapp-sdk/tests/test_group_folded.py:folded"
```

Tutti i campi che nominano lo stesso gruppo devono concordare su `folded`, altrimenti il file viene rifiutato
al caricamento. `Group` vale anche per le impostazioni di un ruolo e per un `File`.

## Mostrare un campo solo quando serve {#when}

`when=(altro, valore)` mostra un campo solo finché un altro campo ha quel valore; `when=(altro, [a, b])` lo
mostra per uno qualsiasi dei due. Le impostazioni di una sorgente lo usano:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:settings"
```

"Valore" compare per una sorgente fissa; "Inizio", "Fine" e "Punti" per un asse. `altro` è un campo dello
stesso modulo o della stessa classe `Settings`.

Un campo nascosto non viene controllato, non viene registrato nella misura e non viene offerto a una serie:
un valore sbagliato lì dentro non può fermare la misura. La funzione riceve `None` per un parametro nascosto;
un'impostazione nascosta non ha alcun attributo, quindi va letta solo con la stessa condizione.

## Dare un nome alle scelte {#choice-labels}

Un parametro `str`, `int` o `float` con `choices` mostra le scelte come elenco, ciascuna come il proprio
valore. `choice_labels` dà ad alcune un nome leggibile: un testo, o un testo per lingua (`"en"` obbligatorio).
Le chiavi sono le scelte; una scelta omessa si mostra come il suo valore.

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

L'etichetta è solo ciò che si vede: la funzione riceve, e la misura registra, la scelta stessa.
`choice_labels` richiede `choices` e ogni chiave deve essere una di esse. Vale anche per le impostazioni di
un ruolo; per dare un nome a una lettura, a un limite o a un'impostazione di un tipo, vedere
[Un tipo tutto proprio](driver.md#own-kind).

## Prendere un file come parametro {#files}

Si annota il parametro `File` e si indicano i suffissi accettati e la dimensione massima in kilobyte. Un
`File` non ha valore predefinito.

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulses/pulses.py:declaration"
```

I `suffixes` sono in minuscolo e iniziano con un punto. `max_kb` vale 512 se non indicato e al massimo 1024;
un file più grande viene rifiutato.

Il modulo mostra **Scegli…**{.ui} e il nome del file. Il file si legge quando viene scelto. Se poi cambia sul
disco, il modulo segnala "è cambiato sul disco" e offre **Rileggi**{.ui}; finché non lo si preme non cambia
nulla, quindi la misura usa esattamente i byte che il controllo ha visto. La misura tiene una copia nella
cartella `inputs/` della propria cartella e la registrazione tiene l'hash. La funzione non apre nulla sul
disco.

La funzione riceve un `File`:

| Attributo | Contenuto |
|---|---|
| `file.name` | Il nome semplice del file. |
| `file.text` | Il contenuto come testo UTF-8, senza il segno d'ordine dei byte. Ciò che non è UTF-8 solleva `ParameterError`. |
| `file.data`, `file.size`, `file.sha256` | I byte, il loro numero e il loro hash. |

L'SDK non interpreta CSV né altro: leggere le righe è codice ordinario del plugin. L'esperimento degli
impulsi ha una breve funzione per farlo e la usa nel proprio controllo.

## Controllare i campi uno rispetto all'altro {#check}

`min`, `max` e `choices` controllano un campo alla volta. Per più campi insieme, o per il contenuto di un
file, si dà all'esperimento una funzione `check`. Riceve il modulo (ogni parametro, i ruoli scelti e le loro
impostazioni) e restituisce i problemi, ciascuno legato a un campo:

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulses/pulses.py:check"
```

- Si restituisce un dizionario da campo a messaggio, oppure `None` (o un dizionario vuoto) se tutto va bene.
  Un messaggio è un testo, o un testo per lingua.
- `form.field("voltages")` nomina un parametro, `pick.field()` il canale di un ruolo, `pick.field("use")` una
  sua impostazione.

Lo sweep lock-in controlla le sorgenti tra loro. L'inizio della sua funzione:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:check-axes"
```

Il resto fa lo stesso per l'asse esterno, controlla l'armonica rispetto alla frequenza e termina con
`return problems`.

I problemi compaiono sul campo, come per un numero fuori intervallo, e **Avvia**{.ui} resta spento finché non
spariscono. Se la funzione solleva un errore, il modulo mostra l'errore e **Avvia**{.ui} resta spento
ugualmente.

Il controllo gira nel worker del plugin, in secondo piano mentre l'utente scrive, quindi deve essere veloce.
Gira di nuovo con gli stessi valori quando la misura parte: una misura rifiutata dal controllo non può
partire. Per provarlo senza l'app, vedere `testing.check` in [Collaudo](testing.md).

## Riassumere prima della misura {#confirm}

Si dà all'esperimento una funzione `confirm` che restituisce un elenco di righe (livelli applicati, punti,
durata, uscite che si accendono):

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulses/pulses.py:summary"
```

**Avvia**{.ui} apre allora **Prima di questa misura**{.ui} con il riepilogo, **Avvia**{.ui} e
**Annulla**{.ui}; conferma <kbd>Ctrl ↵</kbd>, non <kbd>Invio</kbd> da solo. Una riga è un testo, o un testo
per lingua. La funzione riceve lo stesso modulo di `check`, già superato, e la registrazione della misura
conserva il riepilogo. Un esperimento senza `confirm` parte subito.

??? note "Dettagli: coda e serie"
    Una misura aggiunta alla coda mostra il riepilogo al momento dell'aggiunta. Una serie mostra un solo
    riepilogo per tutte le sue misure, e la coda non si ferma più per questo.

Entrambe le funzioni si collegano nel decoratore, come fa la dichiarazione degli impulsi qui sopra con
`check=check` e `confirm=summary`.

Avanti: [colonne e grafici dai parametri](layout.md).
