import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls

// The log of a run: `lines`, a list of `{time, level, source, text}`, in a log view; Ctrl+C on selected lines
// copies them (`copied` says what, the clipboard is the window's).
AppCard {
    id: root
    objectName: "runLogCard"

    property var lines: []
    // A live log instead of `lines`: a model with the four roles and `key`, `args` that the caller owns (the run's);
    // its lines are worded here from their key (`RunWords.logText`), where `lines` come worded.
    property var source: null
    readonly property alias view: log
    readonly property alias emptyLabel: emptyLabel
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

    padding: Theme.space3

    ListModel {
        id: linesModel
    }
    AppLogView {
        id: log
        wording: root.source !== null ? (line => RunWords.logText(line.key, line.args, line.text)) : null
        objectName: "runLog"
        title: qsTr("Log")
        minLines: 6
        maxLines: 10
        Layout.fillWidth: true
        onCopy: text => root.copied(text)

        AppLabel {
            id: emptyLabel
            objectName: "runLogEmpty"
            visible: log.lineCount === 0
            anchors.centerIn: parent
            text: qsTr("The log is empty")
            role: "muted"
        }
    }
}
