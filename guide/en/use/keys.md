# Keys

!!! abstract "At a glance"
    The status line shows the keys of the screen in front; <kbd>F1</kbd> lists them in **Help**{.ui}. <kbd>Ctrl F</kbd> opens
    the finder anywhere and <kbd>F3</kbd> goes to the screen's filter or find field. On macOS <kbd>Ctrl</kbd> is
    <kbd>⌘</kbd> (Command); this page writes <kbd>Ctrl</kbd>.

## Everywhere {#everywhere}

| Keys | What they do |
|---|---|
| <kbd>Ctrl F</kbd> | Open the finder: type to find a user, a project, a run or a command (pause, stop, add to queue, run the queue, export, open an experiment). <kbd>↑</kbd> <kbd>↓</kbd> choose, <kbd>↵</kbd> goes, <kbd>Esc</kbd> closes. |
| <kbd>Ctrl ,</kbd> | Open **Settings**{.ui}. |
| <kbd>F1</kbd> | Open **Help**{.ui}, with the keys of the screen you are on. |
| <kbd>Esc</kbd> | Close the dialog or sheet that is open; otherwise go back one step. |
| <kbd>Tab</kbd> | Move to the next field or button. |
| <kbd>Ctrl .</kbd> | Stop the run, while the bar of the running experiment is at the top of the window. |

With no field focused and no dialog open, typing a letter or digit opens the finder with it already typed. Inside a project the
digits <kbd>1</kbd> <kbd>2</kbd> <kbd>3</kbd> and the letters a screen uses (<kbd>A</kbd>, <kbd>C</kbd>, <kbd>D</kbd>,
<kbd>H</kbd>, <kbd>L</kbd>) are keys instead.

Inside a project, these work on every section:

| Keys | What they do |
|---|---|
| <kbd>1</kbd> <kbd>2</kbd> <kbd>3</kbd> | Go to **Instruments**{.ui}, **Experiments**{.ui} or **Runs**{.ui}. |
| <kbd>Ctrl 1</kbd> <kbd>Ctrl 2</kbd> <kbd>Ctrl 3</kbd> | The same, also while typing in a field. |
| <kbd>Esc</kbd> or <kbd>Alt ←</kbd> | Go back one level: from an experiment's page to the list of experiments, from an open run to the list of runs; from the Instruments and from the lists, to the Overview; from the Overview, out of the project. |
| <kbd>Ctrl I</kbd> | Add an instrument. |

The last row of the side bar does what <kbd>Esc</kbd> does: **Overview**{.ui} from a section, **All projects**{.ui} from the Overview.

## Screen by screen {#by-screen}

### Who is measuring {#keys-users}

| Keys | What they do |
|---|---|
| <kbd>←</kbd> <kbd>→</kbd> <kbd>↑</kbd> <kbd>↓</kbd> | Move between the cards. |
| <kbd>↵</kbd> <kbd>Space</kbd> | Choose the user. |
| <kbd>Ctrl U</kbd> | New user. |
| <kbd>Del</kbd> | Move the user to the trash. NanoApp asks first. |

### The projects {#keys-start}

| Keys | What they do |
|---|---|
| <kbd>Ctrl U</kbd> | New user. |
| <kbd>Ctrl N</kbd> | New project. |
| <kbd>←</kbd> <kbd>→</kbd> <kbd>↑</kbd> <kbd>↓</kbd> | Move between the cards. |
| <kbd>↵</kbd> | Open the project. On a user in the side bar, show their projects. |
| <kbd>F3</kbd> | Go to **Find a project**{.ui}. |
| <kbd>Esc</kbd> | Clear the filter; with no filter, switch user (back to **Who is measuring?**{.ui}). |
| <kbd>F2</kbd> | Rename the project (it must not be open). |
| <kbd>Del</kbd> | Move the project, or the user in the side bar, to the trash. NanoApp asks first. |

### The overview {#keys-overview}

| Keys | What they do |
|---|---|
| <kbd>←</kbd> <kbd>→</kbd> | Move between the cards (<kbd>↑</kbd> <kbd>↓</kbd> when they are stacked in a narrow window). |
| <kbd>↵</kbd> | The next step, for example **Open Transfer curve**. |
| <kbd>1</kbd> <kbd>2</kbd> <kbd>3</kbd> | Go to **Instruments**{.ui}, **Experiments**{.ui} or **Runs**{.ui}. |
| <kbd>Esc</kbd> | Leave the project, back to its projects. |

### The instruments {#keys-instruments}

| Keys | What they do |
|---|---|
| <kbd>Ctrl I</kbd> | Add an instrument. |
| <kbd>←</kbd> <kbd>→</kbd> <kbd>↑</kbd> <kbd>↓</kbd> | Move between the instrument cards. |
| <kbd>↵</kbd> | On the empty slot, add an instrument. On an instrument that answers, its menu. On one that does not, connect it. |
| <kbd>Del</kbd> | Remove the instrument from this PC. |
| <kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd> | On a channel in the list of a role, move it up or down. |
| <kbd>Tab</kbd> | Next field, in the cards of the roles and in the sheets. |
| <kbd>↵</kbd> | In a field, save the value. On a button, press it. |
| <kbd>Esc</kbd> | Stop a channel that is going to a value. Otherwise close the sheet, or go to the Overview. |

In the **Add instrument**{.ui} sheet, <kbd>↑</kbd> <kbd>↓</kbd> move through the list, <kbd>↵</kbd> chooses and <kbd>Esc</kbd> closes.
In the list of channels of a role it is the same.

