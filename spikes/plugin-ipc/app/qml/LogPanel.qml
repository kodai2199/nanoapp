pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Scrolling worker log fed by bridge.logLine, capped at maxLines.
Pane {
    id: root

    required property var bridge
    readonly property int maxLines: 500

    Connections {
        target: root.bridge

        function onLogLine(line) {
            model.append({
                line: line
            });
            if (model.count > root.maxLines)
                model.remove(0, model.count - root.maxLines);
            view.positionViewAtEnd();
        }
    }

    ListModel {
        id: model
    }

    ColumnLayout {
        anchors.fill: parent

        Label {
            text: "Log"
            font.bold: true
        }
        ListView {
            id: view

            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: model
            ScrollBar.vertical: ScrollBar {}

            delegate: Label {
                required property string line

                text: line
                width: view.width
                wrapMode: Text.Wrap
                font.family: "monospace"
                font.pixelSize: 11
            }
        }
    }
}
