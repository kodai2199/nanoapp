pragma Singleton
// Generated from src/nanoapp/logo.json by scripts/logo.py on the branch logo-generator. Do not edit.
import QtQuick

QtObject {
    readonly property color tile: "#12151c"
    readonly property color dot: "#5eead4"
    readonly property color splash: "#0a0c11"
    readonly property color word: "#e8ecf2"
    readonly property color wordMuted: "#8b95a5"
    readonly property string fontFamily: "Space Grotesk"  // lint-ok: font family, not text
    readonly property string wordStrong: "nano"  // lint-ok: brand wordmark, not translated
    readonly property string wordLight: "app"  // lint-ok: brand wordmark, not translated
    readonly property int wordStrongWeight: 500
    readonly property int wordLightWeight: 300
    readonly property real box: 130
    readonly property int grid: 5
    readonly property real tileRadius: 28
    readonly property real wordSize: 46
    readonly property real wordSpacing: -1
    readonly property real splashMark: 96
    readonly property real settleOffset: 30
    readonly property bool introAlways: true
    readonly property int strokeCount: 10
    readonly property var dots: [
        { x: 25, y: 25, r: 4, opacity: 0.063, stroke: -1 },
        { x: 45, y: 25, r: 4, opacity: 0.075, stroke: -1 },
        { x: 65, y: 25, r: 4, opacity: 0.294, stroke: -1 },
        { x: 85, y: 25, r: 4, opacity: 0.228, stroke: -1 },
        { x: 105, y: 25, r: 4, opacity: 0.185, stroke: -1 },
        { x: 25, y: 45, r: 6.6, opacity: 0.857, stroke: 3 },
        { x: 45, y: 45, r: 6.621, opacity: 0.872, stroke: 4 },
        { x: 65, y: 45, r: 6.545, opacity: 0.818, stroke: 5 },
        { x: 85, y: 45, r: 6.65, opacity: 0.893, stroke: 6 },
        { x: 105, y: 45, r: 4, opacity: 0.235, stroke: -1 },
        { x: 25, y: 65, r: 6.551, opacity: 0.822, stroke: 2 },
        { x: 45, y: 65, r: 4, opacity: 0.097, stroke: -1 },
        { x: 65, y: 65, r: 4, opacity: 0.243, stroke: -1 },
        { x: 85, y: 65, r: 4, opacity: 0.184, stroke: -1 },
        { x: 105, y: 65, r: 6.53, opacity: 0.807, stroke: 7 },
        { x: 25, y: 85, r: 6.588, opacity: 0.848, stroke: 1 },
        { x: 45, y: 85, r: 4, opacity: 0.13, stroke: -1 },
        { x: 65, y: 85, r: 4, opacity: 0.188, stroke: -1 },
        { x: 85, y: 85, r: 4, opacity: 0.131, stroke: -1 },
        { x: 105, y: 85, r: 6.793, opacity: 0.995, stroke: 8 },
        { x: 25, y: 105, r: 6.8, opacity: 1, stroke: 0 },
        { x: 45, y: 105, r: 4, opacity: 0.271, stroke: -1 },
        { x: 65, y: 105, r: 4, opacity: 0.106, stroke: -1 },
        { x: 85, y: 105, r: 4, opacity: 0.094, stroke: -1 },
        { x: 105, y: 105, r: 6.8, opacity: 1, stroke: 9 }
    ]
    readonly property var flatDots: [
        { x: 25, y: 25, r: 4, opacity: 0.22, stroke: -1 },
        { x: 45, y: 25, r: 4, opacity: 0.22, stroke: -1 },
        { x: 65, y: 25, r: 4, opacity: 0.22, stroke: -1 },
        { x: 85, y: 25, r: 4, opacity: 0.22, stroke: -1 },
        { x: 105, y: 25, r: 4, opacity: 0.22, stroke: -1 },
        { x: 25, y: 45, r: 6.5, opacity: 1, stroke: 3 },
        { x: 45, y: 45, r: 6.5, opacity: 1, stroke: 4 },
        { x: 65, y: 45, r: 6.5, opacity: 1, stroke: 5 },
        { x: 85, y: 45, r: 6.5, opacity: 1, stroke: 6 },
        { x: 105, y: 45, r: 4, opacity: 0.22, stroke: -1 },
        { x: 25, y: 65, r: 6.5, opacity: 1, stroke: 2 },
        { x: 45, y: 65, r: 4, opacity: 0.22, stroke: -1 },
        { x: 65, y: 65, r: 4, opacity: 0.22, stroke: -1 },
        { x: 85, y: 65, r: 4, opacity: 0.22, stroke: -1 },
        { x: 105, y: 65, r: 6.5, opacity: 1, stroke: 7 },
        { x: 25, y: 85, r: 6.5, opacity: 1, stroke: 1 },
        { x: 45, y: 85, r: 4, opacity: 0.22, stroke: -1 },
        { x: 65, y: 85, r: 4, opacity: 0.22, stroke: -1 },
        { x: 85, y: 85, r: 4, opacity: 0.22, stroke: -1 },
        { x: 105, y: 85, r: 6.5, opacity: 1, stroke: 8 },
        { x: 25, y: 105, r: 6.5, opacity: 1, stroke: 0 },
        { x: 45, y: 105, r: 4, opacity: 0.22, stroke: -1 },
        { x: 65, y: 105, r: 4, opacity: 0.22, stroke: -1 },
        { x: 85, y: 105, r: 4, opacity: 0.22, stroke: -1 },
        { x: 105, y: 105, r: 6.5, opacity: 1, stroke: 9 }
    ]
    readonly property int loaderPeriod: 1800
    readonly property int settleMin: 1000
    readonly property int settleMax: 1500
    readonly property int settleDelay: 250
    readonly property int slideAt: 1650
    readonly property int slideDuration: 650
    readonly property int letterAt: 1800
    readonly property int letterStep: 60
    readonly property int letterDuration: 380
    readonly property int hold: 400
}
