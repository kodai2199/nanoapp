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
    readonly property color surfaceSunken: dark ? "#0b0e14" : "#f2f4f7"
    readonly property color surfaceHover: dark ? "#171d28" : "#eef0f4"
    readonly property color surfacePressed: dark ? "#1e2635" : "#e3e6ec"
    readonly property color surfaceSelected: dark ? "#1e3360" : "#e3ecfd"
    readonly property color text: dark ? "#e8ebf2" : "#101828"
    readonly property color textMuted: dark ? "#98a2b3" : "#5b6577"
    readonly property color textDisabled: dark ? "#5d6878" : "#9aa3b2"
    readonly property color accent: dark ? "#5b8cff" : "#2563eb"
    readonly property color accentHover: dark ? "#7aa2ff" : "#1d54cf"
    readonly property color accentPressed: dark ? "#4a78e6" : "#1847b0"
    readonly property color accentContrast: dark ? "#0b1220" : "#ffffff"
    readonly property color accentText: dark ? "#7aa0ff" : "#1d4fd8"
    readonly property color divider: dark ? "#202734" : "#e4e7ec"
    readonly property color outline: dark ? "#6f7b8e" : "#8490a3"
    readonly property color focus: dark ? "#8fb2ff" : "#2563eb"
    readonly property color success: dark ? "#3ddc97" : "#117a58"
    readonly property color successSurface: dark ? "#10291f" : "#e6f6ef"
    readonly property color warning: dark ? "#f0b34a" : "#9a5b00"
    readonly property color warningSurface: dark ? "#3a2b0e" : "#fdf0d9"
    // The outline of a warning (the tag, the quiet warning button, a field): 3:1 on the surfaces it is
    // drawn on; the text uses `warning`.
    readonly property color warningLine: dark ? "#946a20" : "#b97d12"
    readonly property color danger: dark ? "#ff9a9a" : "#b42318"
    readonly property color dangerSurface: dark ? "#2a1214" : "#fef3f2"
    readonly property color scrim: dark ? "#99000000" : "#66000000"
    // The Frame look (M4.1), named by role; values as first drawn in the Frame look sheet
    // (since dropped; the rules are in specs/tech_stack.html, "Look").
    readonly property color surfaceSide: dark ? "#0f131a" : "#f6f7f9"
    readonly property color surfaceCanvas: dark ? "#0b0e14" : "#ffffff"
    readonly property color surfaceCard: dark ? "#111620" : "#ffffff"
    readonly property color surfaceOverlay: dark ? "#111620" : "#ffffff"
    readonly property color dividerStrong: dark ? "#2c3546" : "#d0d5dd"
    readonly property color textSecondary: dark ? "#b4bccb" : "#475467"
    readonly property color textFaint: dark ? "#6b7587" : "#848d9f"
    readonly property color accentSoft: dark ? "#16203a" : "#eef3ff"
    readonly property color accentRing: dark ? "#293e71" : "#c2d3fb"
    readonly property color keyFill: dark ? "#161c27" : "#ffffff"
    readonly property color keyLine: dark ? "#2c3546" : "#d0d5dd"
    // A user's badge: the chosen one in the accent (initials in `accentContrast`), the others on a
    // neutral fill (initials in `textSecondary`).
    readonly property color badgeFill: dark ? "#0b0e14" : "#e9edf3"
    // Red as a fill (the stop and remove buttons) with its text; `danger` is the text colour on a surface.
    readonly property color dangerFill: dark ? "#dc2626" : "#d92d20"
    readonly property color dangerFillText: dark ? "#ffffff" : "#ffffff"
    // The thumb of a segmented control (its track is `surfaceSunken`).
    readonly property color segmentThumb: dark ? "#1d2431" : "#ffffff"
    // The curve of the mark.
    readonly property color markStroke: dark ? "#ffffff" : "#ffffff"
    // An author's palette colour by name, in this theme's shade (`palette.NAMED`).
    function namedColor(name: string): color {
        const shades = {
            "blue": ["#2563eb", "#5b8cff"],
            "green": ["#12926a", "#3ddc97"],
            "red": ["#d92d20", "#ff6b5e"],
            "orange": ["#e8590c", "#ff9248"],
            "purple": ["#8b3fd9", "#c08bff"],
            "grey": ["#7d8799", "#8a94a6"]
        }
        return shades[name][dark ? 1 : 0]
    }
    // The colour of a curve of a plot's `series`: its own palette colour or slot, lighter for each tone
    // (a family drawn in one colour's shades).
    function seriesColor(entry): color {
        const base = entry.named ? namedColor(entry.named) : curveColor(entry.colour)
        return entry.tone > 0 ? Qt.lighter(base, 1 + 0.15 * Math.min(entry.tone, 8)) : base
    }
    // The colour of curve number `slot` of a plot with several: eight hues apart in light and in dark; past
    // eight the same hues come again darker, then lighter. -1 is "others" (a family's folded curves), grey.
    function curveColor(slot: int): color {
        const hues = dark
            ? ["#5b8cff", "#ff9248", "#3ddc97", "#c08bff", "#ff7ab0", "#4fd1e8", "#e6c229", "#a3e635"]
            : ["#2563eb", "#e8590c", "#12926a", "#8b3fd9", "#d6336c", "#0c8fa8", "#a87a00", "#5f9a0a"]
        if (slot < 0)
            return dark ? "#8a94a6" : "#7d8799"
        const base = hues[slot % hues.length]
        const round = Math.floor(slot / hues.length)
        return round === 0 ? base : round === 1 ? Qt.darker(base, 1.35) : Qt.lighter(base, 1.45)
    }
    readonly property color shadowColor: dark ? "#80000000" : "#24101828"
    readonly property color clear: dark ? "#00000000" : "#00000000"

    // Spacing
    readonly property int space1: 4
    readonly property int space2: 8
    readonly property int space3: 12
    readonly property int space4: 16
    readonly property int space5: 24
    readonly property int space6: 32
    readonly property int space7: 48

    // The form layout's cell: a field's width, one cell, in pixels
    readonly property int cellWidth: 136

    // Radii and borders
    readonly property int radiusSmall: 6
    readonly property int radiusFull: 999
    readonly property int radiusMedium: 10
    readonly property int radiusLarge: 14
    readonly property int borderWidth: 1
    readonly property int focusWidth: 2

    // Type, in pixels
    // Bound from outside like `scheme` (the window binds it to Shell.fontFamily, and does not
    // when that is empty, so the application font's family stays).
    property string fontFamily: Application.font.family
    readonly property int textCaps: 11
    readonly property int textDetail: 12
    readonly property int textBody: 13
    readonly property int textName: 14
    readonly property int textNumber: 18
    readonly property int textCardTitle: 16
    readonly property int textTitle: 28
    // Letter spacing of the small capitals, in pixels.
    readonly property real letterSpacingCaps: 0.6
    // Equal-width digits, for `font.features`.
    readonly property var tabularDigits: ({ tnum: 1 })
    readonly property int weightRegular: 400
    readonly property int weightMedium: 500
    readonly property int weightBold: 600

    // Sizes
    readonly property int controlHeightSmall: 28
    readonly property int controlHeight: 34
    readonly property int controlHeightLarge: 40
    readonly property int navRowHeight: 52
    readonly property int navRowHeightSmall: 34
    readonly property int sidebarWidth: 232
    // Below this window width the side bar folds to its numbers, and it is this wide.
    readonly property int sidebarFoldBelow: 1100
    readonly property int sidebarFoldedWidth: 84
    // The side sheet of the next run: the right half of the window, at most this wide.
    readonly property int sheetMaxWidth: 880
    readonly property int contentPadding: 28
    readonly property int gridGap: 16
    readonly property int cardMinWidth: 280
    readonly property int gridMaxColumns: 4
    // A page's column (`AppColumn`): the narrowest it is drawn, what the smallest window left it before it
    // could be resized (the Instruments header's title, subtitle and three buttons fit side by side in it, in
    // Italian too), and the width of the strip on each side where it is dragged.
    readonly property int columnMinWidth: 800
    readonly property int columnEdgeWidth: 12
    readonly property int windowMinWidth: 1024
    readonly property int windowMinHeight: 768
    // Own title bar (the window draws its frame): the window binds `ownFrame` and the three insets,
    // like `scheme`. Right: the window buttons' width (0 on macOS); left: room for the traffic
    // lights (0 with our frame); top: the height of the system's title bar our content extends
    // under (macOS; 0 with our frame).
    property bool ownFrame: false
    property int titleInsetLeft: 0
    property int titleInsetRight: 0
    property int titleInsetTop: 0
    // The standard macOS title bar: used when Qt's safe area reports none (e.g. off-screen).
    readonly property int macTitleBarHeight: 28
    readonly property int titleBarHeight: 40
    readonly property int windowButtonWidth: 46
    // The window buttons' glyphs: thin, on a 10 px grid, like the system's.
    readonly property int windowGlyph: 10
    readonly property int trafficLightsWidth: 72
    readonly property int resizeEdge: 6
    readonly property int resizeCorner: 12
    // Width of every segmented switch of the settings sheet: they share one right edge.
    readonly property int settingChoiceWidth: 216
    readonly property int shadowOffset: 12
    readonly property int shadowSpread: 32
    readonly property int rowHeight: 52
    // The Runs table: When, Points, Time and Outcome have a fixed width (the first three from a constant
    // sample, see RunsColumns; the outcome column so that a tag is never cut). Experiment, Project, Name,
    // Sample and Parameters share what is left by these numbers, Parameters taking most of it, and none is
    // less than its header word. The right end of a row is left to its menu button. In a table narrower than
    // `runRoomyWidth` the Parameters column is left out and the date is told the short way.
    readonly property var runColumns: ({ experiment: 23, project: 8, name: 8, sample: 7, parameters: 100 })
    readonly property int runRoomyWidth: 760
    readonly property int runOutcomeWidth: 150
    readonly property int runRowInset: controlHeightSmall + space2 + space1
    readonly property int iconSmall: 16
    readonly property int icon: 20
    readonly property int iconTiny: 14
    readonly property int iconMedium: 18
    readonly property int markSize: 32
    readonly property int brandWordSize: 22
    readonly property int avatarSize: 32
    readonly property int avatarSizeSmall: 20
    readonly property int keyHeight: 20
    readonly property int keyHeightSmall: 18
    readonly property int tagHeight: 20
    readonly property int statusLineHeight: 32
    readonly property int segmentedHeight: 32
    readonly property int cardHeight: 120
    readonly property int instrumentCardHeight: 148
    readonly property int chipMinWidth: 24
    readonly property int queueChipMinWidth: 144
    // The compact number field ("Set to").
    readonly property int compactFieldWidth: 112
    // The slider beside a number field.
    readonly property int sliderWidth: 144
    // The share of the window's height the plot's card aims at, live and when the run is done (less in a window too short for the Live card).
    readonly property real plotShare: 0.7
    // The height of a plot's card: `plotShare` of the window's height `windowHeight`, less when the view that scrolls it
    // (`viewHeight` high) could not show the card with `chrome` (what lies around it in the view) too; never under `cardMinWidth`.
    function plotCardHeight(windowHeight: real, viewHeight: real, chrome: real): real {
        return Math.max(cardMinWidth, Math.min(plotShare * windowHeight, viewHeight - chrome))
    }
    // The most of a number field its unit may take (a longer unit elides).
    readonly property real unitMaxShare: 0.3
    // The dot of a state, and its soft halo.
    readonly property int stateDotSize: 8
    readonly property int stateDotHalo: 3
    readonly property int menuWidth: 264
    readonly property int menuItemHeight: 32
    readonly property int finderWidth: 560
    readonly property int findFieldWidth: 320
    // The soft ring around a selected card, and the dots of a "more" button.
    readonly property int selectionRingWidth: 3
    readonly property int dotSize: 3

    // Motion, in milliseconds
    readonly property int durationFast: 100
    readonly property int durationNormal: 180
}
