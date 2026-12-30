import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// variant: "plain", "accent", "quiet" or "danger"; tone: "warning" gives a plain button a quiet
// warning look (outline and text). While busy the button shows a spinner, keeps its
// keyboard focus and ignores clicks and keys.
Button {
    id: control

    property string iconName
    property string variant: "plain"
    property string tone
    property bool busy: false
    // False: a plain Enter does nothing on this button (a click, Space and the screen's Ctrl+Enter still act).
    property bool enterClicks: true
    // False on a button that starts or stops a run: Space does nothing on it. A click and Enter do.
    property bool spaceClicks: true
    // Keys the button names, shown as key caps in it.
    property var keys: []
    // The one main action of a screen: taller.
    property bool large: false
    // A small one (an action inside a card): shorter, smaller type.
    property bool small: false
    // Where a text too long for the room is cut: at the end, or (Text.ElideMiddle) in the middle where the end tells names apart.
    property int elide: Text.ElideRight

    readonly property bool dimmed: !enabled
    readonly property bool hot: hovered && !busy
    readonly property bool pushed: down && !busy
    // A danger button turns into its light surface with a danger border when hovered or pressed.
    readonly property bool inverted: variant === "danger" && (hot || pushed)
    readonly property color foreground: dimmed ? Theme.textDisabled
        : inverted ? Theme.danger
        : variant === "accent" ? Theme.accentContrast
        : variant === "danger" ? Theme.dangerFillText
        : tone === "warning" ? Theme.warning
        : Theme.text
    readonly property real cornerRadius: small ? Theme.radiusMedium - Theme.focusWidth : Theme.radiusMedium

    implicitHeight: large ? Theme.controlHeightLarge : small ? Theme.controlHeightSmall : Theme.controlHeight
    // In a layout a button is as wide as its text, but is squeezed (its text elides) when short of room.
    Layout.fillWidth: true
    Layout.maximumWidth: implicitWidth
    Layout.minimumWidth: 0
    implicitWidth: Math.max(implicitContentWidth + leftPadding + rightPadding, implicitHeight)
    leftPadding: small ? Theme.space3 - Theme.borderWidth : Theme.space4
    rightPadding: leftPadding
    topPadding: 0
    bottomPadding: 0
    spacing: Theme.space2
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    font.family: Theme.fontFamily
    font.pixelSize: large ? Theme.textName : small ? Theme.textDetail : Theme.textBody
    font.weight: variant === "accent" || variant === "danger" || small ? Theme.weightBold : Theme.weightMedium
    Accessible.role: Accessible.Button
    Accessible.name: text
    Accessible.description: keys.join(" ")

    // A busy button swallows the keys that would activate it, and so does a key held down (its
    // repeats): one press acts once, or a held Enter would start, stop and start runs as the focus moves.
    Keys.priority: Keys.BeforeItem
    Keys.onPressed: event => {
        const space = event.key === Qt.Key_Space
        if ((space && !spaceClicks) || ((busy || event.isAutoRepeat) && (space || event.key === Qt.Key_Return
                                                                        || event.key === Qt.Key_Enter)))
            event.accepted = true
    }
    // Ctrl+Enter is a screen's shortcut (a run starts), never this button's own click: it goes on up.
    Keys.onReturnPressed: event => {
        if (event.modifiers & Qt.ControlModifier)
            event.accepted = false
        else if (!enterClicks)
            event.accepted = true
        else if (enabled && !busy && !event.isAutoRepeat)
            click()
    }
    Keys.onEnterPressed: event => {
        if (event.modifiers & Qt.ControlModifier)
            event.accepted = false
        else if (!enterClicks)
            event.accepted = true
        else if (enabled && !busy && !event.isAutoRepeat)
            click()
    }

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
            elide: control.elide
            verticalAlignment: Text.AlignVCenter
            Layout.alignment: Qt.AlignVCenter
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
        AppKeys {
            visible: control.keys.length > 0
            keys: control.keys
            onAccent: control.variant === "accent" || control.variant === "danger"
            Layout.alignment: Qt.AlignVCenter
            Layout.leftMargin: Theme.space1
        }
    }

    background: Rectangle {
        radius: control.cornerRadius
        color: {
            if (control.dimmed)
                return control.variant === "quiet" ? Theme.clear : Theme.surfaceSunken
            switch (control.variant) {
            case "accent":
                return control.pushed ? Theme.accentPressed
                    : control.hot ? Theme.accentHover : Theme.accent
            case "danger":
                return control.inverted ? Theme.dangerSurface : Theme.dangerFill
            case "quiet":
                return control.pushed ? Theme.surfaceSelected
                    : control.hot ? Theme.surfaceHover : Theme.clear
            default:
                return control.pushed ? Theme.surfaceSelected
                    : control.hot ? Theme.surfaceHover : Theme.surfaceCard
            }
        }
        border.width: control.inverted ? Theme.focusWidth
            : control.variant === "plain" || control.dimmed && control.variant !== "quiet"
            ? Theme.borderWidth : 0
        border.color: control.dimmed ? Theme.divider
            : control.inverted ? Theme.danger
            : control.tone === "warning" ? Theme.warningLine : Theme.outline
    }

    FocusRing {
        controlRadius: control.cornerRadius
        visible: control.visualFocus
    }
}
