import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// A number box with its unit inside, at the right. It does not check what is typed: it shows what it is
// given (errorText gives it a danger outline and the message under it; warn a warning outline).
// `accepted` on Enter; `edited` when the focus leaves with a changed text. compact: no label (the
// placeholder names it).
ColumnLayout {
    id: root

    property string label
    property alias text: input.text
    property alias placeholderText: input.placeholderText
    property alias field: input
    readonly property alias errorLine: errorLabel
    property string unit
    property string errorText
    // Said to a screen reader before the unit and the error (the long form of a short label).
    property string description
    // The name a screen reader says when the field draws no label of its own.
    property string accessibleName
    property bool warn: false
    property bool compact: false
    signal accepted
    signal edited

    spacing: Theme.space1
    implicitWidth: compact ? Theme.compactFieldWidth : Math.max(Theme.space7 * 2, labelItem.implicitWidth)
    // Top-aligned in a row: the label and the box of a field keep their place whether or not another
    // field of the row shows a message under its box.
    Layout.alignment: Qt.AlignTop
    Layout.fillWidth: !compact
    Layout.preferredWidth: compact ? Theme.compactFieldWidth : -1

    AppLabel {
        id: labelItem

        visible: root.label !== "" && !root.compact
        text: root.label
        role: "detail"
        enabled: root.enabled
        Layout.fillWidth: true
    }

    TextField {
        id: input

        // The text when the field got the focus: `edited` is for a different one when it leaves.
        property string textAtFocus
        // The unit keeps its text up to a share of the field; a longer one elides.
        readonly property real unitWidth: Math.min(Math.ceil(unitText.implicitWidth), root.width * Theme.unitMaxShare)

        implicitHeight: Theme.controlHeight
        leftPadding: Theme.space3
        rightPadding: Theme.space3 + (root.unit !== "" ? unitWidth + Theme.space2 : 0)
        topPadding: 0
        bottomPadding: 0
        font.family: Theme.fontFamily
        font.pixelSize: Theme.textBody
        font.weight: Theme.weightMedium
        font.features: Theme.tabularDigits
        color: enabled ? Theme.text : Theme.textDisabled
        placeholderTextColor: enabled ? Theme.textMuted : Theme.textDisabled
        selectionColor: Theme.accent
        selectedTextColor: Theme.accentContrast
        verticalAlignment: TextInput.AlignVCenter
        inputMethodHints: Qt.ImhFormattedNumbersOnly
        hoverEnabled: true
        selectByMouse: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Accessible.role: Accessible.EditableText
        Accessible.name: root.label !== "" ? root.label : root.accessibleName !== "" ? root.accessibleName : placeholderText
        Accessible.description: [root.description, root.unit, root.errorText].filter(s => s !== "").join(" ")

        onAccepted: {
            textAtFocus = text
            root.accepted()
        }
        onActiveFocusChanged: {
            if (activeFocus) {
                textAtFocus = text
            } else if (text !== textAtFocus) {
                textAtFocus = text
                root.edited()
            }
        }

        background: Rectangle {
            radius: Theme.radiusMedium
            color: input.enabled ? Theme.surfaceCard : Theme.surfaceSunken
            border.width: root.errorText !== "" ? Theme.focusWidth : Theme.borderWidth
            border.color: root.errorText !== "" ? Theme.danger
                : !input.enabled ? Theme.divider
                : root.warn ? Theme.warning
                : input.hovered ? Theme.textMuted : Theme.outline

            FocusRing {
                visible: input.activeFocus
                outside: false
                controlRadius: Theme.radiusMedium
            }
        }

        Text {
            id: unitText

            visible: root.unit !== ""
            text: root.unit
            width: input.unitWidth
            elide: Text.ElideRight
            color: input.enabled ? Theme.textMuted : Theme.textDisabled
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textDetail
            anchors.right: parent.right
            anchors.rightMargin: Theme.space3
            anchors.verticalCenter: parent.verticalCenter
        }
    }
    AppLabel {
        id: errorLabel
        objectName: "errorLine"
        visible: root.errorText !== ""
        text: root.errorText
        role: "small"
        color: Theme.danger
        wrap: true
        Layout.fillWidth: true
    }
}
