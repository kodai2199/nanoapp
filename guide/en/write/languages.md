# Labels in languages

Any text the app shows can be plain text, shown in every language, or one text per language. The app picks the
user's language. Write the English text in the declaration and the translations in one file, `strings.toml`, next to
`pyproject.toml`.

The IV curve of [your first experiment](first-experiment.md) has no `strings.toml`, so it reads in English in
every language; the table [below](#strings) gives it its Italian. The output curve of
[Stop, Pause and time](pacing.md#sweep) ships with one, in `plugins/fet-sweeps/strings.toml`.

## The strings table {#strings}

`strings.toml` has one table per language and declaration, named `[<language>."<entry>"]`, where the entry is the one
listed in `entries` (`"iv_curve:iv_curve"`). Inside it:

```toml
[it."iv_curve:iv_curve"]
name = "Curva IV"
params.start = { label = "Tensione iniziale", help = "Tensione del primo punto." }
params.stop = { label = "Tensione finale", help = "Tensione dell'ultimo punto." }
params.points = { label = "Punti", help = "Quante tensioni misurare, la prima e l'ultima comprese." }
columns.v = "Tensione"
columns.i = "Corrente"
```

| Key | Translates |
| --- | --- |
| `name` | the `name` of the declaration |
| `params.<argument>` | the label of a parameter, or `{ label, help, choices.<value> }` for its label, its help and the label of each choice |
| `columns.<column>` | the label of a column |
| `roles.<role>` | the label of a role, or `{ label, help }` |
| `headings.<heading>` | a heading, named by its English text |

A translation needs the text it translates. A parameter without a `label` shows its argument's name made readable
(`vg_start` shows as "Vg start"), and that is the English text; give the other texts (`help`, a role's `label`) in the
declaration, or in the table under `[en."<entry>"]`, which holds long English helps without crowding the function.
`sync` merges the table into the manifest, which carries one text per language, so the app is not told anything new.

`sync` and `check` refuse a table that is wrong, and the line names the file and the key:

```text
/home/ada/transfer-curve/strings.toml: [it."transfer_curve:transfer_curve"] params: 'vg_strat' names nothing declared; the nearest param is 'vg_start'
```

- A key that names nothing declared: an entry, argument, column, role, heading or choice that the declaration does not
  have. The line gives the nearest name.
- The same text given twice: the `it` label of a parameter written in the declaration and in the table. Keep one.

A plugin with only English works in every language, in English. A unit is not translated: `"V"` is `"V"` everywhere.

## Inline tables {#labels}

Every text in a declaration also takes a table, `{"en": "Voltage", "it": "Tensione"}`, with the app's short codes
`en` and `it`: `name`, `label`, `help`, `choice_labels`, a `Heading(...)` heading. A language given inline cannot be given
again in `strings.toml`. The strings table does not reach the texts of the code itself, which stay inline:

- `label` and `field_labels` of a kind of your own, and the `label` of a `Map(...)`.
- The messages returned by your `check`, and the lines of your `confirm` ([The form](form.md)).

## The "en" text is required {#en-required}

`"en"` is shown when the user's language is not in the table. An inline table without it is refused when the file
loads, so `sync` ends with one `error:` line:

```text
error: /tmp/transfer-curve/pyproject.toml: entry 'transfer:transfer' cannot be imported (DeclarationError: transfer.py:8: the experiment's name: the "en" text is required (the one shown when a language is missing), for example {"en": "Transfer curve"}; got languages it)
```

The line gives the plugin's `pyproject.toml`, the entry, the file and line in your code, and what to write.
`check` prints the same line without `error:` and exits 1; `testing.check_plugin()` fails and lists it. An empty name,
a text that is not a string and an empty language code are refused too, each naming its field.

After changing `strings.toml`, close NanoApp and open it again. The texts are part of the manifest: run `sync`
before you share the plugin, before `nanoapp run` and before its tests. `check`
fails until you do.
