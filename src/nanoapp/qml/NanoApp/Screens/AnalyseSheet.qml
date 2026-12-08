pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// Analyse…: the analyses that fit the chosen runs. A search field (focused), "Suggested" first, then the rest under
// their plugin's name, a plugin past `fold` items folded, and one muted line saying how many more need columns the runs
// lack (it expands to say which). Up, Down, Enter and Esc work; typing filters; Enter chooses (`chosen(item)`).
AppDialog {
    id: root
    objectName: "analyseSheet"

    // The run folders analysed, and what `Analyses.offer` says of them.
    property var runIds: []
    property var offers: []
    property string error
    // Typed words (case and accents ignored); the plugins whose folded items are shown; whether the unfit ones are listed.
    property string query: ""
    property var expanded: ({})
    property bool lackingShown: false
    // The entry (index of `entries`) that Enter takes; -1 when none.
    property int current: -1
    // How many analyses of a plugin show before the rest folds.
    readonly property int fold: 7
    readonly property int rowHeight: Theme.controlHeightLarge
    readonly property alias search: search
    readonly property alias list: list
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

    // The first entry Enter can take, or -1.
    function first() {
        return root.entries.findIndex(entry => root.selectable(entry))
    }

    function move(by) {
        let index = root.current
        for (;;) {
            index += by
            if (index < 0 || index >= root.entries.length)
                return
            if (root.selectable(root.entries[index])) {
                root.current = index
                return
            }
        }
    }

    function activate() {
        const entry = root.entries[root.current]
        if (!entry)
            return
        if (entry.kind === "item") {
            root.chosen(entry.item)
        } else if (entry.kind === "fold") {
            const next = Object.assign({}, root.expanded)
            next[entry.plugin] = true
            root.expanded = next
            root.current = Math.min(root.current, root.entries.length - 1)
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
        root.error = ""
        root.query = ""
        root.expanded = ({})
        root.lackingShown = false
        root.asking = true // `offer` says its refusal at once, before the sheet is open
        root.offers = Analyses.offer(folders)
        root.asking = false
        root.current = root.first()
        search.text = ""
        root.open()
    }

    onQueryChanged: root.current = root.first()
    onCurrentChanged: list.positionViewAtIndex(Math.max(0, root.current), ListView.Contain)

    title: qsTr("Analyse %n run(s)", "", root.runIds.length)
    width: parent ? Math.min(Theme.finderWidth + Theme.space7, parent.width - Theme.space6 * 2) : Theme.finderWidth
    initialFocus: search.field

    Connections {
        target: Analyses
        function onRefused(action, code, detail) {
            if (action === "offer" && (root.opened || root.asking))
                root.error = AnalyseWords.refusal(action, code, detail)
        }
    }

    AppSearchField {
        id: search
        objectName: "analyseSearch"
        field.objectName: "analyseSearchInput"
        placeholderText: qsTr("Search the analyses")
        clearLabel: qsTr("Clear the search")
        Layout.fillWidth: true
        onTextChanged: root.query = search.text
        onAccepted: root.activate()
        field.Keys.onPressed: event => {
            // A key pressed again is no longer the one that opened the sheet.
            const held = event.isAutoRepeat && event.key === root.heldKey
            if (!event.isAutoRepeat)
                root.heldKey = 0
            if (held) {
                event.accepted = true
            } else if (event.key === Qt.Key_Up) {
                root.move(-1)
                event.accepted = true
            } else if (event.key === Qt.Key_Down) {
                root.move(1)
                event.accepted = true
            } else if (event.key === Qt.Key_PageUp || event.key === Qt.Key_PageDown) {
                root.move(event.key === Qt.Key_PageUp ? -6 : 6)
                event.accepted = true
            }
        }
    }

    ListView {
        id: list
        objectName: "analyseList"
        clip: true
        model: root.entries
        currentIndex: root.current
        boundsBehavior: Flickable.StopAtBounds
        interactive: contentHeight > height
        visible: root.entries.length > 0
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(contentHeight, root.rowHeight * 8)
        ScrollBar.vertical: AppScrollBar {}
        Accessible.role: Accessible.List
        Accessible.name: qsTr("Analyses")
        delegate: Item {
            id: row
            required property int index
            required property var modelData
            readonly property string kind: modelData.kind
            readonly property bool chosen: root.current === index && root.selectable(modelData)
            objectName: "analyse_" + kind
            width: list.width
            height: kind === "heading" ? Theme.controlHeightSmall + Theme.space2
                : kind === "lack" || kind === "fold" || kind === "lacking" ? Theme.controlHeight
                : root.rowHeight
            Accessible.role: kind === "heading" ? Accessible.StaticText : Accessible.ListItem
            Accessible.name: kind === "item" ? modelData.item.name
                : kind === "heading" ? modelData.text
                : kind === "fold" ? qsTr("%n more", "", modelData.hidden)
                : kind === "lack" ? AnalyseWords.lackingLine(modelData.count)
                : modelData.item.name
            Accessible.selected: row.chosen

            Rectangle {
                anchors.fill: parent
                anchors.topMargin: row.kind === "heading" ? 0 : 1
                visible: row.kind !== "heading"
                radius: Theme.radiusMedium
                color: row.chosen ? Theme.surfaceSelected : area.containsMouse ? Theme.surfaceHover : Theme.clear
            }
            AppLabel {
                visible: row.kind === "heading"
                text: row.modelData.text ?? ""
                role: "caps"
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.leftMargin: Theme.space3
                anchors.bottom: parent.bottom
                anchors.bottomMargin: Theme.space1
            }
            RowLayout {
                visible: row.kind === "item"
                anchors.fill: parent
                anchors.leftMargin: Theme.space3
                anchors.rightMargin: Theme.space3
                spacing: Theme.space2
                AppLabel {
                    text: row.kind === "item" ? row.modelData.item.name : ""
                    role: "name"
                    font.weight: row.chosen ? Theme.weightBold : Theme.weightRegular
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignVCenter
                }
                AppLabel {
                    visible: row.kind === "item" && row.modelData.plugin
                    text: row.kind === "item" ? row.modelData.item.plugin : ""
                    role: "detail"
                    Layout.alignment: Qt.AlignVCenter
                }
            }
            AppLabel {
                visible: row.kind === "fold" || row.kind === "lack"
                text: row.kind === "fold" ? qsTr("Show %n more", "", row.modelData.hidden)
                    : row.kind === "lack" ? AnalyseWords.lackingLine(row.modelData.count) : ""
                role: row.kind === "fold" ? "body" : "detail"
                color: row.kind === "fold" ? Theme.accent : Theme.textMuted
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.leftMargin: Theme.space3
                anchors.rightMargin: Theme.space3
                anchors.verticalCenter: parent.verticalCenter
            }
            RowLayout {
                visible: row.kind === "lacking"
                anchors.fill: parent
                anchors.leftMargin: Theme.space5
                anchors.rightMargin: Theme.space3
                spacing: Theme.space2
                AppLabel {
                    text: row.kind === "lacking" ? row.modelData.item.name : ""
                    role: "detail"
                    Layout.alignment: Qt.AlignVCenter
                }
                AppLabel {
                    text: row.kind === "lacking" ? AnalyseWords.lack(row.modelData.item) : ""
                    role: "detail"
                    color: Theme.textFaint
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignVCenter
                }
            }
            MouseArea {
                id: area
                anchors.fill: parent
                hoverEnabled: row.kind !== "heading" && row.kind !== "lacking"
                enabled: row.kind !== "heading" && row.kind !== "lacking"
                onClicked: {
                    root.current = row.index
                    root.activate()
                }
            }
        }
    }

    AppLabel {
        objectName: "analyseEmpty"
        visible: root.entries.length === 0 && root.error === ""
        text: root.offers.length === 0 ? qsTr("No analysis is installed.")
            : qsTr("No analysis matches “%1”.").arg(root.query)
        role: "detail"
        wrap: true
        Layout.fillWidth: true
    }

    AppLabel {
        objectName: "analyseError"
        visible: root.error !== ""
        text: root.error
        role: "detail"
        color: Theme.danger
        wrap: true
        Layout.fillWidth: true
    }

    buttons: [
        AppButton {
            objectName: "analyseCancel"
            text: qsTr("Cancel")
            onClicked: root.close()
        }
    ]
}
