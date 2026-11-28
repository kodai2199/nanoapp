pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Theme

// Several key caps in a row: `AppKeys { keys: ["Ctrl", ","] }`.
Row {
    id: root

    property var keys: []
    property bool small: false
    property bool onAccent: false

    spacing: Theme.space1
    Accessible.ignored: true

    Repeater {
        model: root.keys

        AppKey {
            required property string modelData

            text: modelData
            small: root.small
            onAccent: root.onAccent
        }
    }
}
