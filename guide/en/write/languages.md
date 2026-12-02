# Labels in several languages

The app shows your experiment in the language its user chose: the name of the experiment, the label
and the help of every parameter, the label of every column. You write each of these as one of two
things:

- A plain text, for example `"Voltage"`. The app shows it in every language.
- A table with one text per language code, for example `{"en": "Voltage", "it": "Tensione"}`.

The codes are the short codes of the app's languages: `en`, `it`. The IV curve of
[your first experiment](first-experiment.md) is written this way throughout.

## Label tables {#labels}

You can give a table in these places:

- `name` of `@experiment` and of `@driver`.
- `label` of a `Column(...)`.
- `label` and `help` of a `Param(...)`.

A unit is not translated: `"V"` is `"V"` everywhere.

The `"en"` text is required. It is the one the app shows when the user's language is not in your
table. A table without it is refused when the file is loaded. You see the error as soon as you run
`sync`: it ends with one line that starts `error:`.

```text
error: /tmp/transfer-curve/pyproject.toml: entry 'transfer:transfer' cannot be imported (DeclarationError: transfer.py:8: the experiment's name: the "en" text is required (the one shown when a language is missing), for example {"en": "Transfer curve"}; got languages it)
```

The path is the `pyproject.toml` of your plugin folder. Then comes the entry, the file and line
of the function in your code, and what to write. `check` finds the same fault and prints the same
line without the word `error:`; it exits 1. The test `testing.check_plugin()` fails and lists it.

A name that is empty, a text that is not a string and an empty language code are refused too, each
with a message that says which field it is.

A label you leave out is not an error. A parameter then shows the name of its argument, and a
column the name you gave it. Write a label as soon as the name is not what you would say aloud.

Some points to keep in mind:

- You can give only the languages you can write. A plugin with only `"en"` works in every language of
  the app, in English.
- A text that is the same in every language needs no table.
- Give `label` and `help` of a parameter in the same languages. If only the label has an Italian
  text, a user who reads Italian sees an Italian label above an English help.
- After you change a table, run `sync`: the tables are part of the manifest, and the app reads the
  manifest, not your code. `check` fails until you do.
