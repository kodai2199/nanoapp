# First run

NanoApp keeps work on three levels: a **user**, a **project** and its **runs**. The [instruments](instruments.md) belong to the computer and
serve all of them. A first run needs a user, a project and an instrument.

The first start opens **Welcome to NanoApp**{.ui}. **Three steps to your first run.** lists them: **Add yourself**{.ui},
**Make a project**{.ui} and **Set up the instruments**{.ui}.

![The welcome screen](../assets/pictures/start-empty.png)

## Say who is measuring {#user}

Each user has their own projects and settings, and their runs live in a folder of their own.

1. Press **New user**{.ui} (<kbd>Ctrl U</kbd>).
2. Type a name in **Name**{.ui}. It needs a letter or a digit, and may not repeat another user's (capitals do not count).
3. Press **Create**{.ui} (<kbd>↵</kbd>).

The new user is chosen at once and the projects open.

![The New user dialog](../assets/pictures/new-user.png)

With at least one user, NanoApp starts on **Who is measuring?**{.ui}, a card for each user. The one used last is selected and
tagged **Last used**{.ui}. <kbd>↵</kbd>, <kbd>Space</kbd> or a click chooses a card; the arrow keys move between cards.

![Who is measuring](../assets/pictures/users.png)

To change user, press <kbd>Esc</kbd> on the projects, press **Switch user**{.ui} beside **Open**{.ui}, or choose it in the finder
(<kbd>Ctrl F</kbd>). Out of a project, the side bar also lists every user under **Who is measuring?**{.ui}: click one, or
move with <kbd>↑</kbd> <kbd>↓</kbd> and press <kbd>↵</kbd>.

The menu of a user (three dots, or right-click) has **Show in the file manager**{.ui} and **Move to trash**{.ui}. The trash takes the
whole folder, runs included, into the system's trash, after asking and saying how many runs it holds. NanoApp never deletes
anything outright.

## Make a project {#project}

A project is a line of work: its instruments and every run made in it, in one folder. Make one for each study, for example "Transfer curves".

1. Press **New project**{.ui} (<kbd>Ctrl N</kbd>).
2. Type a name in **Name**{.ui}. It needs a letter or a digit, no slash or backslash, and may not repeat another project of the same user.
3. Press **Create**{.ui} (<kbd>↵</kbd>).

The project appears as a card with its number of runs and the date of the last one. **Create**{.ui} selects the card without
opening it.

![The projects of a user](../assets/pictures/start.png)

## Open the project {#open}

Click the card, or move to it with the arrow keys and press <kbd>↵</kbd>. The project opens on its **Overview**{.ui}.

The Overview is the project itself, not a fourth section. A line under the name gives the number of runs and when the last one
was. Three cards follow, **Instruments**{.ui}, **Experiments**{.ui} and **Runs**{.ui}, in the order of work, each with its state
and its main action: **Open instruments**{.ui}, **Use these parameters**{.ui} or **Choose experiment**{.ui}, **Open runs**{.ui}. The button at top right does the next
step, and so does <kbd>↵</kbd>: **Open Transfer curve**, for instance, opens that experiment with the parameters of its last run and
the focus on **Start**{.ui}. <kbd>←</kbd> <kbd>→</kbd> move between the cards. Each card is a short summary: **Instruments**{.ui} says how many instruments are connected and how many channels they have, **Experiments**{.ui} names the last experiment with its state and lists the latest three, each with the day it last ran, and **Runs**{.ui} lists the latest three runs. The instruments, their channels and the parameters are in their own sections.

![The Overview of a project](../assets/pictures/overview.png)

A project with no run shows the same cards as a checklist, **Set up the instruments**{.ui}, **Pick an experiment**{.ui} and
**Your runs appear here**{.ui}. The step to take is lit; the others wait.

![The Overview of a new project](../assets/pictures/overview-new.png)

Cards are sorted by last opening, and the last one used carries **Last opened**{.ui}. With many projects, <kbd>F3</kbd> filters them
by name in **Find a project**{.ui}, and <kbd>Esc</kbd> clears the filter.

??? note "Details: the project menu, the side bar and where a project opens"
    The menu of a project (three dots, or right-click) has **Open**{.ui}, **Rename…**{.ui} (<kbd>F2</kbd>),
    **Show in the file manager**{.ui} and **Move to trash**{.ui} (<kbd>Del</kbd>). Rename only works while the project is closed. A
    project goes to the system's trash, like a user.

    Inside a project the sidebar has three numbered steps: **Instruments**{.ui} (<kbd>1</kbd>), **Experiments**{.ui} (<kbd>2</kbd>) and **Runs**{.ui}
    (<kbd>3</kbd>) under **In this project**{.ui} (see [The window and its steps](#window)). Its last row goes back: **Overview**{.ui} from a section, **All projects**{.ui}
    from the Overview. <kbd>Esc</kbd> does the same one step at a time (the chain is in [Keys](keys.md#by-screen)). If an
    instrument is not at zero volts when the project closes, NanoApp brings it to zero first; see
    [All outputs to 0 V](instruments.md#zero).

    A project opens on the Overview. To change that, right-click **Instruments**{.ui}, **Experiments**{.ui} or **Runs**{.ui} in the side
    bar and choose **Open this when a project opens**{.ui}, or set **When a project opens**{.ui} in
    [Settings](settings.md#general): **Overview**{.ui}, **Instruments**{.ui}, **Experiments**{.ui}, **Runs**{.ui} or **The section I left**{.ui}.
    Each user has their own choice.

## The window and its steps {#window}

When the app opens, the logo shows in the main window itself, never in a second one, while NanoApp loads its settings, plugins
and screens; the busy logo (the animated mark that replaces plain spinners) runs beside it, and the screens then appear in the
window already built. The text on this first view never changes.

Inside a project the sidebar shows the three steps of the work, **numbered**, each with a one-line purpose:

| Step | Purpose |
|---|---|
| **1 Instruments** | What is connected |
| **2 Experiments** | Set up and measure |
| **3 Runs** | Results and notes |

Below about 1100 px the sidebar folds to the three icons (hover for the name). Every page reads from top to bottom in the order of the
work, and keeps its status in the title line, in the same place on every page: chips beside the page title, and the main
buttons at the right.

While the [runs queue](run.md#queue-where) holds anything, a line under the three steps says so ("Runs queue · 2 of 5"), and the same
list opens from a chip in the title line. A click on either opens the list.

The window is designed and tested at three sizes: 1024 × 768 (the smallest the window can be), 1280 × 800 and 2560 × 1440. Text
keeps its size; extra room goes to the plot.

## Run without instruments {#simulated}

With no hardware at hand, the instruments can add a simulated source meter and the whole path from instruments to plot works with it. The instruments
page says how to turn them on ([simulated instruments](instruments.md#simulated)). Where the work is kept: [Data folder](settings.md#data-folder).

The **?** button in the side bar (<kbd>F1</kbd>) opens **Help**{.ui}: the keys of the current screen, and **Open guide**{.ui} for
its page here.

Next: [set up the instruments](instruments.md).
