pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// The bottom line: the keys that work now (`hints`, a list of `{keys, label}`, the most important first) at the
// left, a state and a slot at the right. A hint never shows cut: those that do not fit are left out.
Rectangle {
    id: root

    property var hints: []
    readonly property Item hintViews: hintList
    property string stateText
    // True when the slot holds something: an item of the slot cannot tell, as it is not shown while the slot is hidden.
    property bool trailingShown: false
    default property alias trailing: slot.data
    readonly property real hintGap: Theme.space4 + Theme.space1
    // How wide each hint is in full (reported by the hints), and how many of them fit in the room the right
    // side leaves: the list is in order of importance, so those that do not fit, from the first that does
    // not, are left out. A hint is shown whole or not at all.
    property var naturals: []
    readonly property int hintsShown: {
        let used = 0
        let count = 0
        for (let i = 0; i < hints.length; i++) {
            used += (naturals[i] ?? 0) + (i > 0 ? hintGap : 0)
            if (used > hintsBox.width)
                break
            count++
        }
        return count
    }

    function measured(index, wanted) {
        if (naturals[index] === wanted)
            return
        const found = naturals.slice()
        found[index] = wanted
        naturals = found
    }

    implicitHeight: Theme.statusLineHeight
    implicitWidth: Theme.windowMinWidth
    color: Theme.surfaceSide
    Accessible.role: Accessible.StatusBar
    Accessible.name: stateText

    Rectangle {
        width: parent.width
        height: Theme.borderWidth
        color: Theme.divider
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.space4 + Theme.space1
        anchors.rightMargin: Theme.space4 + Theme.space1
        spacing: Theme.space4 + Theme.space1

        RowLayout {
            id: hintsBox

            spacing: root.hintGap
            Layout.fillWidth: true
            Layout.preferredWidth: 0
            Layout.minimumWidth: 0
            // The keys take what the right side leaves, so that the right side stays at the right.
            Layout.maximumWidth: Infinity

            Repeater {
                id: hintList
                model: root.hints

                RowLayout {
                    id: hint

                    objectName: "statusHint"

                    required property var modelData
                    required property int index
                    // The hint as wide as its words, whatever its row shows (a hidden row measures nothing).
                    readonly property real natural: Math.ceil(hintKeys.implicitWidth) + spacing + Math.ceil(hintLabel.implicitWidth)

                    visible: index < root.hintsShown
                    spacing: Theme.space2 - Theme.space1 / 2
                    Layout.preferredWidth: natural
                    Layout.maximumWidth: natural
                    onNaturalChanged: root.measured(index, natural)
                    Component.onCompleted: root.measured(index, natural)

                    AppKeys {
                        id: hintKeys

                        keys: hint.modelData.keys
                        small: true
                        Layout.alignment: Qt.AlignVCenter
                    }
                    AppLabel {
                        id: hintLabel

                        objectName: "statusHintLabel"
                        text: hint.modelData.label
                        role: "detail"
                    }
                }
            }
            // What the keys leave is empty: they sit together at the left, a token apart.
            Item {
                objectName: "hintsRest"
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.minimumWidth: 0
            }
        }
        AppLabel {
            visible: root.stateText !== ""
            text: root.stateText
            role: "detail"
            color: Theme.textSecondary
            horizontalAlignment: Text.AlignRight
            Layout.fillWidth: false
            Layout.alignment: Qt.AlignRight | Qt.AlignVCenter
            Layout.maximumWidth: root.width * 0.4
        }
        RowLayout {
            id: slot
        // An empty slot takes no spacing.
        visible: root.trailingShown || slot.visibleChildren.length > 0

            spacing: Theme.space2
            Layout.fillWidth: false
        }
    }
}
