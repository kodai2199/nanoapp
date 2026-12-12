pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Shapes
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
    // the widest y label and the rotated title (its right edge at space3 + half its height) side by side
    readonly property real marginLeft: Math.max(Theme.space7 + Theme.space2,
        Math.ceil(Theme.space3 + yTitle.height / 2) + Theme.space1 + yProbe.widest + Theme.space2)
    readonly property real marginRight: legendShown ? legend.width + Theme.space5 : Theme.space4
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
        : feed ? qsTr("%1 against %2").arg(feed.yTitle).arg(feed.xTitle) : ""
    Accessible.description: readingShown ? reading.xText + ", " + reading.yText
        : qsTr("%1 points").arg(count)
    Accessible.focusable: true

    function colourOf(entry): color {
        const base = Theme.curveColor(entry.colour)
        // later cycles of a sweep there and back are lighter (`palette.cycle_colour`)
        return (entry.cycle ?? 1) > 1 ? Qt.lighter(base, Math.pow(1.2, entry.cycle - 1)) : base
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

    function fit(feed): void {
        feed.setWidth(Math.round(area.width))
        feed.setHeight(Math.round(area.height))
        feed.setPixelRatio(pixelRatio)
    }

    function refit(): void {
        for (const line of lines)
            if (line.feed)
                fit(line.feed)
    }

    // One shape for each curve; a curve that arrives adds one, and the lines of the others are
    // left as they are (their points, their feeds). The shape of a curve that goes is destroyed.
    function bind(series, entry): void {
        series.lineColour = Qt.binding(() => root.colourOf(entry))
        series.dashed = entry.dashed === true
        series.visible = Qt.binding(() => !root.isHidden(entry))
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
            root.fit(entry.feed)
            entry.feed.attach(series)
        }
        lines = kept
    }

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

        // the curves are drawn over the plot area, in its pixels
        Item {
            id: curveLayer
            x: root.area.x
            y: root.area.y
            width: root.area.width
            height: root.area.height
        }

        TickProbe {
            id: yProbe
            labels: root.feed ? root.feed.yTicks : []
        }

        // grid and ticks
        Repeater {
            model: root.feed ? root.feed.xTicks : []
            delegate: Item {
                id: xTick
                required property var modelData
                readonly property real at: root.area.x + modelData.at * root.area.width
                Rectangle {
                    x: xTick.at
                    y: root.area.y
                    width: Theme.borderWidth
                    height: root.area.height
                    color: Theme.divider
                }
                Text {
                    x: xTick.at - width / 2
                    y: root.area.y + root.area.height + Theme.space1 + 2
                    text: xTick.modelData.label
                    color: Theme.textMuted
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.textCaps
                    font.features: Theme.tabularDigits
                }
            }
        }
        Repeater {
            model: root.feed ? root.feed.yTicks : []
            delegate: Item {
                id: yTick
                required property var modelData
                readonly property real at: root.area.y + (1 - modelData.at) * root.area.height
                Rectangle {
                    x: root.area.x
                    y: yTick.at
                    width: root.area.width
                    height: Theme.borderWidth
                    color: Theme.divider
                }
                Text {
                    objectName: "yLabel"
                    x: root.area.x - width - Theme.space2
                    y: yTick.at - height / 2
                    text: yTick.modelData.label
                    color: Theme.textMuted
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.textCaps
                    font.features: Theme.tabularDigits
                }
            }
        }

        // two axis lines
        Rectangle {
            objectName: "axisY"
            x: root.area.x
            y: root.area.y
            width: Theme.borderWidth
            height: root.area.height
            color: Theme.dividerStrong
        }
        Rectangle {
            objectName: "axisX"
            x: root.area.x
            y: root.area.y + root.area.height
            width: root.area.width
            height: Theme.borderWidth
            color: Theme.dividerStrong
        }

        Text {
            objectName: "xTitle"
            x: root.area.x + (root.area.width - width) / 2
            y: parent.height - height - Theme.space1
            text: root.feed ? root.feed.xTitle : ""
            color: Theme.textMuted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textDetail
        }
        Text {
            id: yTitle
            objectName: "yTitle"
            x: Theme.space3 - width / 2
            y: root.area.y + (root.area.height - height) / 2
            rotation: -90
            text: root.feed ? root.feed.yTitle : ""
            color: Theme.textMuted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textDetail
        }

        // a mark on each point, while few are drawn
        Repeater {
            model: root.drawn
            delegate: Item {
                id: markSet
                required property var modelData
                visible: !root.isHidden(modelData)
                Repeater {
                    model: markSet.modelData.feed ? markSet.modelData.feed.marks : []
                    delegate: Rectangle {
                        required property var modelData
                        x: root.area.x + modelData.x * root.area.width - width / 2
                        y: root.area.y + (1 - modelData.y) * root.area.height - height / 2
                        width: Theme.space1 + Theme.borderWidth
                        height: width
                        radius: width / 2
                        color: root.colourOf(markSet.modelData)
                    }
                }
            }
        }

        // empty state
        Text {
            id: emptyLabel
        objectName: "emptyText"
            visible: root.count === 0 && root.emptyText !== ""
            anchors.horizontalCenter: parent.horizontalCenter
            y: root.area.y + root.area.height / 2 - height / 2
            width: Math.min(implicitWidth, root.area.width - Theme.space5)
            horizontalAlignment: Text.AlignHCenter
            text: root.emptyText
            wrapMode: Text.Wrap
            color: Theme.textMuted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textBody
        }

        // reading: a line down the axis, a mark on the point and a small label
        Rectangle {
            objectName: "cursorLine"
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
        Rectangle {
            id: tip
            objectName: "readingLabel"
            visible: root.readingShown
            readonly property bool flip: root.markX + Theme.space3 + width > root.area.x + root.area.width
            x: flip ? root.markX - Theme.space3 - width : root.markX + Theme.space3
            y: Math.max(root.area.y, Math.min(root.area.y + root.area.height - height,
                root.markY - height / 2))
            width: tipText.implicitWidth + Theme.space3 * 2
            height: tipText.implicitHeight + Theme.space2 * 2
            radius: Theme.radiusMedium
            color: Theme.surfaceCard
            border.width: Theme.borderWidth
            border.color: Theme.dividerStrong
            Column {
                id: tipText
                x: Theme.space3
                y: Theme.space2
                // which curve, when the plot has several of one column (a family)
                Text {
                    objectName: "readingCurve"
                    visible: root.legendShown && root.readingEntry !== null && root.readingEntry.value !== null
                    text: root.readingEntry ? (root.readingEntry.others ? root.othersText : root.readingEntry.label) : ""
                    color: root.readingEntry ? root.colourOf(root.readingEntry) : Theme.text
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.textCaps
                    font.weight: Theme.weightBold
                    font.features: Theme.tabularDigits
                }
                Text {
                    objectName: "readingX"
                    text: root.reading.xText
                    color: Theme.textMuted
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.textCaps
                    font.features: Theme.tabularDigits
                }
                Text {
                    objectName: "readingY"
                    text: root.reading.yText
                    color: Theme.text
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.textDetail
                    font.weight: Theme.weightBold
                    font.features: Theme.tabularDigits
                }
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
