import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// Text theme. role: the six sizes of the frame, "caps", "detail", "body", "name", "number" and "title", and "card" (a card's title),
// or an older one ("muted", "small", "display", "strong").
Label {
    property string role: "body"
    // True: wrap onto lines (the width must be set); false: one line, elided.
    property bool wrap: false

    color: role === "muted" || role === "small" || role === "detail" || role === "caps"
        ? Theme.textMuted : Theme.text
    font.family: Theme.fontFamily
    font.pixelSize: role === "display" ? Theme.textDisplay
        : role === "title" ? Theme.textTitleFrame
        : role === "card" ? Theme.textCardTitle
        : role === "number" ? Theme.textNumber
        : role === "name" ? Theme.textName
        : role === "caps" ? Theme.textCaps
        : role === "detail" || role === "small" ? Theme.textDetail
        : Theme.textBodyFrame
    font.weight: role === "display" || role === "title" || role === "strong" || role === "caps"
        || role === "name" || role === "number" || role === "card" ? Theme.weightBold : Theme.weightRegular
    font.capitalization: role === "caps" ? Font.AllUppercase : Font.MixedCase
    font.letterSpacing: role === "caps" ? Theme.letterSpacingCaps : 0
    font.features: role === "number" || role === "detail" ? Theme.tabularDigits : ({})
    // In a layout it may be squeezed to nothing; it elides, or wraps.
    Layout.minimumWidth: 0
    elide: wrap ? Text.ElideNone : Text.ElideRight
    wrapMode: wrap ? Text.Wrap : Text.NoWrap
}
