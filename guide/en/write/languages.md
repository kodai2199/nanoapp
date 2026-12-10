# Labels in languages

Any text the app shows can be plain text or a table with one text per language code. The app picks the
user's language.

- Plain text, `"Voltage"`, is shown in every language.
- A table, `{"en": "Voltage", "it": "Tensione"}`, uses the app's short codes: `en`, `it`.

The IV curve of [your first experiment](first-experiment.md) is written this way throughout.

## Where a table is accepted {#labels}

- `name` of `@experiment`, `@analysis` and `@driver`.
- `label` of a `Column(...)`, and of a `Map(...)`.
- `label`, `help` and `choice_labels` of a `Param(...)`.
- The text of a `Group(...)` heading ([The form](form.md#groups)).
- `label` and `help` of `Role(...)` and `Roles(...)`.
- `label` and `field_labels` of a kind of your own.
- The messages returned by your `check`, and the lines of your `confirm` ([The form](form.md)).

A unit is not translated: `"V"` is `"V"` everywhere. A text the same in every language needs no table. A label left
out is not an error: a parameter shows the name of its argument and a column the name you gave it, each made readable
(`vg_start` shows as "Vg start").

Give `label` and `help` of one parameter in the same languages, or an Italian reader sees an Italian label above an
English help. A plugin with only `"en"` works in every language, in English.

## The "en" text is required {#en-required}

`"en"` is shown when the user's language is not in the table. A table without it is refused when the file loads,
so `sync` ends with one `error:` line:

```text
error: /tmp/transfer-curve/pyproject.toml: entry 'transfer:transfer' cannot be imported (DeclarationError: transfer.py:8: the experiment's name: the "en" text is required (the one shown when a language is missing), for example {"en": "Transfer curve"}; got languages it)
```

The line gives the plugin's `pyproject.toml`, the entry, the file and line in your code, and what to write.
`check` prints the same line without `error:` and exits 1; `testing.check_plugin()` fails and lists it. An empty name,
a text that is not a string and an empty language code are refused too, each naming its field.

After changing a table, run `sync`: the tables are part of the manifest and the app reads the manifest. `check`
fails until you do.
