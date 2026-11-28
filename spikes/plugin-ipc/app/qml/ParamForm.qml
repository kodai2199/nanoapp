pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

// Form generated from manifest.params: no per-parameter QML.
ColumnLayout {
    id: root

    required property var bridge
    property bool valid: true

    spacing: 6

    function refresh() {
        for (let i = 0; i < repeater.count; i++) {
            const item = repeater.itemAt(i) as ParamRow;
            if (item && !item.field.acceptableInput) {
                valid = false;
                return;
            }
        }
        valid = true;
    }

    // Name -> number for every field that holds a parsable value.
    function values() {
        const out = {};
        for (let i = 0; i < repeater.count; i++) {
            const item = repeater.itemAt(i) as ParamRow;
            const v = item.param.type === "int" ? parseInt(item.field.text) : parseFloat(item.field.text);
            if (!isNaN(v))
                out[item.param.name] = v;
        }
        return out;
    }

    Repeater {
        id: repeater

        model: root.bridge.manifest.params || []
        onItemAdded: root.refresh()

        delegate: ParamRow {
            required property var modelData

            Layout.fillWidth: true
            param: modelData
            locked: root.bridge.running
            onEdited: root.refresh()
        }
    }
}
