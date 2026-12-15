import QtQuick
import NanoApp.Theme

// The card of a chart's hovering reading: its lines go in and it sizes itself round them.
Rectangle {
    default property alias lines: column.data

    width: column.implicitWidth + Theme.space3 * 2
    height: column.implicitHeight + Theme.space2 * 2
    radius: Theme.radiusMedium
    color: Theme.surfaceCard
    border.width: Theme.borderWidth
    border.color: Theme.dividerStrong

    Column {
        id: column
        x: Theme.space3
        y: Theme.space2
    }
}
