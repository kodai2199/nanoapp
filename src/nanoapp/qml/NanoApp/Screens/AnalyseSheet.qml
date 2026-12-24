pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// Analyse…: the analyses that fit the chosen runs. A search field (focused), "Suggested" first, then the rest under
// their plugin's name, a plugin past `fold` items folded, and one muted line saying how many more need columns the runs
// lack (it expands to say which). Up, Down, Enter and Esc work; typing filters; Enter chooses (`chosen(item)`).
AppDialog {
    id: root

    // The run folders analysed, and what `Analyses.offer` says of them.
    property var runIds: []
    property var offers: []
    // What the last refusal (a said problem) said (null: nothing): the words are made of it in the language of the day.
    property var said: null
    readonly property string error: AnalyseWords.say(root.said)
    // Typed words (case and accents ignored); the plugins whose folded items are shown; whether the unfit ones are listed.
    property string query: ""
    property var expanded: ({})
    property bool lackingShown: false
    // The entry (index of `entries`) that Enter takes; -1 when none.
    property alias current: list.current
    // How many analyses of a plugin show before the rest folds.
    readonly property int fold: 7
    readonly property int rowHeight: Theme.controlHeightLarge
    readonly property alias search: search
    readonly property alias list: list
    readonly property Item rows: list.list
    readonly property Item unusableRows: unusableRepeater
    readonly property alias emptyLine: emptyLine
    readonly property alias errorLine: errorLine
    readonly property alias cancelButton: cancelButton
    // The plugins that cannot be used now, as Experiments says them (`Experiments.offers` with a problem). None of
    // their analyses is in `offers`, and which held one is not known without reading it: each is shown.
    readonly property var unusable: Experiments.offers.filter(item => Messages.has(item.problem)
        && root.matches(item, root.plain(root.query).split(/\s+/).filter(w => w !== "")))
    readonly property var entries: root.build(root.offers, root.query, root.expanded, root.lackingShown)

    signal chosen(var item)

    function plain(text) {
        return String(text).toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "")  // lint-ok: a Unicode normal form, not shown
    }

    // Every typed word starts a word of the analysis' name or its plugin's (as the Runs filter does).
    function matches(item, words) {
        if (words.length === 0)
            return true
        const haystack = root.plain(item.name + " " + item.plugin).split(/[\s\-_:.]+/)
        return words.every(word => haystack.some(one => one.startsWith(word)))
    }

    // The rows of the list: headings, analyses ("item"), "fold" (the rest of a plugin) and the unfit ones.
    function build(offers, query, expanded, lackingShown) {
        const words = root.plain(query).split(/\s+/).filter(w => w !== "")
        const found = []
        const fits = offers.filter(item => item.fits && root.matches(item, words))
        const top = fits.filter(item => item.suggested || item.lastUsed)
        if (top.length > 0)
            found.push({ kind: "heading", text: qsTr("Suggested"), key: "heading:suggested" })  // lint-ok: the key heading:suggested of the list, not shown
        for (const item of top)
            found.push({ kind: "item", item: item, plugin: true, key: "item:" + item.ref })  // lint-ok: a key of the list, not shown
        const order = []
        const byPlugin = {}
        for (const item of fits) {
            if (item.suggested || item.lastUsed)
                continue
            if (!(item.plugin in byPlugin)) {
                byPlugin[item.plugin] = []
                order.push(item.plugin)
            }
            byPlugin[item.plugin].push(item)
        }
        order.sort((a, b) => root.plain(a) < root.plain(b) ? -1 : 1)
        for (const plugin of order) {
            const all = byPlugin[plugin]
            // a typed query shows every match: the user is already looking for one
            const open = words.length > 0 || expanded[plugin] === true || all.length <= root.fold
            found.push({ kind: "heading", text: plugin, key: "heading:" + plugin })  // lint-ok: a key of the list, not shown
            for (const item of open ? all : all.slice(0, root.fold))
                found.push({ kind: "item", item: item, plugin: false, key: "item:" + item.ref })  // lint-ok: a key of the list, not shown
            if (!open)
                found.push({ kind: "fold", plugin: plugin, hidden: all.length - root.fold, key: "fold:" + plugin })  // lint-ok: a key of the list, not shown
        }
        const lacking = offers.filter(item => !item.fits && root.matches(item, words))
        if (lacking.length > 0) {
            found.push({ kind: "lack", count: lacking.length, key: "lack" })
            if (lackingShown) {
                for (const item of lacking)
                    found.push({ kind: "lacking", item: item, key: "lacking:" + item.ref })  // lint-ok: a key of the list, not shown
            }
        }
        return found
    }

    function selectable(entry) {
        return entry.kind === "item" || entry.kind === "fold" || entry.kind === "lack"
    }

    // What a screen reader says of an entry.
    function entryName(entry) {
        return entry.kind === "heading" ? entry.text
            : entry.kind === "fold" ? qsTr("%n more", "", entry.hidden)
            : entry.kind === "lack" ? AnalyseWords.lackingLine(entry.count)
            : entry.item.name
    }

    // Takes the entry at `index` of `entries`: an analysis is chosen, a fold or the muted line opens.
    function take(index) {
        const entry = root.entries[index]
        if (!entry)
            return
        if (entry.kind === "item") {
            root.chosen(entry.item)
        } else if (entry.kind === "fold") {
            const next = Object.assign({}, root.expanded)
            next[entry.plugin] = true
            root.expanded = next
        } else if (entry.kind === "lack") {
            root.lackingShown = !root.lackingShown
        }
    }

    property bool asking: false
    // The key that opened the sheet (set before `ask`), while it is still held: its repeats are not text for the search.
    property int heldKey: 0

    // Opens for the runs in `folders`.
    function ask(folders) {
        root.runIds = folders
        root.said = null
        root.query = ""
        root.expanded = ({})
        root.lackingShown = false
        root.asking = true // `offer` says its refusal at once, before the sheet is open
        root.offers = Analyses.offer(folders)
        root.asking = false
        list.first()
        search.text = ""
        root.open()
    }

    // The analyses' names again, in the language now chosen, while the sheet is open: what was
    // typed, folded and highlighted stays.
    function relabel() {
        if (!root.opened)
            return
        const fresh = Analyses.offer(root.runIds)
        if (fresh.length > 0)
            root.offers = fresh
    }

    onQueryChanged: list.first()

    title: qsTr("Analyse %n run(s)", "", root.runIds.length)
    width: parent ? Math.min(Theme.finderWidth + Theme.space7, parent.width - Theme.space6 * 2) : Theme.finderWidth
    initialFocus: search.field

    Connections {
        target: Language
        function onLanguageChanged() { root.relabel() }
    }

    Connections {
        target: Analyses
        function onPluginsChanged() { root.relabel() }
        function onRefusedProblem(action, problem) {
            if (action === "offer" && (root.opened || root.asking))
                root.said = problem
        }
    }

    AppSearchField {
        id: search
        field.objectName: "analyseSearchInput"
        placeholderText: qsTr("Search the analyses")
        clearLabel: qsTr("Clear the search")
        Layout.fillWidth: true
        onTextChanged: root.query = search.text
        onAccepted: list.activate()
        field.Keys.onPressed: event => {
            // A key pressed again is no longer the one that opened the sheet.
            const held = event.isAutoRepeat && event.key === root.heldKey
            if (!event.isAutoRepeat)
                root.heldKey = 0
            if (held) {
                event.accepted = true
            } else if (event.key === Qt.Key_Up) {
                list.previous()
                event.accepted = true
            } else if (event.key === Qt.Key_Down) {
                list.next()
                event.accepted = true
            } else if (event.key === Qt.Key_PageUp || event.key === Qt.Key_PageDown) {
                list.move(event.key === Qt.Key_PageUp ? -6 : 6)
                event.accepted = true
            }
        }
    }

    AppChoiceList {
        id: list

        items: root.entries
        current: -1
        maxRows: 8
        rowHeight: root.rowHeight
        clickActivates: true
        visible: root.entries.length > 0
        selectable: entry => root.selectable(entry)
        nameOf: entry => root.entryName(entry)
        Accessible.name: qsTr("Analyses")
        Layout.fillWidth: true
        onActivated: index => root.take(index)

        rowContent: Component {
            Item {
                id: line

                property var entry
                property int index
                property bool picked
                readonly property string kind: entry.kind
                // The lacking rows only say what is missing; they take no click.
                readonly property bool hoverable: kind !== "heading" && kind !== "lacking"

                implicitHeight: kind === "heading" ? Theme.controlHeightSmall + Theme.space2
                    : kind === "lack" || kind === "fold" || kind === "lacking" ? Theme.controlHeight
                    : root.rowHeight

                HoverHandler {
                    id: hover

                    enabled: line.hoverable
                }

                Rectangle {
                    anchors.fill: parent
                    anchors.topMargin: line.kind === "heading" ? 0 : 1
                    visible: line.kind !== "heading"
                    radius: Theme.radiusMedium
                    color: line.picked ? Theme.surfaceSelected : hover.hovered ? Theme.surfaceHover : Theme.clear
                }

                AppLabel {
                    visible: line.kind === "heading"
                    text: line.entry.text ?? ""
                    role: "caps"
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.leftMargin: Theme.space3
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: Theme.space1
                }

                RowLayout {
                    visible: line.kind === "item"
                    anchors.fill: parent
                    anchors.leftMargin: Theme.space3
                    anchors.rightMargin: Theme.space3
                    spacing: Theme.space2
                    AppLabel {
                        text: line.kind === "item" ? line.entry.item.name : ""
                        role: "name"
                        font.weight: line.picked ? Theme.weightBold : Theme.weightRegular
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignVCenter
                    }
                    AppLabel {
                        visible: line.kind === "item" && line.entry.plugin
                        text: line.kind === "item" ? line.entry.item.plugin : ""
                        role: "detail"
                        Layout.alignment: Qt.AlignVCenter
                    }
                }

                AppLabel {
                    visible: line.kind === "fold" || line.kind === "lack"
                    text: line.kind === "fold" ? qsTr("Show %n more", "", line.entry.hidden)
                        : line.kind === "lack" ? AnalyseWords.lackingLine(line.entry.count) : ""
                    role: line.kind === "fold" ? "body" : "detail"
                    color: line.kind === "fold" ? Theme.accent : Theme.textMuted
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.leftMargin: Theme.space3
                    anchors.rightMargin: Theme.space3
                    anchors.verticalCenter: parent.verticalCenter
                }

                RowLayout {
                    visible: line.kind === "lacking"
                    anchors.fill: parent
                    anchors.leftMargin: Theme.space5
                    anchors.rightMargin: Theme.space3
                    spacing: Theme.space2
                    AppLabel {
                        text: line.kind === "lacking" ? line.entry.item.name : ""
                        role: "detail"
                        Layout.alignment: Qt.AlignVCenter
                    }
                    AppLabel {
                        text: line.kind === "lacking" ? AnalyseWords.lack(line.entry.item) : ""
                        role: "detail"
                        color: Theme.textFaint
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignVCenter
                    }
                }
            }
        }
    }

    Repeater {
        id: unusableRepeater
        model: root.unusable

        RowLayout {
            id: broken

            required property var modelData
            readonly property alias why: why
            readonly property alias again: again
            readonly property alias copy: copy

            spacing: Theme.space2
            Layout.fillWidth: true

            ColumnLayout {
                spacing: 0
                Layout.fillWidth: true

                AppLabel {
                    text: broken.modelData.name
                    role: "name"
                }
                AppLabel {
                    id: why
                    text: Messages.said(broken.modelData.problem)
                    role: "detail"
                    wrap: true
                    Layout.fillWidth: true
                }
            }
            AppButton {
                id: again
                Layout.minimumWidth: implicitWidth // the words wrap, a button is never cut
                visible: broken.modelData.again
                text: qsTr("Prepare again")
                small: true
                onClicked: {
                    search.field.forceActiveFocus() // the row is made again with what is read
                    Experiments.prepare(broken.modelData.ref)
                }
            }
            AppCopyButton {
                id: copy
                Layout.minimumWidth: implicitWidth
                visible: broken.modelData.problem.code === "sdk-old"
                value: broken.modelData.problem.facts?.lines ?? ""
                small: true
            }
        }
    }

    AppLabel {
        id: emptyLine
        visible: root.entries.length === 0 && root.unusable.length === 0 && root.error === ""
        text: root.offers.length === 0 ? qsTr("No analysis is installed.")
            : qsTr("No analysis matches “%1”.").arg(root.query)
        role: "detail"
        wrap: true
        Layout.fillWidth: true
    }

    AppLabel {
        id: errorLine
        visible: root.error !== ""
        text: root.error
        role: "detail"
        color: Theme.danger
        wrap: true
        Layout.fillWidth: true
    }

    buttons: [
        AppButton {
            id: cancelButton
            text: qsTr("Cancel")
            onClicked: root.close()
        }
    ]
}
