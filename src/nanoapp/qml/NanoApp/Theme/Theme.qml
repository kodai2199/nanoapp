pragma Singleton
import QtQuick

QtObject {
    // Design tokens (M4 spec, F1 and F2). The only file where colours are written.
    // "system", "light" or "dark"; set from outside (the Shell bridge). Any other string
    // behaves as "system".
    property string scheme: "system"
    readonly property bool dark: scheme === "dark"
        || (scheme !== "light" && Application.styleHints.colorScheme === Qt.ColorScheme.Dark)

    readonly property color surface: dark ? "#12161d" : "#f6f8fb"
    readonly property color surfaceRaised: dark ? "#1a2029" : "#ffffff"
    readonly property color surfaceSunken: dark ? "#0d1016" : "#eef1f5"
    readonly property color surfaceHover: dark ? "#222a35" : "#eef2f8"
    readonly property color surfaceSelected: dark ? "#1e3360" : "#e3ecfd"
    readonly property color text: dark ? "#e6eaf0" : "#1b2330"
    readonly property color textMuted: dark ? "#9aa5b5" : "#5a6578"
    readonly property color textDisabled: dark ? "#5d6878" : "#9aa3b2"
    readonly property color accent: dark ? "#5b8cff" : "#2563eb"
    readonly property color accentHover: dark ? "#7aa2ff" : "#1d54cf"
    readonly property color accentPressed: dark ? "#4a78e6" : "#1847b0"
    readonly property color accentContrast: dark ? "#0b1220" : "#ffffff"
    readonly property color accentText: dark ? "#9dbcff" : "#1f5fd6"
    readonly property color divider: dark ? "#2b3340" : "#dde3ec"
    readonly property color outline: dark ? "#6f7b8e" : "#8490a3"
    readonly property color focus: dark ? "#8fb2ff" : "#2563eb"
    readonly property color success: dark ? "#4cc38a" : "#197c49"
    readonly property color successSurface: dark ? "#15301f" : "#e3f4ea"
    readonly property color warning: dark ? "#f0b34a" : "#9a5b00"
    readonly property color warningSurface: dark ? "#3a2b0e" : "#fdf0d9"
    readonly property color danger: dark ? "#ff9a9a" : "#b42323"
    readonly property color dangerSurface: dark ? "#3a1c1f" : "#fbeaea"
    readonly property color scrim: dark ? "#99000000" : "#66000000"
    readonly property color clear: dark ? "#00000000" : "#00000000"

    // Spacing
    readonly property int space1: 4
    readonly property int space2: 8
    readonly property int space3: 12
    readonly property int space4: 16
    readonly property int space5: 24
    readonly property int space6: 32
    readonly property int space7: 48

    // Radii and borders
    readonly property int radiusSmall: 6
    readonly property int radiusMedium: 8
    readonly property int radiusLarge: 12
    readonly property int radiusFull: 999
    readonly property int borderWidth: 1
    readonly property int focusWidth: 2

    // Type, in pixels
    readonly property string fontFamily: Application.font.family
    readonly property int textSmall: 12
    readonly property int textBody: 14
    readonly property int textLarge: 16
    readonly property int textTitle: 20
    readonly property int textDisplay: 28
    readonly property int weightRegular: 400
    readonly property int weightMedium: 500
    readonly property int weightBold: 600

    // Sizes
    readonly property int controlHeight: 36
    readonly property int controlHeightSmall: 28
    readonly property int rowHeight: 52
    readonly property int iconSmall: 16
    readonly property int icon: 20

    // Motion, in milliseconds
    readonly property int durationFast: 100
    readonly property int durationNormal: 180
}
