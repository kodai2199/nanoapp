pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// The card of one experiment of the list, a delegate of AppCardGrid: name and tag, the roles it
// needs (the plugin and its version are in a tooltip), and at the foot the one line that says whether it can
// start with the way out of what stops it. A plugin that could not be read has a problem sentence instead
// (`problem` not empty), and under "Details" what the plugin said and its file: a red border. Shows what it is given; decides nothing.
AppRow {
    id: root

    property string name
    // The plugin and its version: in a tooltip, not on the card.
    property string details
    property string rolesText
    // A plugin that cannot be read: `problem` is the sentence, `fault` what the plugin said, `file` where.
    property string problem
    property string fault
    property bool faultShown: false
    property string file
    property string tag
    // AppTag tone of `tag`.
    property string tagTone: "accent"
    // AppStateDot status of the foot line.
    property string status: "idle"
    property string statusText
    // The way out, on a link at the foot: its words and the keys that do it too.
    property string actionText
    property var actionKeys: []
    readonly property bool unreadable: problem !== ""
    // What the tests read, found by property (see tests/harness/screen.py).
    readonly property alias nameLabel: nameText
    readonly property alias tagLabel: tagText
    readonly property alias rolesLabel: rolesText_
    readonly property alias problemLabel: problemText
    readonly property alias faultLabel: faultText
    readonly property alias fileLabel: fileText
    readonly property alias statusLine: statusDot
    readonly property alias actionButton: action
    // Of a plugin that did not load: the button that reads it again, beside the other ("" none).
    property string againText
    readonly property alias againButton: again
    // What "Copy" takes from the shown fault ("" none); the card then grows to show the fault whole.
    property string copyValue
    readonly property alias copyButton: copy

    signal actionClicked
    signal againClicked

    implicitHeight: Math.max(Theme.instrumentCardHeight + Theme.space5,
                             copyValue !== "" ? contentItem.implicitHeight + topPadding + bottomPadding : 0)
    implicitWidth: Theme.cardMinWidth
    moreAtTop: true
    accessibleTitle: name
    Accessible.description: [details, rolesText, problem, statusText].filter(s => s !== "").join(", ")
    leftPadding: Theme.space5 - Theme.space1
    rightPadding: Theme.space4
    topPadding: Theme.space4
    bottomPadding: Theme.space3 + Theme.space1 / 2

    background: Rectangle {
        radius: Theme.radiusLarge
        color: root.selected ? Theme.accentSoft
            : root.down ? Theme.surfacePressed : root.hot ? Theme.surfaceHover : Theme.surfaceCard
        border.width: Theme.borderWidth
        border.color: root.selected || root.focusShown ? Theme.accent
            : root.unreadable ? Theme.danger : root.hot ? Theme.dividerStrong : Theme.divider

        SelectionRing {
            visible: root.focusShown
        }
    }

    AppToolTip {
        text: root.details
        visible: root.hot && root.details !== ""
    }

    contentItem: ColumnLayout {
        // Above the card's mouse area, so the link gets its clicks.
        z: 1
        spacing: Theme.space1 / 2

        RowLayout {
            spacing: Theme.space2
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.controlHeightSmall

            Icon {
                visible: root.unreadable
                name: "circle-alert"
                size: Theme.iconSmall
                color: Theme.danger
                Layout.alignment: Qt.AlignVCenter
            }
            AppLabel {
                id: nameText
                objectName: "experimentName" // the page tests read it by name
                text: root.name
                role: "card"
                color: Theme.text
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignVCenter
            }
            AppTag {
                id: tagText
                visible: root.tag !== ""
                text: root.tag
                tone: root.tagTone
                Layout.alignment: Qt.AlignVCenter
            }
        }
        AppLabel {
            id: rolesText_
            visible: !root.unreadable
            text: root.rolesText
            wrap: true
            maximumLineCount: 2
            elide: Text.ElideRight
            Layout.fillWidth: true
            Layout.topMargin: Theme.space1
        }
        AppLabel {
            id: problemText
            visible: root.unreadable && !root.faultShown
            text: root.problem
            wrap: true
            maximumLineCount: 3
            elide: Text.ElideRight
            Layout.fillWidth: true
        }
        AppLabel {
            id: faultText
            visible: root.unreadable && root.faultShown
            text: root.fault
            wrap: true
            maximumLineCount: root.copyValue !== "" ? 20 : 3
            elide: Text.ElideRight
            Layout.fillWidth: true
        }
        AppLabel {
            id: fileText
            visible: root.unreadable && root.faultShown
            text: root.file
            role: "detail"
            elide: Text.ElideLeft
            Layout.fillWidth: true
        }
        // under what it copies: the foot has no room for a third button
        AppCopyButton {
            id: copy
            objectName: "experimentCopy"
            visible: root.copyValue !== ""
            value: root.copyValue
            keys: root.selected ? ["C"] : []
            small: true
            focusPolicy: Qt.NoFocus
            Layout.alignment: Qt.AlignRight
        }
        Item {
            Layout.fillHeight: true
        }
        // The way out sits beside the state line when both fit on one line, under it when not: neither is cut.
        GridLayout {
            id: foot
            readonly property bool sideBySide: !ways.visible || statusDot.naturalWidth + ways.implicitWidth + columnSpacing <= width
            columns: sideBySide ? 2 : 1
            columnSpacing: Theme.space2
            rowSpacing: Theme.space1
            Layout.fillWidth: true
            Layout.minimumHeight: Theme.controlHeightSmall

            AppStateDot {
                id: statusDot
                tooltip: false
                status: root.status
                text: root.statusText
                Layout.fillWidth: true
                Layout.leftMargin: -Theme.stateDotHalo
                Layout.alignment: Qt.AlignVCenter
            }
            RowLayout {
                id: ways
                visible: root.actionText !== "" || root.againText !== ""
                spacing: Theme.space1
                Layout.alignment: foot.sideBySide ? Qt.AlignVCenter : Qt.AlignRight

                AppButton {
                    id: again
                    objectName: "experimentAgain"
                    visible: root.againText !== ""
                    text: root.againText
                    keys: root.selected ? [KeyLabels.enter] : []
                    small: true
                    focusPolicy: Qt.NoFocus
                    onClicked: root.againClicked()
                }
                AppButton {
                    id: action
                    objectName: "experimentAction"
                    visible: root.actionText !== ""
                    text: root.actionText
                    keys: root.actionKeys
                    variant: "quiet"
                    small: true
                    focusPolicy: Qt.NoFocus
                    onClicked: root.actionClicked()
                }
            }
        }
    }
}
