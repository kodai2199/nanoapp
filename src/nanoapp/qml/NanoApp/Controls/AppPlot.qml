pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Shapes
import NanoApp.Bridge
import NanoApp.Theme

// A plot card: the curves (Qt Quick Shapes, one path each) and our own axes, grid,
// ticks, titles and reading laid over its plot area. `feed` is a PlotFeed: it holds the points,
// thins them to the width and says what the axes show. `curves`, the plot's `series`, gives each
// curve of a plot with several its own feed and colour (without it `feed` is the one curve); from two
// curves on a legend sits right of the plot, and a click on an entry (or Space and Enter) hides the
// curve or shows it again. The reading of the nearest point shows on hover and on the arrow keys (Left,
// Right, Home, End; Up and Down change curve) while the plot has focus; L toggles the log y axis,
// Shift+L the log x axis (`logXAllowed`). `emptyText` shows while no curve has a point. One Tab stop.
Control {
    id: root

    // the first curve's feed: the axes, the ticks and the log scales are read from it
    property var feed: null
    // the right axis's first feed (its curves are in `curves` too), and what the plot options set asks of
    // the drawing: "line", "points" or "both", the reference lines `{x, y, label}`, and "Fit to data"
    property var y2Feed: null
    property string style: "line" // lint-ok: a code, not shown
    property var refs: []
    property bool fit: false
    // `{label, colour, feed, value, others}` of each curve
    property var curves: []
    property string emptyText
    readonly property alias emptyLabel: emptyLabel
    // names the folded curve of a family
    property string othersText
    // Name for screen reader; "<y> against <x>" when empty.
    property string accessibleTitle
    // whether Shift+L turns the x axis log
    property bool logXAllowed: false
    // the `colour` of the curves not drawn: true (view state only, kept until another plot shows)
    property var hidden: ({})
    readonly property var drawn: curves.length > 0 ? curves
        : feed ? [{ label: "", colour: 0, feed: feed, value: null, others: false }] : []
    // the legend lists one entry a curve: the later parts of a curve drawn there and back have none
    readonly property var legendEntries: curves.filter(entry => entry.legend !== false)
    // whether a declared range holds an axis, and how many points lie outside it
    readonly property bool held: (feed?.held ?? false) || (y2Feed?.held ?? false)
    readonly property int outside: {
        let total = 0
        for (const entry of drawn)
            total += entry.feed ? entry.feed.outside : 0
        return total
    }
    readonly property bool legendShown: legendEntries.length >= 2
    readonly property alias legendView: legend
    readonly property int count: {
        let total = 0
        for (const entry of drawn)
            total += entry.feed ? entry.feed.count : 0
        return total
    }
    // reading under cursor or keys: {index, xText, yText, xAt, yAt, feed}; index -1 none.
    property var reading: ({ index: -1, xText: "", yText: "", xAt: 0, yAt: 0, feed: null })
    readonly property var readingEntry: {
        for (const entry of drawn) {
            if (entry.feed === reading.feed)
                return entry
        }
        return null
    }
    readonly property bool readingShown: reading.index >= 0 && (hover.hovered || pinned)
    property bool pinned: false
    readonly property real marginLeft: frame.leftRoom
    readonly property real marginRight: (legendShown ? legend.width + Theme.space5 : Theme.space4) + frame.rightRoom
    readonly property real marginTop: Theme.space3
    readonly property real marginBottom: Theme.space7
    readonly property rect area: Qt.rect(marginLeft, marginTop,
        Math.max(1, width - marginLeft - marginRight),
        Math.max(1, height - marginTop - marginBottom))
    readonly property real markX: area.x + reading.xAt * area.width
    readonly property real markY: area.y + (1 - reading.yAt) * area.height
    // the shapes that draw the lines: `{feed, series}` for each curve
    property var lines: []
    property bool ready: false

    implicitWidth: Theme.cardHeight * 2 * 2
    implicitHeight: Theme.cardHeight * 2 + Theme.space7 + Theme.space6
    focusPolicy: Qt.StrongFocus
    activeFocusOnTab: true

    Accessible.role: Accessible.Graphic
    Accessible.name: accessibleTitle !== "" ? accessibleTitle
        : feed ? Format.plain(qsTr("%1 against %2").arg(feed.yTitle).arg(feed.xTitle)) : ""
    Accessible.description: readingShown ? Format.plain(reading.xText + ", " + reading.yText)
        : qsTr("%1 points").arg(count)
    Accessible.focusable: true

    function colourOf(entry): color {
        const base = Theme.seriesColor(entry)
        // later cycles of a sweep there and back are lighter (`palette.cycle_colour`)
        return (entry.cycle ?? 1) > 1 ? Qt.lighter(base, Math.pow(1.2, entry.cycle - 1)) : base
    }
    // where a reference line's value falls along an axis (0..1), in the axis's drawn space
    function along(value: real, span, log: bool): real {
        return ((log ? Math.log10(Math.abs(value)) : value) - span[0]) / ((span[1] - span[0]) || 1)
    }
    function isHidden(entry): bool {
        return hidden[entry.colour] === true
    }
    function shownCurves(): var {
        return drawn.filter(entry => !isHidden(entry) && entry.feed && entry.feed.count > 0)
    }
    function none(): var {
        return { index: -1, xText: "", yText: "", xAt: 0, yAt: 0, feed: null }
    }
    function show(index: int, entry): void {
        const on = entry ?? readingEntry
        if (!on || !on.feed)
            return
        const found = on.feed.reading(index)
        found.feed = on.feed
        reading = found
    }

    function step(by: int): void {
        const entry = readingEntry ?? shownCurves()[0] ?? null
        if (!entry)
            return
        const total = entry.feed.count
        pinned = true
        const from = reading.index >= 0 && readingEntry ? reading.index : total - 1
        show(Math.max(0, Math.min(total - 1, from + by)), entry)
    }

    // another curve, at the same place on the x axis
    function changeCurve(by: int): void {
        const shown = shownCurves()
        if (shown.length < 2)
            return
        let at = shown.findIndex(entry => entry.feed === reading.feed)
        at = at < 0 ? 0 : (at + by + shown.length) % shown.length
        const found = shown[at].feed.nearestIndex(reading.index >= 0 ? reading.xAt : 1)
        found.feed = shown[at].feed
        pinned = true
        reading = found
    }

    // the reading goes to the point nearest to the cursor, of all the curves shown
    function hoverAt(px: real, py: real): void {
        let best = null
        let near = Infinity
        for (const entry of shownCurves()) {
            const found = entry.feed.nearestIndex(px / pad.width)
            if (found.index < 0)
                continue
            const dx = found.xAt * pad.width - px
            const dy = (1 - found.yAt) * pad.height - py
            if (dx * dx + dy * dy < near) {
                near = dx * dx + dy * dy
                found.feed = entry.feed
                best = found
            }
        }
        if (best)
            reading = best
    }

    function toggleCurve(entry): void {
        const key = entry.colour
        const next = Object.assign({}, hidden)
        if (next[key] === true)
            delete next[key]
        else
            next[key] = true
        hidden = next
        if (reading.feed === entry.feed && next[key] === true) {
            reading = none()
            pinned = false
        }
    }

    onFeedChanged: {
        reading = none()
        hidden = ({})
    }
    onDrawnChanged: syncLines()
    onActiveFocusChanged: if (!activeFocus) pinned = false
    Component.onCompleted: {
        ready = true
        syncLines()
    }
    Component.onDestruction: {
        for (const line of lines) {
            if (line.feed)
                line.feed.attach(null)
        }
    }

    // The size the feeds thin to: the plot area, and the screen's device pixels per logical one (the
    // paths stay in the logical pixels, the min/max columns are the physical ones)
    readonly property real pixelRatio: Screen.devicePixelRatio

    function size(feed): void {
        feed.setWidth(Math.round(area.width))
        feed.setHeight(Math.round(area.height))
        feed.setPixelRatio(pixelRatio)
    }

    function refit(): void {
        for (const line of lines)
            if (line.feed)
                size(line.feed)
    }

    // One shape for each curve; a curve that arrives adds one, and the lines of the others are
    // left as they are (their points, their feeds). The shape of a curve that goes is destroyed.
    function bind(series, entry): void {
        series.lineColour = Qt.binding(() => root.colourOf(entry))
        series.dashed = entry.dashed === true
        series.visible = Qt.binding(() => !root.isHidden(entry) && root.style !== "points")
    }
    function syncLines(): void {
        if (!ready)
            return
        const kept = []
        for (const line of lines) {
            if (line.feed && drawn.some(entry => entry.feed === line.feed)) {
                root.bind(line.series, drawn.find(entry => entry.feed === line.feed))
                kept.push(line)
                continue
            }
            if (line.feed)
                line.feed.attach(null)
            line.series.destroy()
        }
        for (const entry of drawn) {
            if (kept.some(line => line.feed === entry.feed))
                continue
            const series = lineComponent.createObject(curveLayer, { feed: entry.feed })
            root.bind(series, entry)
            kept.push({ feed: entry.feed, series: series })
            // the size first: attach draws the points already held, and the first frame maps with it
            root.size(entry.feed)
            entry.feed.attach(series)
        }
        lines = kept
    }

    // the right axis follows the log switches; "Fit to data" reaches both axes
    Binding { target: root.y2Feed; property: "logY"; value: root.feed?.logY ?? false; when: root.y2Feed !== null && root.feed !== null }
    Binding { target: root.y2Feed; property: "logX"; value: root.feed?.logX ?? false; when: root.y2Feed !== null && root.feed !== null }
    Binding { target: root.feed; property: "fit"; value: root.fit; when: root.feed !== null }
    Binding { target: root.y2Feed; property: "fit"; value: root.fit; when: root.y2Feed !== null }

    Connections {
        target: root.readingEntry ? root.readingEntry.feed : null
        ignoreUnknownSignals: true
        function onAxesChanged() {
            if (root.reading.index >= 0)
                root.show(root.reading.index, root.readingEntry)
        }
    }

    Keys.onLeftPressed: step(-1)
    Keys.onRightPressed: step(1)
    Keys.onPressed: event => {
        if (event.key === Qt.Key_Home && count > 0) {
            const entry = readingEntry ?? shownCurves()[0] ?? null
            if (entry) {
                pinned = true
                show(0, entry)
            }
            event.accepted = true
        } else if (event.key === Qt.Key_End && count > 0) {
            const entry = readingEntry ?? shownCurves()[0] ?? null
            if (entry) {
                pinned = true
                show(entry.feed.count - 1, entry)
            }
            event.accepted = true
        } else if ((event.key === Qt.Key_Up || event.key === Qt.Key_Down) && shownCurves().length >= 2) {
            changeCurve(event.key === Qt.Key_Up ? -1 : 1)
            event.accepted = true
        } else if (event.key === Qt.Key_L && feed && event.modifiers === Qt.NoModifier) {
            feed.logY = !feed.logY
            event.accepted = true
        } else if (event.key === Qt.Key_L && feed && logXAllowed && event.modifiers === Qt.ShiftModifier) {
            feed.logX = !feed.logX
            event.accepted = true
        } else if (event.key === Qt.Key_Escape && pinned) {
            pinned = false
            event.accepted = true
        }
    }

    contentItem: Item {
        Component {
            id: lineComponent
            Shape {
                id: shape
                property var feed: null
                property color lineColour
                property bool dashed: false
                anchors.fill: parent
                antialiasing: true
                // the generic renderer's strokes are aliased (stairs, gaps on steep slopes) unless the
                // window is multisampled, which it is not; this one antialiases in its shader
                preferredRendererType: Shape.CurveRenderer
                ShapePath {
                    strokeWidth: 1.5
                    strokeColor: shape.lineColour
                    strokeStyle: shape.dashed ? ShapePath.DashLine : ShapePath.SolidLine
                    dashPattern: [5, 3]
                    fillColor: Theme.clear
                    capStyle: ShapePath.FlatCap
                    joinStyle: ShapePath.BevelJoin
                    PathMultiline {
                        paths: shape.feed ? shape.feed.paths : []
                    }
                }
            }
        }

        AppChartFrame {
            id: frame
            area: root.area
            xTicks: root.feed ? root.feed.xTicks : []
            yTicks: root.feed ? root.feed.yTicks : []
            xTitle: root.feed ? root.feed.xTitle : ""
            yTitle: root.feed ? root.feed.yTitle : ""
            y2Ticks: root.y2Feed ? root.y2Feed.yTicks : []
            y2Title: root.y2Feed ? root.y2Feed.yTitle : ""
            y2Colour: Theme.seriesColor(root.curves.find(entry => entry.feed === root.y2Feed) ?? { colour: 0 })
        }

        // the curves, drawn over the grid and axes (above), in the plot area's pixels
        Item {
            id: curveLayer
            x: root.area.x
            y: root.area.y
            width: root.area.width
            height: root.area.height
            // a held range cuts what lies outside it
            clip: root.held

            // a mark on each point, while few are drawn (every point, in the "points" and "both" styles)
            Repeater {
                model: root.drawn
                delegate: Item {
                    id: markSet
                    required property var modelData
                    z: 1
                    visible: !root.isHidden(modelData)
                    Repeater {
                        model: markSet.modelData.feed ? markSet.modelData.feed.marks : []
                        delegate: Rectangle {
                            required property var modelData
                            objectName: "mark"
                            x: modelData.x * root.area.width - width / 2
                            y: (1 - modelData.y) * root.area.height - height / 2
                            width: Theme.space1 + Theme.borderWidth
                            height: width
                            radius: width / 2
                            color: root.colourOf(markSet.modelData)
                        }
                    }
                }
            }

            // the reference lines, dashed across the plot, each with its label
            Repeater {
                model: root.feed ? root.refs : []
                delegate: Item {
                    id: ref
                    required property var modelData
                    readonly property bool vertical: (modelData.x ?? null) !== null
                    readonly property real at: vertical
                        ? root.along(modelData.x, root.feed.xRange, root.feed.logX) * root.area.width
                        : (1 - root.along(modelData.y, root.feed.yRange, root.feed.logY)) * root.area.height
                    visible: at >= 0 && at <= (vertical ? root.area.width : root.area.height)
                    z: 1
                    Shape {
                        preferredRendererType: Shape.CurveRenderer
                        ShapePath {
                            strokeWidth: 1
                            strokeColor: Theme.textMuted
                            strokeStyle: ShapePath.DashLine
                            dashPattern: [4, 3]
                            fillColor: Theme.clear
                            startX: ref.vertical ? ref.at : 0
                            startY: ref.vertical ? 0 : ref.at
                            PathLine {
                                x: ref.vertical ? ref.at : root.area.width
                                y: ref.vertical ? root.area.height : ref.at
                            }
                        }
                    }
                    Text {
                        objectName: "refLabel"
                        x: ref.vertical ? ref.at + Theme.space1 : root.area.width - width - Theme.space1
                        y: ref.vertical ? 0 : ref.at - height
                        text: Format.rich(ref.modelData.label)
                        textFormat: Text.RichText
                        color: Theme.textMuted
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.textCaps
                    }
                }
            }
        }

        // empty state
        AppLabel {
            id: emptyLabel
        objectName: "emptyText"
            visible: root.count === 0 && root.emptyText !== ""
            anchors.horizontalCenter: parent.horizontalCenter
            y: root.area.y + root.area.height / 2 - height / 2
            width: Math.min(implicitWidth, root.area.width - Theme.space5)
            horizontalAlignment: Text.AlignHCenter
            text: root.emptyText
            wrap: true
            color: Theme.textMuted
        }

        // reading: a line down the axis, a mark on the point and a small label
        Rectangle {
            visible: root.readingShown
            x: root.markX
            y: root.area.y
            width: Theme.borderWidth
            height: root.area.height
            color: root.readingEntry ? root.colourOf(root.readingEntry) : Theme.accent
            opacity: 0.5
        }
        Rectangle {
            objectName: "readingMark"
            visible: root.readingShown
            x: root.markX - width / 2
            y: root.markY - height / 2
            width: Theme.space2 + Theme.focusWidth
            height: width
            radius: width / 2
            color: root.readingEntry ? root.colourOf(root.readingEntry) : Theme.accent
            border.width: Theme.focusWidth
            border.color: Theme.markStroke
        }
        AppChartTip {
            id: tip
            objectName: "readingLabel"
            visible: root.readingShown
            readonly property bool flip: root.markX + Theme.space3 + width > root.area.x + root.area.width
            x: flip ? root.markX - Theme.space3 - width : root.markX + Theme.space3
            y: Math.max(root.area.y, Math.min(root.area.y + root.area.height - height,
                root.markY - height / 2))
            // which curve, when the plot has several of one column (a family)
            Text {
                objectName: "readingCurve"
                visible: root.legendShown && root.readingEntry !== null && root.readingEntry.value !== null
                text: root.readingEntry ? (root.readingEntry.others ? root.othersText : legend.shown(root.readingEntry)) : ""
                textFormat: Text.RichText
                color: root.readingEntry ? root.colourOf(root.readingEntry) : Theme.text
                font.family: Theme.fontFamily
                font.pixelSize: Theme.textCaps
                font.weight: Theme.weightBold
                font.features: Theme.tabularDigits
            }
            Text {
                objectName: "readingX"
                text: Format.rich(root.reading.xText)
                textFormat: Text.RichText
                color: Theme.textMuted
                font.family: Theme.fontFamily
                font.pixelSize: Theme.textCaps
                font.features: Theme.tabularDigits
            }
            Text {
                objectName: "readingY"
                text: Format.rich(root.reading.yText)
                textFormat: Text.RichText
                color: Theme.text
                font.family: Theme.fontFamily
                font.pixelSize: Theme.textDetail
                font.weight: Theme.weightBold
                font.features: Theme.tabularDigits
            }
        }

        Item {
            id: pad
            objectName: "plotPad"
            x: root.area.x
            y: root.area.y
            width: root.area.width
            height: root.area.height
            // a click gives the plot the keys
            TapHandler {
                onTapped: root.forceActiveFocus(Qt.MouseFocusReason)
            }
            HoverHandler {
                id: hover
                onPointChanged: {
                    if (hovered)
                        root.hoverAt(point.position.x, point.position.y)
                }
            }
        }

        AppLegend {
            id: legend
            visible: root.legendShown
            x: parent.width - width - Theme.space1
            y: root.area.y
            entries: root.legendEntries
            hidden: root.hidden
            othersText: root.othersText
            maximumWidth: Math.max(Theme.cardMinWidth / 2, root.width * 0.3)
            maximumHeight: root.area.height
            onToggled: entry => root.toggleCurve(entry)
        }

        FocusRing {
            visible: root.visualFocus
            outside: false
            controlRadius: Theme.radiusMedium
        }
    }

    onAreaChanged: refit()
    onPixelRatioChanged: refit()
}
