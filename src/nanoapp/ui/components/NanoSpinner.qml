import QtQuick
import QtQuick.Controls

BusyIndicator {
    id: control
    
    // Configurable properties
    property int size: 64
    property int strokeWidth: 4
    property color spinnerColor: palette.highlight
    property color trackColor: palette.mid

    implicitWidth: size
    implicitHeight: size

    contentItem: Item {
        implicitWidth: control.size
        implicitHeight: control.size

        Canvas {
            id: canvas
            anchors.fill: parent
            antialiasing: true
            
            // Forces the rotation pivot to the absolute layout center
            transformOrigin: Item.Center

            onPaint: {
                var ctx = getContext("2d");
                ctx.reset();
                
                var center = width / 2;
                // Inset the radius by half the stroke width so the edges never clip
                var radius = center - (control.strokeWidth / 2);

                // 1. Draw the faint background track
                ctx.beginPath();
                ctx.arc(center, center, radius, 0, 2 * Math.PI);
                ctx.lineWidth = control.strokeWidth;
                ctx.strokeStyle = Qt.rgba(control.trackColor.r, control.trackColor.g, control.trackColor.b, 0.2);
                ctx.stroke();

                // 2. Draw the Material arc
                ctx.beginPath();
                // Start at the top (-90 degrees) and sweep 240 degrees
                var startAngle = -Math.PI / 2;
                var endAngle = startAngle + (90 * Math.PI / 180);
                
                ctx.arc(center, center, radius, startAngle, endAngle);
                ctx.lineCap = "round"; // Gives the Material-style rounded ends
                ctx.lineWidth = control.strokeWidth;
                ctx.strokeStyle = control.spinnerColor;
                ctx.stroke();
            }

            // A flawless, hardware-agnostic rotation animation
            NumberAnimation on rotation {
                running: control.running
                loops: Animation.Infinite
                from: 0
                to: 360
                duration: 900 // 900ms provides a sleek, modern rotation speed
            }
        }
    }
}