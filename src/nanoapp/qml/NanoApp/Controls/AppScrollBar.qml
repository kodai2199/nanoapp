import QtQuick
import QtQuick.Controls.Basic
import NanoApp.Theme

// The scroll bar of the lists: a thin pill from the tokens, shown while it is needed.
ScrollBar {
    id: bar

    policy: ScrollBar.AsNeeded
    contentItem: Rectangle {
        implicitWidth: Theme.space1 + Theme.borderWidth
        radius: Theme.radiusFull
        color: bar.pressed ? Theme.textMuted : bar.hovered ? Theme.outline : Theme.dividerStrong
        opacity: bar.active || bar.policy === ScrollBar.AlwaysOn ? 1 : 0
        Behavior on opacity {
            NumberAnimation {
                duration: Theme.durationNormal
            }
        }
    }
    background: null
}
