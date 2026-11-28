import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// variant: "plain", "accent", "quiet" or "danger". While busy the button shows a spinner, keeps its
// keyboard focus and ignores clicks and keys.
Button {
    id: control

    property string iconName
    property string variant: "plain"
    property bool busy: false

    readonly property bool dimmed: !enabled
    readonly property bool hot: hovered && !busy
    readonly property bool pushed: down && !busy
    // A danger button turns into its light surface with a danger border when hovered or pressed.
    readonly property bool inverted: variant === "danger" && (hot || pushed)
    readonly property color foreground: dimmed ? Theme.textDisabled
        : inverted ? Theme.danger
        : variant === "accent" || variant === "danger" ? Theme.accentContrast
        : Theme.text

    implicitHeight: Theme.controlHeight
    // In a layout a button is as wide as its text, but is squeezed (its text elides) when short of room.
    Layout.fillWidth: true
    Layout.maximumWidth: implicitWidth
    Layout.minimumWidth: 0
    implicitWidth: Math.max(implicitContentWidth + leftPadding + rightPadding, implicitHeight)
    leftPadding: Theme.space4
    rightPadding: Theme.space4
    topPadding: 0
    bottomPadding: 0
    spacing: Theme.space2
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    font.family: Theme.fontFamily
    font.pixelSize: Theme.textBody
    font.weight: Theme.weightMedium
    Accessible.role: Accessible.Button
    Accessible.name: text

    // A busy button swallows the keys that would activate it.
    Keys.priority: Keys.BeforeItem
    Keys.onPressed: event => {
        if (busy && (event.key === Qt.Key_Space || event.key === Qt.Key_Return
                     || event.key === Qt.Key_Enter))
            event.accepted = true
    }
    Keys.onReturnPressed: if (enabled && !busy) click()
    Keys.onEnterPressed: if (enabled && !busy) click()

    // ... and the mouse.
    MouseArea {
        anchors.fill: parent
        enabled: control.busy
        z: 1
    }

    contentItem: RowLayout {
        spacing: control.spacing

        AppBusy {
            visible: control.busy
            running: control.busy
            color: control.foreground
            size: Theme.iconSmall
            Layout.alignment: Qt.AlignVCenter
        }
        Icon {
            visible: control.iconName !== "" && !control.busy
            name: control.iconName
            color: control.foreground
            size: Theme.iconSmall
            Layout.alignment: Qt.AlignVCenter
        }
        Text {
            visible: control.text !== ""
            text: control.text
            font: control.font
            color: control.foreground
            elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter
            Layout.alignment: Qt.AlignVCenter
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
    }

    background: Rectangle {
        radius: Theme.radiusMedium
        color: {
            if (control.dimmed)
                return control.variant === "quiet" ? Theme.clear : Theme.surfaceSunken
            switch (control.variant) {
            case "accent":
                return control.pushed ? Theme.accentPressed
                    : control.hot ? Theme.accentHover : Theme.accent
            case "danger":
                return control.inverted ? Theme.dangerSurface : Theme.danger
            case "quiet":
                return control.pushed ? Theme.surfaceSelected
                    : control.hot ? Theme.surfaceHover : Theme.clear
            default:
                return control.pushed ? Theme.surfaceSelected
                    : control.hot ? Theme.surfaceHover : Theme.surfaceRaised
            }
        }
        border.width: control.inverted ? Theme.focusWidth
            : control.variant === "plain" || control.dimmed && control.variant !== "quiet"
            ? Theme.borderWidth : 0
        border.color: control.dimmed ? Theme.divider
            : control.inverted ? Theme.danger : Theme.outline
    }

    FocusRing {
        visible: control.visualFocus
    }
}
