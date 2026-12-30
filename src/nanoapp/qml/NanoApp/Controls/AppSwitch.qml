import QtQuick
import QtQuick.Controls.Basic
import NanoApp.Bridge
import NanoApp.Theme

// A switch with its label: Space toggles it, a click too. `labelBefore` puts the label on the left of the
// switch (the queue's "Hold after this run"), else it follows it. `checked` and `toggled` are the Switch's.
Switch {
    id: root

    property string label
    property bool labelBefore: false
    // The label names a quantity (`V_ds`): drawn with its subscript, said plain.
    property bool quantities: false
    // ... and only a label with a subscript is rich text, which does not elide
    readonly property bool subscripted: quantities && Format.plain(label) !== label
    // Key caps after the switch ("L"): the key that does the same.
    property var keys: []
    readonly property real keysSpace: keys.length > 0 ? caps.implicitWidth + Theme.space2 : 0

    text: subscripted ? Format.rich(label) : quantities ? Format.plain(label) : label
    spacing: Theme.space2
    leftPadding: 0
    rightPadding: keysSpace
    topPadding: 0
    bottomPadding: 0
    // a label too long for its cell takes a second line, never cut
    implicitHeight: Math.max(Theme.controlHeightSmall, words.implicitHeight)
    // the text item holds the room of the track as padding; the key caps sit in the switch's own
    implicitWidth: (label !== "" ? words.implicitWidth : track.width) + keysSpace
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus

    Accessible.name: quantities ? Format.plain(label) : label
    Accessible.role: Accessible.CheckBox
    Accessible.checkable: true
    Accessible.checked: checked
    Accessible.focusable: true

    // Enter too: while a run goes, Space is the page's and pauses it. Ctrl+Enter goes on up.
    Keys.onReturnPressed: event => flipOn(event)
    Keys.onEnterPressed: event => flipOn(event)
    function flipOn(event: var): void {
        if (event.modifiers & Qt.ControlModifier)
            event.accepted = false
        else if (!event.isAutoRepeat)
            click()
    }

    indicator: Rectangle {
        id: track

        objectName: "track"
        x: root.labelBefore ? root.width - width - root.keysSpace : 0
        y: (root.height - height) / 2
        width: Theme.space6
        height: Theme.space4 + Theme.focusWidth
        radius: height / 2
        color: !root.enabled ? Theme.surfaceSunken
            : root.checked ? Theme.accent
            : root.hovered ? Theme.textMuted : Theme.outline
        opacity: root.enabled ? 1 : 0.6

        Rectangle {
            objectName: "thumb"
            x: root.checked ? parent.width - width - 2 : 2
            y: 2
            width: parent.height - Theme.space1
            height: width
            radius: width / 2
            color: Theme.markStroke

            Behavior on x {
                NumberAnimation {
                    duration: Theme.durationFast
                }
            }
        }

        FocusRing {
            visible: root.visualFocus
            controlRadius: track.radius
        }
    }

    AppKeys {
        id: caps

        small: true
        keys: root.keys
        x: root.width - width
        y: (root.height - height) / 2
    }

    contentItem: Text {
        id: words

        leftPadding: root.labelBefore ? 0 : track.width + root.spacing
        rightPadding: root.labelBefore ? track.width + root.spacing : 0
        text: root.text
        textFormat: root.subscripted ? Text.RichText : root.quantities ? Text.PlainText : Text.AutoText
        clip: root.subscripted
        wrapMode: Text.Wrap
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
        color: root.enabled ? Theme.text : Theme.textDisabled
        font.family: Theme.fontFamily
        font.pixelSize: Theme.textBody
    }
}
