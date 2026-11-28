pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Theme

// Key caps in a row, one cap per entry: `AppKeys { keys: ["Ctrl ,", "\u21b5"] }` draws two. A chord is
// written with spaces inside one entry ("Ctrl K"); arrows are separate entries.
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
