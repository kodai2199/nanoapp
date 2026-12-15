pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Controls

// The limit fields of one role, one per limit, laid out by whatever holds them: the card of a
// role and the open row of a list member. The text typed is the field's own (BenchLimitField);
// this gives each field its limit from `entry` and hands on what was typed.
Repeater {
    id: root

    // What `Bench` says of the role.
    required property var entry
    // The member's fields are shown only when its editor is open.
    property bool open: true
    property bool locked: false
    // A limit typed and not yet handed to the bench: Confirm limits shows.
    readonly property bool pending: {
        for (let i = 0; i < root.count; i++) {
            if ((root.itemAt(i) as BenchLimitField)?.pending)
                return true
        }
        return false
    }

    // A field outlives its limit for a moment when the role changes: reads blank, never undefined.
    function limitAt(index: int): var {
        return root.entry.limits[index] ?? BenchWords.blankLimit
    }

    // The controls, in Tab order.
    function stops(): var {
        const found = []
        for (let i = 0; i < root.count; i++)
            found.push((root.itemAt(i) as BenchLimitField).field)
        return found
    }

    function send(): void {
        for (let i = 0; i < root.count; i++)
            (root.itemAt(i) as BenchLimitField).send()
    }

    model: root.open ? root.entry.limits.length : 0

    BenchLimitField {
        id: field

        required property int index
        // `root` is null while the holder is torn down and the delegate is still told to update:
        // the delegate reads it once here, and the bindings below read these.
        readonly property var shown: root ? root.limitAt(index) : BenchWords.blankLimit
        readonly property var owner: root ? root.entry : null

        objectName: "limitField"
        enabled: !root.locked
        // A third each; a label that does not fit elides.
        Layout.preferredWidth: 1
        Layout.minimumWidth: 0
        role: field.owner ? field.owner.name : ""
        limit: field.shown.name
        label: BenchWords.limitLabel(field.shown.name, field.shown.label)
        unit: field.shown.unit
        saved: field.shown.text
        preset: field.shown.defaultText !== "" ? BenchWords.limitValue(field.shown, field.shown.defaultText) : ""
        good: field.shown.good
        fromFile: field.shown.fromFile
        error: field.shown.error
        warn: field.shown.text === "" && field.shown.defaultText === "" && !!field.owner && !field.owner.accepted
    }
}
