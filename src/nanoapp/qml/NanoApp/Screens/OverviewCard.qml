pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls

// One card of the overview (Bench, Experiments or Runs): a title with its icon, or its step number in the
// checklist, the content a screen puts in, and the actions at the foot. It takes the focus as a whole: Enter
// does its main action (`activated`), the arrows ask to move to a neighbour (`arrowPressed`). `ringed` marks
// the step to do now, `dimmed` the others (still usable).
Control {
    id: root

    property string title
    // The icon of a live card.
    property string iconName
    // More than 0: a step of the checklist, drawn with its number in place of the icon.
    property int number: 0
    property bool ringed: false
    property bool dimmed: false
    // The key that goes to the card's section, in a cap by the title ("" for none).
    property string keyName
    // The Help sheet's sentence: drawn inside the card where the cards stand over each other.
    property string help
    property bool stacked: false
    default property alias content: body.data
    property alias footer: foot.data
    readonly property alias body: body
    readonly property alias foot: foot

    signal activated
    signal arrowPressed(int key)

    focusPolicy: Qt.StrongFocus
    padding: Theme.space4
    opacity: dimmed ? 0.55 : 1
    implicitWidth: 0
    implicitHeight: contentItem.implicitHeight + topPadding + bottomPadding
    Accessible.role: Accessible.Grouping
    Accessible.name: title
    Accessible.focusable: true

    Keys.onReturnPressed: event => {
        event.accepted = !(event.modifiers & Qt.ControlModifier)
        if (event.accepted)
            root.activated()
    }
    Keys.onEnterPressed: event => {
        event.accepted = !(event.modifiers & Qt.ControlModifier)
        if (event.accepted)
            root.activated()
    }
    Keys.onPressed: event => {
        if ([Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down].includes(event.key) && !event.modifiers) {
            event.accepted = true
            root.arrowPressed(event.key)
        }
    }

    background: Rectangle {
        radius: Theme.radiusLarge
        color: Theme.surfaceCard
        border.width: Theme.borderWidth
        border.color: root.ringed || root.visualFocus ? Theme.accent : Theme.divider

        Rectangle {
            objectName: "selectionRing"
            visible: root.ringed
            anchors.fill: parent
            anchors.margins: -Theme.selectionRingWidth
            radius: parent.radius + Theme.selectionRingWidth
            color: Theme.clear
            border.width: Theme.selectionRingWidth
            border.color: Theme.accentRing
            z: -1
        }
        Rectangle {
            objectName: "focusRing"
            visible: root.visualFocus
            anchors.fill: parent
            anchors.margins: -Theme.focusWidth
            radius: parent.radius + Theme.focusWidth
            color: Theme.clear
            border.width: Theme.focusWidth
            border.color: Theme.focus
        }
    }

    contentItem: ColumnLayout {
        spacing: Theme.space3

        RowLayout {
            spacing: Theme.space2
            Layout.fillWidth: true

            Rectangle {
                objectName: "cardNumber"
                visible: root.number > 0
                Layout.preferredWidth: Theme.controlHeightSmall - Theme.space1 / 2
                Layout.preferredHeight: Layout.preferredWidth
                radius: width / 2
                color: root.ringed ? Theme.accentSoft : Theme.surfaceSunken
                AppLabel {
                    anchors.centerIn: parent
                    text: root.number
                    role: "strong"
                    color: root.ringed ? Theme.accent : Theme.textMuted
                }
            }
            Icon {
                visible: root.number === 0 && root.iconName !== ""
                name: root.iconName
                size: Theme.iconMedium
                color: Theme.accent
            }
            AppLabel {
                objectName: "cardTitle"
                text: root.title
                role: "card"
                elide: Text.ElideRight
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
            AppKeys {
                visible: root.keyName !== "" && root.number === 0
                keys: [root.keyName]
                small: true
            }
        }

        // The content stands at the top of the space the card gives it (a layout would centre it).
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            implicitHeight: body.implicitHeight

            ColumnLayout {
                id: body
                spacing: Theme.space2
                width: parent.width
            }
        }

        AppLabel {
            objectName: "cardHelp"
            visible: root.stacked && root.help !== ""
            text: root.help
            wrap: true
            role: "detail"
            color: Theme.textMuted
            Layout.fillWidth: true
        }

        Flow {
            id: foot
            spacing: Theme.space2
            Layout.fillWidth: true
        }
    }
}
