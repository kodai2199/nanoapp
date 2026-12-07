# First run

NanoApp keeps your work in four levels: a **user**, a **project**, a **bench** and its **runs**. You make the first two
now. The [bench](bench.md) comes next.

The first time you start NanoApp the screen is called **Welcome to NanoApp**{.ui}. It says **Three steps to your first run.**
and lists them: **Add yourself**{.ui}, **Make a project**{.ui} and **Set up the bench**{.ui}.

![The welcome screen](../assets/pictures/start-empty.png)

## Choose or make a user {#user}

A user is who is measuring. Each user has their own projects and settings, and their runs are kept in a folder of their own.

1. Press **New user**{.ui}, or press <kbd>Ctrl U</kbd>.
2. Type your name in **Name**{.ui}. The field suggests "For example Anna Rossi".
3. Press **Create**{.ui}, or press <kbd>↵</kbd>.

NanoApp chooses the new user at once and shows their projects.

![The New user dialog](../assets/pictures/new-user.png)

A name needs at least one letter or digit. If a user of that name exists already (capital letters do not count), NanoApp says so; choose another name.

NanoApp does not choose a user for you: when there is at least one, it opens on **Who is measuring?**{.ui}, a card for each
user. The one used last is selected and tagged **Last used**{.ui}. Press <kbd>↵</kbd>, press <kbd>Space</kbd> or click a card
to choose that user and see their projects; move between the cards with the arrow keys. To add another person, press the
**New user**{.ui} card or <kbd>Ctrl U</kbd>.

![Who is measuring](../assets/pictures/users.png)

To come back to this screen, press <kbd>Esc</kbd> on the projects, press **Switch user**{.ui} beside **Open**{.ui}, or
choose **Switch user**{.ui} in the finder (<kbd>Ctrl K</kbd>). The user you left is selected again.

Once a user is chosen, and while you are not inside a project, the side bar lists every user under **Who is measuring?**{.ui}.
Click a user, or move to one with <kbd>↑</kbd> <kbd>↓</kbd> and press <kbd>↵</kbd>, to see their projects; it changes user
at once. To add another person, press **New user**{.ui} again.

Each user in the list has a menu (the three dots, or a right click). It offers **Show in the file manager**{.ui} and
**Move to trash**{.ui}. The trash entry sends the user's whole folder, runs included, to your system's trash. NanoApp asks
first, and tells you how many runs the folder holds. It never deletes anything outright.

## Make a project {#project}

A project is one line of work. It holds its bench and every run you make in it, together in one folder. Make one for each
study, for example "Transfer curves".

1. Press **New project**{.ui}, or press <kbd>Ctrl N</kbd>.
2. Type a name in **Name**{.ui}.
3. Press **Create**{.ui}, or press <kbd>↵</kbd>.

The new project appears as a card, with its number of runs and the date of the last one. Create does not open the project: it
selects the new card. Press <kbd>↵</kbd> or click the card to open it (see [Open a project](#open)). A name needs at least one letter or digit, cannot hold a slash or a backslash, and
cannot repeat the name of another project of the same user.

![The projects of a user](../assets/pictures/start.png)

## Open a project {#open}

Click a project's card, or move to it with the arrow keys and press <kbd>↵</kbd>. The screen shows the project's
**Overview**{.ui}.

The Overview is the project itself, not a fourth section. Under the project's name, a line says how many runs it holds and
when the last was. Three cards follow, **Bench**{.ui}, **Experiments**{.ui} and **Runs**{.ui}, in the order you work, each with its
state and its main action: **Open bench**{.ui}, **Use these values**{.ui} or **Choose experiment**{.ui}, **Open runs**{.ui}.
The button at the top right does the next step, and so does <kbd>↵</kbd>: for example **Run Transfer curve again**
opens that experiment's page with the values of the last run and the focus on **Start**{.ui}. Move between the cards with
<kbd>←</kbd> <kbd>→</kbd>.

![The Overview of a project](../assets/pictures/overview.png)

A project with no run yet shows the same cards as a checklist: **Set up the bench**{.ui}, **Pick an experiment**{.ui} and
**Your runs appear here**{.ui}. The step to do is lit; the others wait.

![The Overview of a new project](../assets/pictures/overview-new.png)

Cards are sorted by when you last opened them, and the card you used last is marked **Last opened**{.ui}. With many
projects, press <kbd>/</kbd> and type in **Find a project**{.ui}; the cards that do not match go away. Press <kbd>Esc</kbd>
to clear the filter.

A project's own menu (the three dots, or a right click) has **Open**{.ui}, **Rename…**{.ui} (<kbd>F2</kbd>),
**Show in the file manager**{.ui} and **Move to trash**{.ui} (<kbd>Del</kbd>). You can rename a project only while it is
not open. Like a user, a project goes to the system's trash, not out of existence.

Inside a project the side bar shows three sections under **In this project**{.ui}: **Bench**{.ui} (<kbd>1</kbd>),
**Experiments**{.ui} (<kbd>2</kbd>) and **Runs**{.ui} (<kbd>3</kbd>). The last row of the side bar goes back: inside a section it
reads **Overview**{.ui} and takes you to the Overview; on the Overview it reads **All projects**{.ui} and leaves the project.
<kbd>Esc</kbd> does the same one step at a time: from an experiment's page to the list of experiments, and from an open run
in Runs to the list of runs (then it clears a selection and the filter); from the Bench, the list of experiments and the list of
runs to the Overview; and from the Overview out of the project. The crumb **Project: …** above the title also returns to the
Overview. If an instrument is not at zero volts when you leave the project, NanoApp brings it to zero first and shows
you that it is doing so; see [All outputs to 0 V](bench.md#zero).

A project does not have to open on its Overview. Right click **Bench**{.ui}, **Experiments**{.ui} or **Runs**{.ui} in the side bar and
choose **Open this when a project opens**{.ui}, or choose **When a project opens**{.ui} in [Settings](settings.md#general). The choices
are **Overview**{.ui}, **Bench**{.ui}, **Experiments**{.ui}, **Runs**{.ui} and **The section I left**{.ui}. Each user has their own choice.

If you forget how the pieces fit, press the **?** button in the side bar (<kbd>F1</kbd>). **Help**{.ui} explains them in
five lines and lists the keys of the screen you are on. Its **Open guide**{.ui} button opens this guide at the page for
that screen.

Next: [set up the bench](bench.md).
