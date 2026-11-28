import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: window

    width: 1180
    height: 720
    visible: true
    title: "plugin-ipc spike"

    // The Python Backend, set as a context property by main.py.
    readonly property var api: backend

    RowLayout {
        anchors.fill: parent
        anchors.margins: 8
        spacing: 8

        // Left: generated form and run control.
        ColumnLayout {
            Layout.preferredWidth: 300
            Layout.maximumWidth: 300
            Layout.fillHeight: true
            spacing: 8

            Label {
                text: window.api.manifest.name || ""
                font.bold: true
                font.pixelSize: 16
            }
            ParamForm {
                id: form

                bridge: window.api
                Layout.fillWidth: true
            }
            RowLayout {
                Button {
                    text: "Start"
                    enabled: !window.api.running && form.valid
                    onClicked: window.api.start(form.values())
                }
                Button {
                    text: "Stop"
                    enabled: window.api.running
                    onClicked: window.api.abort()
                }
            }
            Label {
                text: `State: ${window.api.runState}`
            }
            ProgressBar {
                Layout.fillWidth: true
                value: window.api.progress
            }
            ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: window.api.errorText !== ""

                TextArea {
                    readOnly: true
                    selectByMouse: true
                    wrapMode: TextEdit.Wrap
                    text: window.api.errorText
                    font.family: "monospace"
                    font.pixelSize: 11
                }
            }
            Item {
                Layout.fillHeight: true
                visible: window.api.errorText === ""
            }
        }

        PlotPanel {
            bridge: window.api
            Layout.fillWidth: true
            Layout.fillHeight: true
        }

        // Right: monitor above log.
        ColumnLayout {
            Layout.preferredWidth: 320
            Layout.maximumWidth: 320
            Layout.fillHeight: true
            spacing: 8

            MonitorPanel {
                bridge: window.api
                Layout.fillWidth: true
            }
            LogPanel {
                bridge: window.api
                Layout.fillWidth: true
                Layout.fillHeight: true
            }
        }
    }
}
