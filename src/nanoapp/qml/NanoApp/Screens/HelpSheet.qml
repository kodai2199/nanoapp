pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// Help on a sheet: how the things fit together, the keys of the screen it was opened from (`hints`, the
// status line's own list, taken when it opens) and, when the app ships one, the guide.
AppDialog {
    id: root
    objectName: "helpSheet"

    // `{keys, label}` entries, the same list the status line shows.
    property var hints: []
    // The guide page of the screen Help was opened from: start, bench, experiments, run, runs or settings.
    property string page: ""

    // The five names of the chain, as the glossary says them.
    readonly property var fits: [
        { name: qsTr("User"), text: qsTr("Who is measuring. Each user has their own projects and settings.") },
        { name: qsTr("Project"), text: qsTr("One line of work: its bench and every run made in it, kept together in one folder.") },
        { name: qsTr("Bench"), text: qsTr("The instruments connected to this PC, and which channel does what in this project, each with its safety limits.") },
        { name: qsTr("Experiment"), text: qsTr("A kind of measurement that a plugin offers: a form of values and a plot.") },
        { name: qsTr("Run"), text: qsTr("One measurement: an experiment started once, with its values, data, plot and log, saved in its own folder.") }
    ]

    title: qsTr("Help")
    width: parent ? Math.min(Theme.finderWidth + Theme.space7 * 2, parent.width - Theme.space6 * 2) : Theme.finderWidth
    initialFocus: closeHelp

    AppLabel {
        text: qsTr("How it fits together")
        role: "caps"
        color: Theme.textMuted
        Layout.fillWidth: true
    }
    AppLabel {
        objectName: "helpChain"
        text: qsTr("User → Project → Bench + Experiments → Runs")
        role: "name"
        wrap: true
        Layout.fillWidth: true
    }
    ColumnLayout {
        spacing: Theme.space2
        Layout.fillWidth: true

        Repeater {
            model: root.fits

            RowLayout {
                id: entry
                required property var modelData
                spacing: Theme.space4
                Layout.fillWidth: true

                AppLabel {
                    objectName: "helpName"
                    text: entry.modelData.name
                    role: "strong"
                    Layout.preferredWidth: Theme.space7 * 2
                    Layout.alignment: Qt.AlignTop
                }
                AppLabel {
                    objectName: "helpFits"
                    text: entry.modelData.text
                    wrap: true
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                }
            }
        }
    }
    AppLabel {
        text: qsTr("Keys here")
        role: "caps"
        color: Theme.textMuted
        Layout.topMargin: Theme.space2
        Layout.fillWidth: true
    }
    ColumnLayout {
        spacing: Theme.space2
        Layout.fillWidth: true

        Repeater {
            model: root.hints

            RowLayout {
                id: hint
                required property var modelData
                spacing: Theme.space4
                Layout.fillWidth: true

                Item {
                    Layout.preferredWidth: Theme.space7 * 3
                    Layout.preferredHeight: caps.implicitHeight
                    AppKeys {
                        id: caps
                        keys: hint.modelData.keys
                        small: true
                    }
                }
                AppLabel {
                    objectName: "helpKeyLabel"
                    text: hint.modelData.label
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                }
            }
        }
    }

    AppLabel {
        objectName: "helpVersion"
        text: qsTr("NanoApp %1").arg(Shell.version)
        color: Theme.textMuted
        Layout.topMargin: Theme.space2
        Layout.fillWidth: true
    }

    buttons: [
        AppButton {
            objectName: "openGuide"
            visible: Shell.guideFile !== ""
            text: qsTr("Open guide")
            onClicked: Shell.openGuide(root.page)
        },
        AppButton {
            id: closeHelp
            objectName: "closeHelp"
            text: qsTr("Close")
            onClicked: root.close()
        }
    ]
}
