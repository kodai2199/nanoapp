import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// One large reading: the value as formatted text, and its unit smaller and muted, on one baseline.
// `muted`: for a dash, when there is nothing to read.
RowLayout {
    id: root

    property string label
    property string value
    property string unit
    property bool muted: false

    spacing: Theme.space1
    Accessible.role: Accessible.StaticText
    Accessible.name: (label !== "" ? label + " " : "") + (unit !== "" ? value + " " + unit : value)

    Text {
        objectName: "readingLabel"
        visible: root.label !== ""
        text: root.label
        color: Theme.textMuted
        font.family: Theme.fontFamily
        font.pixelSize: Theme.textDetail
        font.weight: Theme.weightMedium
        Layout.alignment: Qt.AlignBaseline
    }
    Text {
        text: root.value
        color: root.muted ? Theme.textMuted : Theme.text
        elide: Text.ElideRight
        font.family: Theme.fontFamily
        font.pixelSize: Theme.textReading
        font.weight: root.muted ? Theme.weightMedium : Theme.weightBold
        font.features: Theme.tabularDigits
        Layout.alignment: Qt.AlignBaseline
        Layout.fillWidth: true
        Layout.maximumWidth: Math.ceil(implicitWidth)
        Layout.minimumWidth: 0
    }
    Text {
        visible: root.unit !== ""
        text: root.unit
        color: Theme.textMuted
        font.family: Theme.fontFamily
        font.pixelSize: Theme.textName
        font.weight: Theme.weightMedium
        Layout.alignment: Qt.AlignBaseline
    }
}
