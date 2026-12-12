pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The window's bottom line: the keys that work now (`hints`, from the window), the instruments in use,
// a change just made and the state of the run.
AppStatusLine {
    id: statusLine

    required property var win
    // One line for a change just made (it goes after a while), and the project its "Show" opens
    // the Runs of ("" for none).
    property string notice
    property string noticeProject

    objectName: "statusLine"
    readonly property Item entryBox: statusEntries
    readonly property alias entryRows: entryRepeater
    readonly property alias runLabel: runLabel
    readonly property alias awakeLabel: awakeLabel
    readonly property var entries: BenchWords.statusTexts(Bench.statusItems, Bench.roles, Bench.notSafe)
    readonly property bool entriesShown: statusLine.win.inProject && entries.length > 0
    trailingShown: entriesShown || statusLine.notice !== ""
    stateText: entriesShown || !statusLine.win.inProject ? "" : qsTr("No instruments in use")
    Layout.fillWidth: true

    // One entry per instrument in use, and one for each role that works without limits. When they
    // do not fit, the first one that does not (from the right) is cut from its left, with an
    // ellipsis, and the ones left of it are not shown: no letter is ever cut in half.
    Item {
        id: statusEntries

        // What each entry wants, as the entries themselves report it.
        property var naturals: []
        readonly property real gap: Theme.space4
        // The least an entry shows when it is cut: its dot and some letters.
        readonly property real shortest: Theme.space7 * 2
        // `x` and `width` of each entry: right to left, each takes what it wants while there is room.
        readonly property var places: {
            const xs = []
            const widths = []
            let right = width
            for (let i = statusLine.entries.length - 1; i >= 0; i--) {
                const natural = naturals[i] ?? 0
                const taken = Math.min(natural, right)
                if (taken < Math.min(natural, shortest)) {
                    xs[i] = 0
                    widths[i] = 0
                    right = 0
                } else {
                    xs[i] = right - taken
                    widths[i] = taken
                    right = xs[i] - gap
                }
            }
            return { xs: xs, widths: widths }
        }

        function measured(index, wanted) {
            if (naturals[index] === wanted)
                return
            const found = naturals.slice()
            found[index] = wanted
            naturals = found
        }

        visible: statusLine.entriesShown
        implicitWidth: naturals.slice(0, statusLine.entries.length).reduce((sum, one) => sum + one + gap, 0) - gap
        Layout.fillHeight: true
        Layout.maximumWidth: Math.max(0, statusLine.width / 2)
        Layout.preferredWidth: Math.min(implicitWidth, Layout.maximumWidth)

        Repeater {
            id: entryRepeater
            model: statusLine.entries

            AppStateDot {
                id: entry
                objectName: "statusEntry"
                dangerText: true

                required property var modelData
                required property int index

                quiet: true
                maxLines: 1
                elide: Text.ElideLeft
                status: modelData.status
                text: modelData.text
                x: statusEntries.places.xs[index] ?? 0
                width: statusEntries.places.widths[index] ?? 0
                visible: width > 0
                anchors.verticalCenter: parent ? parent.verticalCenter : undefined
                onNaturalWidthChanged: statusEntries.measured(index, naturalWidth)
                Component.onCompleted: statusEntries.measured(index, naturalWidth)
            }
        }
    }

    // A change just made, said once, with the way to see where it went.
    RowLayout {
        objectName: "statusNotice"
        visible: statusLine.notice !== ""
        spacing: Theme.space2
        Layout.alignment: Qt.AlignVCenter
        Layout.maximumWidth: statusLine.width * 0.45
        AppLabel {
            objectName: "statusNoticeText"
            text: statusLine.notice
            role: "detail"
            color: Theme.textSecondary
            elide: Text.ElideRight
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
        AppButton {
            objectName: "statusNoticeShow"
            visible: statusLine.noticeProject !== ""
            text: qsTr("Show")
            variant: "quiet"
            small: true
            onClicked: statusLine.showNotice()
        }
    }
    // What a run says on every section: its state and, while it goes, how long (it is the Experiments page's too).
    AppLabel {
        id: runLabel
        objectName: "statusRun"
        visible: statusLine.win.inProject && text !== ""
        text: {
            const run = Run.busy ? RunWords.statusText(Run.state, Run.elapsed) : ""
            return Queue.on && Queue.position > 0 ? ExperimentWords.queueStatus(Queue.position, Queue.total, run) : run
        }
        role: "detail"
        color: Run.state === "running" || Run.state === "starting" ? Theme.textSecondary : Theme.warning
        elide: Text.ElideRight
        Layout.alignment: Qt.AlignVCenter
        Layout.maximumWidth: statusLine.width * 0.3
    }
    // The PC may sleep during the run: said quietly here and on the page.
    AppLabel {
        id: awakeLabel
        objectName: "statusAwake"
        visible: statusLine.win.inProject && Run.awakeProblem !== ""
        text: Run.awakeProblem
        role: "detail"
        color: Theme.warning
        elide: Text.ElideRight
        Layout.alignment: Qt.AlignVCenter
        Layout.maximumWidth: statusLine.width * 0.3
    }
    function say(text: string, project: string): void {
        statusLine.notice = text
        statusLine.noticeProject = project ?? ""
        noticeTimer.restart()
    }

    // The notice's "Show": the Runs of the project its runs went to.
    function showNotice(): void {
        const path = statusLine.noticeProject
        statusLine.notice = ""
        statusLine.noticeProject = ""
        if (path === "")
            return
        Navigator.showRunsOf(path)
        statusLine.win.changed()
    }

    Timer {
        id: noticeTimer
        interval: 10000
        onTriggered: {
            statusLine.notice = ""
            statusLine.noticeProject = ""
        }
    }
}
