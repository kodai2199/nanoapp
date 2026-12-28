pragma ComponentBehavior: Bound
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
    // above 0: two arrows (and the Up and Down keys, the wheel) ask for the value one step away
    // within `lower` and `upper`, as `stepped(text)`: the form holding the value takes it
    property real step: 0
    property real lower: -Infinity
    property real upper: Infinity
    readonly property alias arrows: arrows
    readonly property real arrowsWidth: step > 0 ? Theme.space4 + Theme.space1 : 0
    signal accepted
    signal edited
    // Set by whoever takes `edited`, when what was typed is refused.
    property bool refused
    signal stepped(string text)

    // a number under 1e-6 is written with an exponent ("1.5e-7" has 8 decimals)
    function decimals(number: real): int {
        const [digits, exponent] = String(number).split("e") // lint-ok: a number's notation, not shown
        return Math.max(0, (digits.split(".")[1] ?? "").length - Number(exponent ?? 0))
    }
    // asks for the value so many steps up (1) or down (-1) from the one typed, rounded to the digits of either
    function stepBy(steps: int): bool {
        const typed = input.text.trim().replace(",", ".")
        // only a whole number: "100 ms" is not 100
        const now = /^[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?$/.test(typed) ? Number(typed) : NaN
        if (step > 0 && isFinite(now))
            stepped(String(Number(Math.min(Math.max(now + steps * step, lower), upper).toFixed(Math.max(decimals(now), decimals(step))))))
        return step > 0
    }
    component Arrow: AbstractButton {
        required property int modelData
        implicitHeight: Theme.controlHeight / 2 - 1
        implicitWidth: root.arrowsWidth
        enabled: root.enabled
        autoRepeat: true
        focusPolicy: Qt.NoFocus
        Accessible.ignored: true
        onClicked: root.stepBy(modelData)
        Icon {
            anchors.centerIn: parent
            name: "chevron-down"
            size: Theme.space3
            rotation: parent.modelData > 0 ? 180 : 0
            color: parent.enabled ? (parent.hovered ? Theme.text : Theme.textMuted) : Theme.textDisabled
        }
    }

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
        rightPadding: Theme.space3 + (root.unit !== "" ? unitWidth + Theme.space2 : 0) + root.arrowsWidth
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

        Keys.onUpPressed: event => event.accepted = root.stepBy(1)
        Keys.onDownPressed: event => event.accepted = root.stepBy(-1)
        WheelHandler {
            // a touchpad sends a notch (120) in many small parts
            property real turned: 0
            enabled: input.activeFocus && root.step > 0
            onEnabledChanged: turned = 0
            onWheel: event => {
                turned += event.angleDelta.y
                const steps = Math.trunc(turned / 120)
                turned -= steps * 120
                if (steps !== 0)
                    root.stepBy(steps)
            }
        }
        onAccepted: {
            textAtFocus = text
            root.accepted()
        }
        // Leaving the field, or a way out begun while in it: false when what was typed is refused.
        function commitTyped(): bool {
            if (text === textAtFocus)
                return true
            textAtFocus = text
            root.refused = false
            root.edited()
            return !root.refused
        }
        onActiveFocusChanged: {
            if (activeFocus)
                textAtFocus = text
            else
                commitTyped()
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
            anchors.rightMargin: Theme.space3 + root.arrowsWidth
            anchors.verticalCenter: parent.verticalCenter
        }
        Column {
            visible: root.step > 0
            anchors.right: parent.right
            anchors.rightMargin: Theme.space1
            anchors.verticalCenter: parent.verticalCenter
            Repeater {
                id: arrows
                model: [1, -1]
                Arrow {}
            }
        }
    }
    AppMessageLine {
        id: errorLabel
        objectName: "errorLine"
        text: root.errorText
        role: "small"
    }
}
