pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQml.Models
import NanoApp.Theme

// A run's log: lines `{time, level, source, text}` of a model the caller owns (a ListModel or a
// QAbstractListModel with those four roles, which must exist when the model is set: a Python model has them
// always, a ListModel once it has a line; `level` is "info", "warning" or "error"), newest at the bottom,
// in the app's face with tabular digits, so the columns line up. It follows the end while the user has not scrolled up; after that a button says how
// many lines came and jumps back. A switch keeps only the warnings and errors. Lines are chosen with the
// keyboard (Up and Down, with Shift for a range, Ctrl+A for all) and copied with Ctrl+C: the view only says
// `copy(text)`, the caller owns the clipboard. Only the lines on screen have items, so 10,000 lines are cheap.
// `wording` (a function of a line's model, giving its text) says the words of a line from the roles beyond those
// four (`key`, `args`: a model may have them); the line shown and the line copied take it. A long line wraps: it is never cut.
Item {
    id: root

    property var model: null
    property var wording: null
    property bool onlyProblems: false
    // True while the view follows the newest line.
    property bool following: true
    // The lines that came since the user scrolled away from the end.
    readonly property int newLines: following ? 0 : Math.max(0, view.count - seen)
    readonly property int lineCount: lines.count
    // The chosen lines, as display rows from `selFrom` to `selTo` (-1 when none).
    readonly property int selFrom: anchorRow < 0 ? -1 : Math.min(anchorRow, currentRow)
    readonly property int selTo: anchorRow < 0 ? -1 : Math.max(anchorRow, currentRow)
    property int anchorRow: -1
    property int currentRow: -1
    property int seen: 0
    // True while the view has focus from a click: no ring then, as for every part.
    property bool mouseFocus: false
    property alias list: view
    property bool jumping: false
    // Lines the view shows at least; with `maxLines` above it the lines in it set its height between the two.
    property int minLines: 4
    // The last control in Tab order (the switch), and where Tab goes from it.
    readonly property Item lastItem: problems
    property Item tabTarget
    property int maxLines: 0
    // A title puts the title and the switch in a header row (else the switch sits at the bottom).
    property string title
    readonly property bool headed: title !== ""
    readonly property alias titleLabel: logTitle
    readonly property alias problemsSwitch: problems
    readonly property alias lineView: view
    readonly property real lineHeight: mono.lineSpacing + Theme.space1

    signal copy(string text)

    implicitWidth: Theme.cardMinWidth * 2
    implicitHeight: lineHeight * Math.max(minLines, Math.min(maxLines, lineCount)) + Theme.space3 * 2 + footer.height

    Accessible.role: Accessible.List
    Accessible.name: qsTr("Log")

    function words(line): string {
        return root.wording ? root.wording(line) : line.text
    }
    function lineText(row: int): string {
        const line = lines.items.get(row).model
        return line.time + "  " + (line.source !== "" ? line.source + ": " : "") + root.words(line)
    }

    function selectionText(): string {
        const parts = []
        for (let row = selFrom; selFrom >= 0 && row <= selTo; row++)
            parts.push(lineText(row))
        return parts.join("\n")
    }

    function choose(row: int, extend: bool): void {
        if (view.count === 0)
            return
        currentRow = Math.max(0, Math.min(view.count - 1, row))
        if (!extend || anchorRow < 0)
            anchorRow = currentRow
        view.positionViewAtIndex(currentRow, ListView.Contain)
    }

    function selectAll(): void {
        if (view.count === 0)
            return
        anchorRow = 0
        currentRow = view.count - 1
    }

    function jumpToEnd(): void {
        jumping = true
        view.positionViewAtEnd()
        jumping = false
        following = true
    }

    onFollowingChanged: if (!following) seen = view.count
    onOnlyProblemsChanged: {
        anchorRow = -1
        currentRow = -1
    }

    FontMetrics {
        id: mono

        font.family: Theme.fontFamily
        font.pixelSize: Theme.textDetail
    }

    // The proxy takes only a real model: an empty one stands in until the caller gives its own.
    ListModel {
        id: nothing
    }

    SortFilterProxyModel {
        id: shown

        model: root.model ? root.model : nothing
        filters: ValueFilter {
            enabled: root.onlyProblems
            roleName: "level"
            value: "info"  // lint-ok: a level code, not shown
            inverted: true
        }
    }

    DelegateModel {
        id: lines

        model: shown
        delegate: Rectangle {
            id: line
            readonly property alias bodyLabel: body

            required property var model
            required property int index
            required property string time
            required property string level
            required property string source
            required property string text
            readonly property bool chosen: root.selFrom >= 0 && index >= root.selFrom && index <= root.selTo

            width: ListView.view.width
            height: Math.max(root.lineHeight, body.implicitHeight + Theme.space1)  // a long line wraps: its cause is read whole
            color: chosen ? Theme.surfaceSelected : Theme.clear

            Row {
                x: Theme.space3
                width: parent.width - Theme.space3 * 2
                height: parent.height
                spacing: Theme.space3

                Text {
                    id: when

                    y: Theme.space1 / 2
                    text: line.time
                    color: Theme.textMuted
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.textDetail
                    font.features: Theme.tabularDigits
                }
                Text {
                    id: body
                    objectName: "lineText"
                    y: Theme.space1 / 2
                    width: Math.max(0, parent.width - when.width - parent.spacing)
                    text: (line.source !== "" ? line.source + ": " : "") + root.words(line.model)
                    wrapMode: Text.Wrap
                    color: line.level === "error" ? Theme.danger
                        : line.level === "warning" ? Theme.warning : Theme.text
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.textDetail
                    font.features: Theme.tabularDigits
                }
            }
            MouseArea {
                anchors.fill: parent
                onPressed: mouse => {
                    root.mouseFocus = true
                    view.forceActiveFocus(Qt.MouseFocusReason)
                    root.choose(line.index, mouse.modifiers & Qt.ShiftModifier)
                }
            }
        }
    }

    Rectangle {
        anchors.fill: parent
        anchors.topMargin: root.headed ? footer.height : 0
        anchors.bottomMargin: root.headed ? 0 : footer.height
        color: Theme.clear
        radius: Theme.radiusMedium
        clip: true

        ListView {
            id: view

            objectName: "lines"
            anchors.fill: parent
            anchors.topMargin: Theme.space3
            anchors.bottomMargin: Theme.space3
            clip: true
            model: lines
            focus: true
            activeFocusOnTab: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: AppScrollBar {}

            Accessible.role: Accessible.List
            Accessible.name: qsTr("Log")
            Accessible.description: root.currentRow >= 0 && root.currentRow < count ? root.lineText(root.currentRow) : ""

            onCountChanged: if (root.following) Qt.callLater(root.jumpToEnd)
            onContentYChanged: if (!root.jumping) root.following = view.atYEnd
            Component.onCompleted: Qt.callLater(root.jumpToEnd)

            Keys.onUpPressed: event => {
                root.choose(root.currentRow < 0 ? view.count - 1 : root.currentRow - 1, event.modifiers & Qt.ShiftModifier)
            }
            Keys.onDownPressed: event => {
                root.choose(root.currentRow < 0 ? view.count - 1 : root.currentRow + 1, event.modifiers & Qt.ShiftModifier)
            }
            Keys.onPressed: event => {
                if (event.matches(StandardKey.SelectAll)) {
                    root.selectAll()
                    event.accepted = true
                } else if (event.matches(StandardKey.Copy)) {
                    if (root.selFrom >= 0)
                        root.copy(root.selectionText())
                    event.accepted = true
                } else if (event.key === Qt.Key_End && event.modifiers === Qt.NoModifier) {
                    root.choose(view.count - 1, false)
                    root.jumpToEnd()
                    event.accepted = true
                }
            }
            onActiveFocusChanged: if (!activeFocus) root.mouseFocus = false
        }

        FocusRing {
            objectName: "logFocus"
            visible: view.activeFocus && !root.mouseFocus
            outside: false
            controlRadius: Theme.radiusMedium
        }
    }

    AppButton {
        id: jump

        objectName: "newLines"
        visible: root.newLines > 0
        variant: "accent"
        small: true
        text: qsTr("%n new line(s)", "", root.newLines)
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: root.headed ? parent.bottom : footer.top
        anchors.bottomMargin: Theme.space3
        onClicked: {
            root.jumpToEnd()
            view.forceActiveFocus()
        }
    }

    Item {
        id: footer

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: root.headed ? parent.top : undefined
        anchors.bottom: root.headed ? undefined : parent.bottom
        height: Theme.controlHeightSmall + Theme.space2

        AppLabel {
            id: logTitle
            objectName: "logTitle"
            visible: root.headed
            anchors.left: parent.left
            anchors.leftMargin: Theme.space1
            anchors.verticalCenter: parent.verticalCenter
            text: root.title
            role: "name"
        }
        AppSwitch {
            id: problems
            objectName: "onlyProblems"
            KeyNavigation.tab: root.tabTarget
            anchors.right: parent.right
            anchors.rightMargin: root.headed ? Theme.space1 : Theme.space3
            anchors.verticalCenter: root.headed ? parent.verticalCenter : undefined
            anchors.bottom: root.headed ? undefined : parent.bottom
            width: Math.min(implicitWidth, parent.width - Theme.space3 * 2 - (root.headed ? logTitle.width + Theme.space3 : 0))
            label: qsTr("Only warnings and errors")
            checked: root.onlyProblems
            onToggled: root.onlyProblems = checked
        }
    }
}
