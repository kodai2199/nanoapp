pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

// The limit fields of one channel, one per limit its kinds declare. The text typed is the field's own
// (BenchLimitField); this gives each field its limit from `entry` and hands on what was typed.
Repeater {
    id: root

    // The instrument, and what `Bench` says of the channel (`name`, `limits`).
    required property string instrument
    required property var entry
    property bool locked: false

    // A limit typed and not yet handed to the bench: Confirm limits shows.
    readonly property bool pending: {
        for (let i = 0; i < root.count; i++) {
            if ((root.itemAt(i) as BenchLimitField)?.pending)
                return true
        }
        return false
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

    model: root.entry.limits.length

    BenchLimitField {
        id: field

        required property int index
        // `root` is null while the holder is torn down and a delegate is still told to update.
        readonly property var shown: root ? (root.entry.limits[index] ?? BenchWords.blankLimit) : BenchWords.blankLimit

        objectName: "limitField"
        enabled: !root.locked
        instrument: root ? root.instrument : ""
        channel: root ? root.entry.name : ""
        limit: field.shown.name
        label: BenchWords.limitLabel(field.shown.name, field.shown.label)
        unit: field.shown.unit
        saved: field.shown.text
        preset: field.shown.defaultText !== "" ? BenchWords.limitValue(field.shown, field.shown.defaultText) : ""
        good: field.shown.good
        fromFile: field.shown.fromFile
        error: field.shown.error
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
}