### The experiments {#keys-experiments}

| Keys | What they do |
|---|---|
| <kbd>←</kbd> <kbd>→</kbd> <kbd>↑</kbd> <kbd>↓</kbd> | Move between the cards. |
| <kbd>↵</kbd> | Open the experiment, or prepare its plugin the first time. |
| <kbd>F3</kbd> | Go to **Filter experiments**{.ui}. <kbd>Esc</kbd> clears it, then returns to the list. |
| <kbd>D</kbd> | The details of a plugin that cannot be opened. |
| <kbd>C</kbd> | With the details of a plugin whose SDK is too old open: **Copy**{.ui} the lines it gives. |

### A run {#keys-run}

| Keys | What they do |
|---|---|
| <kbd>Ctrl ↵</kbd> | Start. |
| <kbd>Ctrl Shift ↵</kbd> | Add the form to the queue. |
| <kbd>Space</kbd> | While a run goes: pause, or resume, also with a button in focus (<kbd>↵</kbd> presses it). It never presses **Start**{.ui} or **Stop**{.ui}, run going or not. Pause is not offered in a text field, a dialog or a menu. A switch or a check box then takes <kbd>↵</kbd>. |
| <kbd>Ctrl .</kbd> | Stop. |
| <kbd>Ctrl E</kbd> | After a run, export it. |
| <kbd>Esc</kbd> | Back to the list of experiments. |
| <kbd>Alt 1</kbd> to <kbd>Alt 9</kbd> | Show the first to ninth plot, when the experiment has more than one. |
| <kbd>←</kbd> <kbd>→</kbd> | On the plot, read the previous or next point. <kbd>Home</kbd> and <kbd>End</kbd> go to the first and last. |
| <kbd>L</kbd> | On the plot, logarithmic scale. |
| <kbd>Shift L</kbd> | On a plot that offers it, logarithmic horizontal axis. |
| <kbd>↑</kbd> <kbd>↓</kbd> | On a plot with several curves, move the reading to the previous or next curve. |
| <kbd>←</kbd> <kbd>→</kbd> <kbd>↑</kbd> <kbd>↓</kbd> | On a map, move the reading from cell to cell. <kbd>Home</kbd> and <kbd>End</kbd> go to the first and last column, <kbd>Esc</kbd> lets go. |
| <kbd>Space</kbd> <kbd>↵</kbd> | On the legend, hide or show the curve (<kbd>↑</kbd> <kbd>↓</kbd> choose it). While a run goes, only <kbd>↵</kbd>: <kbd>Space</kbd> pauses. |
| <kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd> | In the queue, move the entry. <kbd>Del</kbd> removes it, <kbd>↵</kbd> takes it back into the form. |
| <kbd>Shift</kbd> click, <kbd>Ctrl</kbd> click | In the queue, choose several runs. <kbd>Shift ↑</kbd> <kbd>Shift ↓</kbd> extend the choice, <kbd>Ctrl A</kbd> takes every waiting run. |
| <kbd>S</kbd> | On an entry of the queue, **Repeat as a series…**{.ui} (the chosen runs, or this one). See [Repeat queued runs as a series](run.md#series-repeat). |
| <kbd>H</kbd> | On an entry of the queue, hold before it: put a hold point just above, or take it away. |
| <kbd>Ctrl H</kbd> | While a queue runs, **Hold after this run**{.ui}; when it is set, **Undo**{.ui}. |
| <kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd> <kbd>Del</kbd> | On a hold point, move it up or down, or remove it. |
| <kbd>Ctrl ↵</kbd> | In **Notes**{.ui}, save them and start. |
| <kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd> <kbd>Del</kbd> | On a channel block of a list in the form, move it up or down, or remove it. |
| <kbd>Ctrl ↵</kbd> | In **Before this run**{.ui}, start the run. <kbd>↵</kbd> alone does not; <kbd>Esc</kbd> cancels. |
| <kbd>End</kbd> | In the log, go to the last line. <kbd>Ctrl C</kbd> copies the selected lines, <kbd>Ctrl A</kbd> selects all. |

### The runs {#keys-runs}

| Keys | What they do |
|---|---|
| <kbd>↑</kbd> <kbd>↓</kbd> <kbd>Page ↑</kbd> <kbd>Page ↓</kbd> <kbd>Home</kbd> <kbd>End</kbd> | Move between the rows. With <kbd>Shift</kbd>, extend the selection. |
| <kbd>←</kbd> | Go to the side bar. |
| <kbd>↵</kbd> | Open the run. |
| <kbd>F3</kbd> | Go to **Filter runs**{.ui}. |
| <kbd>A</kbd> | Switch between **This project**{.ui} and **All projects**{.ui}. Only when no text field has the focus. |
| <kbd>Ctrl A</kbd> | Select all the rows. |
| <kbd>Shift A</kbd> | **Analyse…**{.ui} the selected runs (or the current row), or the open run, if it is not measuring. See [Choose an analysis](analyse.md#analyse). |
| <kbd>C</kbd> | Compare two or more selected runs. <kbd>Esc</kbd> goes back to the list. See [Compare runs](analyse.md#compare). |
| <kbd>F2</kbd> | Edit the details of the run. |
| <kbd>Del</kbd> | Move the run, or the selected runs, to the trash. NanoApp asks first. |
| <kbd>Menu</kbd> or <kbd>Shift F10</kbd> | Open the menu of the row. |
| <kbd>Ctrl E</kbd> | In an open run, export it. |
| <kbd>Esc</kbd> | In an open run, back to the list (**All runs**{.ui}). |
