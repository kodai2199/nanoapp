import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls

// The log of a run: `lines`, a list of `{time, level, source, text}`, in a log view; Ctrl+C on selected lines
// copies them (`copied` says what, the clipboard is the window's).
Rectangle {
    id: root
    objectName: "runLogCard"

    property var lines: []
    // A live log instead of `lines`: a model with the four roles that the caller owns (the run's).
    property var source: null
    readonly property alias view: log
    // The last control of the log, and where Tab goes from it (the page's next item).
    readonly property Item lastItem: log.lastItem
    property alias tabTarget: log.tabTarget
    signal copied(string text)

    onLinesChanged: root.fill()
    onSourceChanged: root.fill()
    Component.onCompleted: root.fill()

    // The view wants a model that has its roles once it has a line: a list model, filled in one go.
    function fill() {
        if (source !== null) {
            log.model = source
            return
        }
        linesModel.clear()
        if (lines.length > 0)
            for (const line of lines)
                linesModel.append(line)
        log.model = lines.length > 0 ? linesModel : null
    }

    implicitHeight: log.implicitHeight + Theme.space3 * 2
    implicitWidth: Theme.cardMinWidth
    radius: Theme.radiusLarge
    color: Theme.surfaceCard
    border.width: Theme.borderWidth
    border.color: Theme.divider
    Layout.fillWidth: true
    Layout.minimumWidth: 0

    ListModel {
        id: linesModel
    }
    AppLogView {
        id: log
        objectName: "runLog"
        title: qsTr("Log")
        minLines: 6
        maxLines: 10
        anchors.fill: parent
        anchors.margins: Theme.space3
        onCopy: text => root.copied(text)
    }
    AppLabel {
        objectName: "runLogEmpty"
        visible: log.lineCount === 0
        anchors.centerIn: parent
        text: qsTr("The log is empty")
        role: "muted"
    }
}
