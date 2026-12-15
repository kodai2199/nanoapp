pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Theme

// The startup screen: it covers its parent in the logo's own dark, with the mark and the wordmark beside it.
// `full` (the first start ever) plays the whole opening: the dots settle into the mark, the mark slides to the
// left, the letters of the word rise one after another. Otherwise the settled mark and word show at once.
// Either way it fades out and says `finished()` once it is `ready` (the window drew its first frame) and the
// opening is over; a click or a key during the opening skips to the end of it. While it shows it takes every
// click and key. Every value of the motion is a function of `t`, the time in ms; nothing keeps a state.
Rectangle {
    id: root

    property bool full: false
    property bool ready: false
    // Whether `full` is not known yet (the settings are not read): the logo waits at the start of the
    // opening and goes on, whole or settled, once this is false.
    property bool pending: false
    // The motion's clock, in ms. The opening is over at `settledAt`.
    property real t: 0
    readonly property int letters: LogoSpec.wordStrong.length + LogoSpec.wordLight.length
    readonly property real settledAt: Math.max(LogoSpec.letterAt + (letters - 1) * LogoSpec.letterStep + LogoSpec.letterDuration,
        LogoSpec.slideAt + LogoSpec.slideDuration, LogoSpec.settleDelay + LogoSpec.settleMax)
    readonly property real unit: LogoSpec.splashMark / LogoSpec.box
    readonly property real gap: LogoSpec.splashMark / 4
    // Where the mark ends up and where it starts, relative to the pair of mark and word centred in the window.
    readonly property real markHome: (width - (LogoSpec.splashMark + gap + word.width)) / 2
    readonly property real markStart: (width - LogoSpec.splashMark) / 2
    readonly property real slide: ease(clamp((t - LogoSpec.slideAt) / LogoSpec.slideDuration), true)
    // The opening is over, and the screen is going or gone.
    property bool settled: false
    property bool fading: false

    signal finished

    function clamp(x) {
        return Math.min(1, Math.max(0, x))
    }
    // 0 to 1 eased: out (fast first, slow at the end) or in and out.
    function ease(x, inOut) {
        return inOut ? 0.5 - 0.5 * Math.cos(Math.PI * x) : 1 - Math.pow(1 - x, 3)
    }
    // The opening ends at once: the motion is complete and the fade comes when the window is ready.
    function skip() {
        if (settled)
            return
        opening.stop()
        t = settledAt
        settled = true
        fadeWhenReady()
    }
    function begin() {
        if (full) {
            opening.start()
        } else {
            t = settledAt
            settled = true
            fadeWhenReady()
        }
    }
    function fadeWhenReady() {
        if (!settled || !ready || fading)
            return
        fading = true
        fade.start()
    }

    anchors.fill: parent
    color: LogoSpec.splash
    focus: true
    Accessible.ignored: true
    onReadyChanged: fadeWhenReady()
    onPendingChanged: if (!pending) begin()
    Component.onCompleted: {
        forceActiveFocus()
        if (!pending)
            begin()
    }
    Keys.onPressed: event => {
        if (full)
            skip()
        event.accepted = true
    }
    Keys.onReleased: event => event.accepted = true

    SequentialAnimation {
        id: opening

        NumberAnimation {
            target: root
            property: "t"
            from: 0
            to: root.settledAt
            duration: root.settledAt
        }
        PauseAnimation {
            duration: LogoSpec.hold
        }
        ScriptAction {
            script: {
                root.settled = true
                root.fadeWhenReady()
            }
        }
    }
    NumberAnimation {
        id: fade

        target: root
        property: "opacity"
        to: 0
        duration: Theme.durationNormal
        onFinished: root.finished()
    }
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.AllButtons
        hoverEnabled: true
        onClicked: if (root.full) root.skip()
        onWheel: wheel => wheel.accepted = true
    }
    Item {
        id: mark

        x: root.markStart + (root.markHome - root.markStart) * root.slide
        y: (root.height - LogoSpec.splashMark) / 2
        width: LogoSpec.splashMark
        height: width

        Rectangle {
            anchors.fill: parent
            radius: LogoSpec.tileRadius * root.unit
            color: LogoSpec.tile
        }
        Repeater {
            model: LogoSpec.dots

            Rectangle {
                id: dot

                required property var modelData
                // Where the dot comes from and when, drawn once: the settling is motion, not the brightness.
                readonly property real fromX: (Math.random() * 2 - 1) * LogoSpec.settleOffset
                readonly property real fromY: (Math.random() * 2 - 1) * LogoSpec.settleOffset
                readonly property real delay: Math.random() * LogoSpec.settleDelay
                readonly property real length: LogoSpec.settleMin + Math.random() * (LogoSpec.settleMax - LogoSpec.settleMin)
                readonly property real arrived: root.ease(root.clamp((root.t - delay) / length), false)
                readonly property real r: modelData.r * (0.6 + 0.4 * arrived)

                x: (modelData.x + fromX * (1 - arrived) - r) * root.unit
                y: (modelData.y + fromY * (1 - arrived) - r) * root.unit
                width: r * 2 * root.unit
                height: width
                radius: width / 2
                color: LogoSpec.dot
                opacity: modelData.opacity * (0.25 + 0.75 * arrived)
            }
        }
    }
    Row {
        id: word

        x: mark.x + LogoSpec.splashMark + root.gap
        y: (root.height - height) / 2
        spacing: LogoSpec.wordSpacing

        Repeater {
            model: (LogoSpec.wordStrong + LogoSpec.wordLight).split("")

            Text {
                id: letter

                required property string modelData
                required property int index
                readonly property bool strong: index < LogoSpec.wordStrong.length
                readonly property real shown: root.ease(root.clamp((root.t - LogoSpec.letterAt - index * LogoSpec.letterStep) / LogoSpec.letterDuration), false)

                text: modelData
                color: strong ? LogoSpec.word : LogoSpec.wordMuted
                font.family: LogoSpec.fontFamily
                font.pixelSize: LogoSpec.wordSize
                font.weight: strong ? LogoSpec.wordStrongWeight : LogoSpec.wordLightWeight
                opacity: shown
                transform: Translate {
                    y: (1 - letter.shown) * 10 * root.unit
                }
            }
        }
    }
}
