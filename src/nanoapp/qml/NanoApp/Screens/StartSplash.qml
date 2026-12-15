import QtQuick
import NanoApp.Controls
import NanoApp.Theme

// The logo in the small window `startsplash.py` shows before anything else loads: AppSplash on its own, and
// the busy sign under it once the opening is over and the app is still loading. `known` says the settings
// are read (`fresh`: nothing seen of the opening yet); `ready` that the main window drew its frame.
Item {
    id: root

    property bool known: false
    property bool fresh: false
    property bool ready: false
    // The opening was played whole (and so is remembered), when the logo goes.
    signal handedOver(bool played)

    AppSplash {
        id: splash

        anchors.fill: parent
        full: LogoSpec.introAlways || root.fresh
        pending: !root.known && !LogoSpec.introAlways
        ready: root.ready
        onFinished: root.handedOver(full)
    }

    AppBusy {
        objectName: "loading"
        anchors.horizontalCenter: parent.horizontalCenter
        y: (parent.height + LogoSpec.splashMark) / 2 + LogoSpec.splashMark / 4
        size: 32 // the smallest size that builds the letter
        color: LogoSpec.dot
        visible: splash.settled && !splash.fading
        running: visible
    }
}
