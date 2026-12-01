pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtGraphs
import NanoApp.Theme

// The content of a plot card: the curve (Qt Graphs draws the line and nothing else) and our own axes,
// grid, ticks, titles and reading laid over its plot area. `feed` is a PlotFeed: it holds the points,
// thins them for the width and says what the axes show. The reading of the nearest point shows on hover
// and with the arrow keys (Left, Right, Home, End) while the plot has focus; L toggles the log axis.
// `emptyText` is shown while the feed has no point. One Tab stop.
Control {
    id: root

    property var feed: null
    property string emptyText
    // Name for a screen reader; "<y> against <x>" when empty.
    property string accessibleTitle
    readonly property int count: feed ? feed.count : 0
    // The reading under the cursor or the keys: {index, xText, yText, xAt, yAt}; index -1 for none.
    property var reading: ({ index: -1, xText: "", yText: "", xAt: 0, yAt: 0 })
    readonly property bool readingShown: reading.index >= 0 && (hover.hovered || pinned)
    property bool pinned: false
    readonly property rect area: Qt.rect(graph.marginLeft, graph.marginTop,
                                         Math.max(1, width - graph.marginLeft - graph.marginRight),
                                         Math.max(1, height - graph.marginTop - graph.marginBottom))
    readonly property real markX: area.x + reading.xAt * area.width
    readonly property real markY: area.y + (1 - reading.yAt) * area.height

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

    function show(index: int): void {
        if (feed)
            reading = feed.reading(index)
    }

    function step(by: int): void {
        if (!feed || count === 0)
            return
        pinned = true
        const from = reading.index >= 0 ? reading.index : count - 1
        show(Math.max(0, Math.min(count - 1, from + by)))
    }

    onFeedChanged: {
        reading = ({ index: -1, xText: "", yText: "", xAt: 0, yAt: 0 })
        attach()
    }
    onActiveFocusChanged: if (!activeFocus) pinned = false
    Component.onCompleted: attach()
    Component.onDestruction: if (feed) feed.attach(null)

    function attach(): void {
        if (feed) {
            feed.attach(line)
            feed.setWidth(Math.round(area.width))
        }
    }

    Connections {
        target: root.feed ? root.feed : null
        ignoreUnknownSignals: true
        function onAxesChanged() {
            if (root.reading.index >= 0)
                root.show(root.reading.index)
        }
    }

    Keys.onLeftPressed: step(-1)
    Keys.onRightPressed: step(1)
    Keys.onPressed: event => {
        if (event.key === Qt.Key_Home && count > 0) {
            pinned = true
            show(0)
            event.accepted = true
        } else if (event.key === Qt.Key_End && count > 0) {
            pinned = true
            show(count - 1)
            event.accepted = true
        } else if (event.key === Qt.Key_L && feed && event.modifiers === Qt.NoModifier) {
            feed.logY = !feed.logY
            event.accepted = true
        } else if (event.key === Qt.Key_Escape && pinned) {
            pinned = false
            event.accepted = true
        }
    }

    contentItem: Item {
        GraphsView {
            id: graph
            objectName: "graph"
            anchors.fill: parent
            marginLeft: Theme.space7 + Theme.space2
            marginRight: Theme.space4
            marginTop: Theme.space3
            marginBottom: Theme.space7
            // Qt Graphs makes (hidden) axis texts of its own: they take the app's family too.
            axisX: ValueAxis {
                min: root.feed ? root.feed.xRange[0] : 0
                max: root.feed ? root.feed.xRange[1] : 1
                labelsVisible: false
                titleFont.family: Theme.fontFamily
                labelDelegate: Text {
                    font.family: Theme.fontFamily
                }
                gridVisible: false
                subGridVisible: false
                visible: false
            }
            axisY: ValueAxis {
                min: root.feed ? root.feed.yRange[0] : 0
                max: root.feed ? root.feed.yRange[1] : 1
                labelsVisible: false
                titleFont.family: Theme.fontFamily
                labelDelegate: Text {
                    font.family: Theme.fontFamily
                }
                gridVisible: false
                subGridVisible: false
                visible: false
            }
            theme: GraphsTheme {
                theme: GraphsTheme.Theme.UserDefined
                backgroundVisible: false
                plotAreaBackgroundVisible: false
                gridVisible: false
                backgroundColor: Theme.clear
                seriesColors: [Theme.accent]
            }
            LineSeries {
                id: line
                objectName: "line"
                color: Theme.accent
                width: 1
            }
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

        // the two axis lines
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
            model: root.feed ? root.feed.marks : []
            delegate: Rectangle {
                required property var modelData
                x: root.area.x + modelData.x * root.area.width - width / 2
                y: root.area.y + (1 - modelData.y) * root.area.height - height / 2
                width: Theme.space1 + Theme.borderWidth
                height: width
                radius: width / 2
                color: Theme.accent
            }
        }

        // the empty state
        Text {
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

        // the reading: a line down to the axis, a mark on the point and a small label
        Rectangle {
            objectName: "cursorLine"
            visible: root.readingShown
            x: root.markX
            y: root.area.y
            width: Theme.borderWidth
            height: root.area.height
            color: Theme.accent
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
            color: Theme.accent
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
            HoverHandler {
                id: hover
                onPointChanged: {
                    if (hovered && root.feed)
                        root.reading = root.feed.nearestIndex(point.position.x / pad.width)
                }
            }
        }

        FocusRing {
            visible: root.visualFocus
            outside: false
            controlRadius: Theme.radiusMedium
        }
    }

    onAreaChanged: if (feed) feed.setWidth(Math.round(area.width))
}
