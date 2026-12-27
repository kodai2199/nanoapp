import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// A line that says what is wrong (tone "danger") or what to mind ("warning"), wrapped; not shown when empty.
AppLabel {
    property string tone: "danger"

    color: tone === "warning" ? Theme.warning : Theme.danger
    wrap: true
    visible: text !== ""
    Layout.fillWidth: true
}
