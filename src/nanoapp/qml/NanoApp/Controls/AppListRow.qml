import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// A row for AppList. What is declared inside it goes to the right of the row, before the arrow.
ItemDelegate {
    id: control

    property string title
    property string subtitle
    property string iconName
    property string trailingText
    // The row shows the selected state; AppList rows follow the list's current row by default.
    property bool selected: ListView.isCurrentItem
    default property alias trailing: trailingSlot.data
    signal activated

    // The list the row is in, if any (untyped: AppList's view has a signal of its own, rowActivated).
    readonly property var owner: ListView.view
    // The first and the last row take the list's corner radius, so that their fill and their focus
    // ring follow the rounded corners of the card the list is in.
    readonly property int position: owner && owner.count > 0 ? owner.indexAt(1, y + 1) : -1
    readonly property real cornerRadius: owner && owner.cornerRadius ? owner.cornerRadius : 0
    readonly property real topRadius: position === 0 ? cornerRadius : 0
    readonly property real bottomRadius: owner && position === owner.count - 1 ? cornerRadius : 0
    readonly property bool listFocused: ListView.view !== null && ListView.view.activeFocus

    width: ListView.view ? ListView.view.width : implicitWidth
    implicitWidth: Theme.space7 * 2 * 2
    implicitHeight: Theme.rowHeight
    padding: 0
    leftPadding: Theme.space4
    rightPadding: Theme.space3
    hoverEnabled: true
    focusPolicy: ListView.view ? Qt.NoFocus : Qt.StrongFocus
    Accessible.role: Accessible.ListItem
    Accessible.name: subtitle !== "" ? title + ", " + subtitle : title
    Accessible.selected: selected

    // In a list the row has the focus while it is the current one; the list gets the key too.
    Keys.onReturnPressed: event => {
        activated()
        event.accepted = owner === null
    }
    Keys.onEnterPressed: event => {
        activated()
        event.accepted = owner === null
    }
    onPressed: {
        const view = ListView.view
        if (view)
            view.currentIndex = view.indexAt(x, y)
    }
    onDoubleClicked: {
        activated()
        const view = owner
        if (view && view.rowActivated)
            view.rowActivated(view.currentIndex)
    }

    contentItem: RowLayout {
        spacing: Theme.space3

        Icon {
            visible: control.iconName !== ""
            name: control.iconName
            color: control.enabled ? Theme.textMuted : Theme.textDisabled
            Layout.alignment: Qt.AlignVCenter
        }
        ColumnLayout {
            spacing: 0
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter

            AppLabel {
                text: control.title
                role: "strong"
                color: control.enabled ? Theme.text : Theme.textDisabled
                Layout.fillWidth: true
            }
            AppLabel {
                visible: control.subtitle !== ""
                text: control.subtitle
                role: "small"
                Layout.fillWidth: true
            }
        }
        AppLabel {
            visible: control.trailingText !== ""
            text: control.trailingText
            role: "muted"
            Layout.maximumWidth: control.width * 0.4
            Layout.alignment: Qt.AlignVCenter
        }
        Row {
            id: trailingSlot

            spacing: Theme.space1
            Layout.alignment: Qt.AlignVCenter
        }
    }

    background: Rectangle {
        topLeftRadius: control.topRadius
        topRightRadius: control.topRadius
        bottomLeftRadius: control.bottomRadius
        bottomRightRadius: control.bottomRadius
        color: control.selected ? Theme.surfaceSelected
            : control.hovered || control.down ? Theme.surfaceHover : Theme.surfaceRaised

        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: Theme.borderWidth
            color: Theme.divider
        }
        // The focus ring, inside the row, with the row's corners.
        Rectangle {
            objectName: "focusRing"
            visible: control.visualFocus || control.selected && control.listFocused
            anchors.fill: parent
            topLeftRadius: control.topRadius
            topRightRadius: control.topRadius
            bottomLeftRadius: control.bottomRadius
            bottomRightRadius: control.bottomRadius
            color: Theme.clear
            border.color: Theme.focus
            border.width: Theme.focusWidth
            antialiasing: true
        }
    }
}
