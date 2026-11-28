import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// Text from the theme. role: "body", "muted", "small", "title", "display" or "strong".
Label {
    property string role: "body"
    // True: wrap onto several lines (the width must be set); false: one line, elided.
    property bool wrap: false

    color: role === "muted" || role === "small" ? Theme.textMuted : Theme.text
    font.family: Theme.fontFamily
    font.pixelSize: role === "display" ? Theme.textDisplay
        : role === "title" ? Theme.textTitle
        : role === "small" ? Theme.textSmall
        : Theme.textBody
    font.weight: role === "display" || role === "title" || role === "strong"
        ? Theme.weightBold : Theme.weightRegular
    // In a layout a label may be squeezed to nothing; it elides, or wraps.
    Layout.minimumWidth: 0
    elide: wrap ? Text.ElideNone : Text.ElideRight
    wrapMode: wrap ? Text.Wrap : Text.NoWrap
}
