import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// A text field of several lines, in the style of AppTextField: a label above (and `optionalText`, a muted
// word after it, for a note that may stay empty), an error below. It is `minLines` high and grows to
// `maxLines` as text comes, then scrolls. Enter makes a new line; Tab leaves the field.
ColumnLayout {
    id: root

    property string label
    // The role of the label (AppLabel's): "strong" by default.
    property string labelRole: "strong" // lint-ok: a role name, not shown
    // A muted word after the label ("optional"), the caller's.
    property string optionalText
    property alias placeholderText: area.placeholderText
    property alias text: area.text
    property string errorText
    property alias readOnly: area.readOnly
    // Drawn with the accent border: a field that stays live while its neighbours are locked.
    property bool lively: false
    property alias field: area
    property int minLines: 2
    property int maxLines: 5

    spacing: Theme.space1
    implicitWidth: Math.max(Theme.space7 * 2 * 2, labelRow.implicitWidth)

    RowLayout {
        id: labelRow

        visible: root.label !== ""
        spacing: Theme.space2
        Layout.fillWidth: true

        AppLabel {
            text: root.label
            role: root.labelRole
            enabled: root.enabled
            Layout.fillWidth: true
            Layout.maximumWidth: Math.ceil(implicitWidth)
        }
        AppLabel {
            objectName: "optionalText"
            visible: root.optionalText !== ""
            text: root.optionalText
            role: "detail"
            Layout.fillWidth: true
        }
    }

    Rectangle {
        id: frame

        // One line of the text, as the text engine sets it.
        readonly property real lineHeight: Math.round(area.font.pixelSize * 1.25)
        readonly property real inset: Theme.space2 + 2

        implicitHeight: Math.min(root.maxLines * lineHeight, Math.max(root.minLines * lineHeight, area.implicitHeight))
            + inset * 2
        radius: Theme.radiusMedium
        color: area.enabled ? Theme.surfaceCard : Theme.surfaceSunken
        border.width: root.errorText !== "" ? Theme.focusWidth : Theme.borderWidth
        border.color: root.errorText !== "" ? Theme.danger
            : !area.enabled ? Theme.divider
            : root.lively ? Theme.accent
            : hover.hovered ? Theme.textMuted : Theme.outline
        Layout.fillWidth: true

        HoverHandler {
            id: hover
        }

        Flickable {
            id: flick

            anchors.fill: parent
            anchors.leftMargin: Theme.space3
            anchors.rightMargin: Theme.space3
            anchors.topMargin: frame.inset
            anchors.bottomMargin: frame.inset
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: AppScrollBar {}

            TextArea.flickable: TextArea {
                id: area

                objectName: "input"
                padding: 0
                leftPadding: 0
                wrapMode: TextEdit.Wrap
                font.family: Theme.fontFamily
                font.pixelSize: Theme.textBody
                color: enabled ? Theme.text : Theme.textDisabled
                placeholderTextColor: enabled ? Theme.textMuted : Theme.textDisabled
                selectionColor: Theme.accent
                selectedTextColor: Theme.accentContrast
                selectByMouse: true
                background: null

                Accessible.role: Accessible.EditableText
                Accessible.name: root.label !== "" ? root.label : placeholderText
                Accessible.description: root.errorText

                Keys.onTabPressed: event => {
                    nextItemInFocusChain(true).forceActiveFocus(Qt.TabFocusReason)
                    event.accepted = true
                }
                Keys.onBacktabPressed: event => {
                    nextItemInFocusChain(false).forceActiveFocus(Qt.BacktabFocusReason)
                    event.accepted = true
                }
            }
        }

        FocusRing {
            visible: area.activeFocus
            outside: false
            controlRadius: Theme.radiusMedium
        }
    }

    AppLabel {
        visible: root.errorText !== ""
        text: root.errorText
        role: "small"
        color: Theme.danger
        wrap: true
        Layout.fillWidth: true
    }
}
