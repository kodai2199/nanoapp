import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Bridge
import NanoApp.Theme

// Text theme. role: the six sizes of the frame, "caps", "detail", "body", "name", "number" and "title", and "card" (a card's title),
// or an older one ("muted", "small", "strong").
Label {
    property string role: "body"
    // True: wrap onto lines (the width must be set); false: one line, elided.
    property bool wrap: false
    // The text of a label that names quantities (`V_ds`), in place of `text`: its subscripts are drawn and no
    // "_" shows; its accessible name is the letters plain. Only a text with a subscript is rich text, which
    // does not elide (a one-line one is clipped); any other is plain, markup in it shown as written.
    property string quantity
    readonly property bool subscripted: quantity !== "" && Format.plain(quantity) !== quantity

    text: subscripted ? Format.rich(quantity) : Format.plain(quantity)
    textFormat: subscripted ? Text.RichText : quantity !== "" ? Text.PlainText : Text.AutoText
    clip: subscripted && !wrap
    Accessible.name: quantity !== "" ? Format.plain(quantity) : text
    color: role === "muted" || role === "small" || role === "detail" || role === "caps"
        ? Theme.textMuted : Theme.text
    font.family: Theme.fontFamily
    font.pixelSize: role === "title" ? Theme.textTitle
        : role === "card" ? Theme.textCardTitle
        : role === "number" ? Theme.textNumber
        : role === "name" ? Theme.textName
        : role === "caps" ? Theme.textCaps
        : role === "detail" || role === "small" ? Theme.textDetail
        : Theme.textBody
    font.weight: role === "title" || role === "strong" || role === "caps"
        || role === "name" || role === "number" || role === "card" ? Theme.weightBold : Theme.weightRegular
    font.capitalization: role === "caps" ? Font.AllUppercase : Font.MixedCase
    font.letterSpacing: role === "caps" ? Theme.letterSpacingCaps : 0
    font.features: role === "number" || role === "detail" ? Theme.tabularDigits : ({})
    // In a layout it may be squeezed to nothing; it elides, or wraps.
    Layout.minimumWidth: 0
    elide: wrap ? Text.ElideNone : Text.ElideRight
    wrapMode: wrap ? Text.Wrap : Text.NoWrap
}
