pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// The switches of a plot's view, for the plot of a run and for Compare: they change only the view, never the
// declaration. `feed` is the plot's first `PlotFeed` (the switches are held there, once for both axes), `entry` its
// declaration (`logX`, `last`: the declared number of last points, `ranged`: a range is declared). Filled
// to the card's width the switches sit at the right.
RowLayout {
    id: root

    property var feed: null
    property var entry: null
    readonly property alias logXSwitch: logXSwitch
    readonly property alias logSwitch: logSwitch

    spacing: Theme.space4

    // a switch of the feed, shown again from it whenever it is turned
    component Toggle: AppSwitch {
        required property string prop

        labelBefore: true
        checked: root.feed ? root.feed[prop] : false
        onToggled: {
            if (root.feed)
                root.feed[prop] = checked
            checked = Qt.binding(() => root.feed ? root.feed[prop] : false)
        }
    }

    Item {
        visible: root.Layout.fillWidth
        Layout.fillWidth: true
    }
    // only a plot whose declaration has a log x axis can turn it off and on again
    Toggle {
        id: logXSwitch
        objectName: "logXSwitch"
        prop: "logX" // lint-ok: a property name, not shown
        visible: root.entry?.logX === true
        label: qsTr("Logarithmic x axis")
        keys: [KeyLabels.shiftL]
    }
    Toggle {
        id: logSwitch
        objectName: "logSwitch"
        prop: "logY" // lint-ok: a property name, not shown
        visible: root.entry !== null && root.entry.kind !== "map"
        label: logXSwitch.visible ? qsTr("Logarithmic y axis") : qsTr("Logarithmic scale")
        keys: [KeyLabels.l]
    }
    // the last points of a plot that declares them, and their number
    Toggle {
        id: lastSwitch
        objectName: "lastSwitch"
        prop: "last" // lint-ok: a property name, not shown
        visible: (root.entry?.last ?? 0) > 0
        label: qsTr("Last points")
    }
    AppNumberField {
        objectName: "lastField"
        compact: true
        visible: lastSwitch.visible
        accessibleName: qsTr("Number of last points")
        text: root.feed ? String(root.feed.lastN) : ""
        step: 1
        lower: 2
        Layout.alignment: Qt.AlignVCenter
        onStepped: value => root.feed.lastN = Number(value)
        onAccepted: apply()
        onEdited: apply()
        function apply(): void {
            const n = parseInt(text)
            if (root.feed && n >= 2)
                root.feed.lastN = n
            text = Qt.binding(() => root.feed ? String(root.feed.lastN) : "")
        }
    }
    Toggle {
        id: fitSwitch
        objectName: "fitSwitch"
        prop: "fit" // lint-ok: a property name, not shown
        visible: root.entry?.ranged === true
        label: qsTr("Fit to data")
    }
}
