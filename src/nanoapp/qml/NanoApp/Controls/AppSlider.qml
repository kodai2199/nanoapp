import QtQuick
import QtQuick.Controls.Basic
import NanoApp.Theme

// A slider over a number's range `lo` to `hi`, beside the field that types it. `number` is what it shows (one
// outside the range sits at the end, one between its positions stays where it is), `numberMoved` what a drag or
// a key chose: a `log` slider spaces the decades equally, a `step` snaps to it, a free one gives four digits.
Slider {
    id: root
    property real lo: 0
    property real hi: 1
    property bool log: false
    property real step: 0
    property real number: lo
    property string label
    signal numberMoved(real number)
    function place(n: real): real {
        const clamped = Math.min(Math.max(n, lo), hi)
        return log ? Math.log(clamped / lo) / Math.log(hi / lo) : (clamped - lo) / (hi - lo)
    }
    function at(position: real): real {
        let found = log ? lo * Math.pow(hi / lo, position) : lo + position * (hi - lo)
        if (step > 0)
            found = log ? Math.round(found / step) * step : lo + Math.round((found - lo) / step) * step
        return Math.min(Math.max(Number(found.toPrecision(step > 0 ? 12 : 4)), lo), hi)
    }
    from: 0
    to: 1
    value: place(number)
    stepSize: step > 0 && !log ? step / (hi - lo) : 0
    snapMode: stepSize > 0 ? Slider.SnapAlways : Slider.NoSnap
    focusPolicy: Qt.StrongFocus
    implicitHeight: Theme.controlHeight
    implicitWidth: Theme.sliderWidth
    Accessible.name: label
    onMoved: numberMoved(at(value))
    background: Rectangle {
        x: root.leftPadding + handle.width / 2
        y: root.topPadding + (root.availableHeight - height) / 2
        width: root.availableWidth - handle.width
        height: Theme.space1
        radius: height / 2
        color: Theme.surfaceSunken
        Rectangle {
            width: root.visualPosition * parent.width
            height: parent.height
            radius: parent.radius
            color: root.enabled ? Theme.accent : Theme.textDisabled
        }
    }
    handle: Rectangle {
        id: handle
        x: root.leftPadding + root.visualPosition * (root.availableWidth - width)
        y: root.topPadding + (root.availableHeight - height) / 2
        width: Theme.space4 + Theme.space1
        height: width
        radius: width / 2
        color: Theme.surfaceCard
        border.width: Theme.focusWidth
        border.color: root.enabled ? Theme.accent : Theme.textDisabled
        FocusRing {
            visible: root.visualFocus
            controlRadius: parent.radius
        }
    }
}
