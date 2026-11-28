import QtQuick
import NanoApp.Theme

// A small spinner: three quarters of a ring, turning.
Item {
    id: root

    property bool running: true
    property color color: Theme.accent
    property int size: Theme.icon

    implicitWidth: size
    implicitHeight: size
    visible: running
    Accessible.ignored: true

    Canvas {
        id: arc

        anchors.fill: parent
        onPaint: {
            const ctx = getContext("2d")  // lint-ok: Canvas API word, not text
            ctx.reset()
            ctx.strokeStyle = root.color
            ctx.lineWidth = Theme.focusWidth
            ctx.lineCap = "round"  // lint-ok: Canvas API word, not text
            ctx.beginPath()
            ctx.arc(width / 2, height / 2, (width - Theme.focusWidth) / 2, 0, Math.PI * 3 / 2)
            ctx.stroke()
        }
        Connections {
            target: root

            function onColorChanged() {
                arc.requestPaint()
            }
        }
    }
    RotationAnimator {
        target: arc
        from: 0
        to: 360
        // One turn in 720 ms.
        duration: Theme.durationNormal * 2 * 2
        loops: Animation.Infinite
        running: root.running && root.visible
    }
}
