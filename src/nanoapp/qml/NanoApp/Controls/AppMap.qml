pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import NanoApp.Bridge
import NanoApp.Theme

// A map of a run: z over an (x, y) grid, one painted cell each (`MapItem`), with our own axes, a colour
// bar, the choice of colour scale and the reading of a cell. `feed` is a MapFeed: it holds the cells
// and the names; the picture, its ticks and titles and the colour bar's labels come from the item.
// The cell under the mouse is read out (x, y and z, or "no value yet"), and so is the cell the arrow
// keys have moved to (Home and End: the first and last column of the row; Escape lets go). `emptyText`
// is shown while no point has come. One Tab stop.
Control {
    id: root

    property var feed: null
    property string emptyText
    // Name for screen reader.
    property string accessibleTitle
    readonly property alias cells: cells
    readonly property int columns: feed ? feed.columns : 0
    readonly property int rows: feed ? feed.rows : 0
    readonly property int filled: feed ? feed.filled : 0
    // the cell shown in the reading: {column, row, x, y, z, xText, yText, zText}, or {} for none
    property var reading: ({})
    // the keys are holding the reading (the mouse may be elsewhere)
    property bool pinned: false
    readonly property bool readingShown: reading.column !== undefined && (hover.hovered || pinned)
    // where the log scale is off for lack of a positive value
    readonly property bool logOn: feed ? feed.canLog : false
    readonly property real labelWidth: zProbe.widest
    readonly property real barWidth: Theme.space4
    // the widest y label and the rotated title (its right edge is at space3 + half its height) side by side
    readonly property real marginLeft: Math.max(Theme.space7 + Theme.space2,
        Math.ceil(Theme.space3 + yTitle.height / 2) + Theme.space1 + yProbe.widest + Theme.space2)
    // the title of the colour bar goes on a line of its own when it does not fit the row of the scale choice
    readonly property real titleX: Math.max(Theme.space3,
        Math.min(marginLeft + Math.max(1, width - marginLeft - marginRight) + Theme.space4,
                 width - Theme.space3 - zTitle.implicitWidth))
    readonly property bool titleOwnLine: cells.zRange.length > 0
        && titleX < scaleChoice.x + scaleChoice.width + Theme.space3
    readonly property real marginTop: Theme.space1 + Theme.segmentedHeight + Theme.space3
        + (titleOwnLine ? Math.ceil(zTitle.implicitHeight) + Theme.space1 : 0)
    readonly property real marginBottom: Theme.space7
    readonly property real marginRight: Theme.space4 + barWidth + Theme.space2 + labelWidth + Theme.space3
    readonly property rect area: Qt.rect(marginLeft, marginTop,
        Math.max(1, width - marginLeft - marginRight),
        Math.max(1, height - marginTop - marginBottom))
    readonly property real cellWidth: columns > 0 ? area.width / columns : area.width
    readonly property real cellHeight: rows > 0 ? area.height / rows : area.height

    implicitWidth: Theme.cardHeight * 2 * 2
    implicitHeight: Theme.cardHeight * 2 + Theme.space7 + Theme.space6
    focusPolicy: Qt.StrongFocus
    activeFocusOnTab: true

    Accessible.role: Accessible.Graphic
    Accessible.name: accessibleTitle
    Accessible.description: readingShown ? reading.xText + ", " + reading.yText + (reading.zText !== "" ? ", " + reading.zText : "")
        : qsTr("%1 of %2 cells").arg(filled).arg(columns * rows)
    Accessible.focusable: true

    // the cell at `column`, `row` (clamped to the grid) is the reading
    function show(column: int, row: int): void {
        if (columns > 0 && rows > 0)
            reading = cells.reading(Math.max(0, Math.min(columns - 1, column)), Math.max(0, Math.min(rows - 1, row)))
    }

    function step(byColumn: int, byRow: int): void {
        if (columns === 0 || rows === 0)
            return
        pinned = true
        if (reading.column === undefined)
            show(0, 0)
        else
            show(reading.column + byColumn, reading.row + byRow)
    }

    // the reading follows the cell it was on, or the place of the pointer, after the grid changed
    function refresh(): void {
        if (hover.hovered)
            reading = cells.readingAt(pad.fx, pad.fy)
        else if (pinned && reading.column !== undefined)
            show(reading.column, reading.row)
    }

    onFeedChanged: {
        reading = ({})
        pinned = false
    }
    onActiveFocusChanged: if (!activeFocus) pinned = false

    Keys.onLeftPressed: step(-1, 0)
    Keys.onRightPressed: step(1, 0)
    Keys.onUpPressed: step(0, 1)
    Keys.onDownPressed: step(0, -1)
    Keys.onPressed: event => {
        if (event.key === Qt.Key_Home && columns > 0) {
            pinned = true
            show(0, reading.row ?? 0)
            event.accepted = true
        } else if (event.key === Qt.Key_End && columns > 0) {
            pinned = true
            show(columns - 1, reading.row ?? 0)
            event.accepted = true
        } else if (event.key === Qt.Key_Escape && pinned) {
            pinned = false
            event.accepted = true
        }
    }

    Connections {
        target: cells
        function onRedrawn() {
            root.refresh()
        }
    }

    contentItem: Item {
        // the widest label of the colour bar, and of the y axis
        TickProbe {
            id: zProbe
            labels: cells.zTicks
        }
        TickProbe {
            id: yProbe
            labels: cells.yTicks
        }
        // the widest word of the scale choice, as its segments draw it
        Repeater {
            id: scaleProbes
            property real widest: 0
            model: scaleChoice.model
            onItemAdded: scaleProbes.measure()
            onItemRemoved: scaleProbes.measure()
            function measure() {
                let most = 0
                for (let i = 0; i < count; i++)
                    most = Math.max(most, itemAt(i)?.implicitWidth ?? 0)
                widest = Math.ceil(most)
            }
            Text {
                required property var modelData
                visible: false
                text: modelData.text
                font.family: Theme.fontFamily
                font.pixelSize: Theme.textDetail
                font.weight: Theme.weightBold
                font.features: Theme.tabularDigits
                onImplicitWidthChanged: scaleProbes.measure()
            }
        }

        AppSegmented {
            id: scaleChoice
            objectName: "scaleChoice"
            x: root.area.x - Theme.focusWidth
            y: Theme.space1
            // equal segments, each wide enough for the longest word (never elided), as far as the card goes
            width: Math.min(Math.max(Theme.cardHeight * 2 + Theme.space6,
                                     model.length * (scaleProbes.widest + Theme.space4) + Theme.focusWidth * 2),
                            root.width - x - Theme.space3)
            label: qsTr("Colour scale")
            model: [
                { value: "linear", text: qsTr("Linear") },  // lint-ok: a scale code, not shown
                { value: "log", text: qsTr("Log"), enabled: root.logOn || cells.colourScale === "log", reason: qsTr("Needs a value above zero") },  // lint-ok: a scale code, not shown
                { value: "symmetric", text: qsTr("Symmetric") }  // lint-ok: a scale code, not shown
            ]
            currentValue: cells.colourScale
            onActivated: value => cells.colourScale = value
        }

        // z's name and unit, over the colour bar
        Text {
            id: zTitle
            objectName: "zTitle"
            visible: cells.zRange.length > 0
            x: root.titleX
            y: root.titleOwnLine ? Theme.space1 + Theme.segmentedHeight + Theme.space1
                                 : Theme.space1 + (Theme.segmentedHeight - height) / 2
            width: Math.min(implicitWidth, Math.max(0, parent.width - x - Theme.space3))
            elide: Text.ElideRight
            text: cells.zTitle
            color: Theme.textMuted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textDetail
            font.weight: Theme.weightBold
        }

        MapItem {
            id: cells
            objectName: "mapCells"
            x: root.area.x
            y: root.area.y
            width: root.area.width
            height: root.area.height
            feed: root.feed
            dark: Theme.dark
        }

        Rectangle {
            objectName: "mapFrame"
            x: cells.x - Theme.borderWidth
            y: cells.y - Theme.borderWidth
            width: cells.width + Theme.borderWidth * 2
            height: cells.height + Theme.borderWidth * 2
            color: Theme.clear
            border.width: Theme.borderWidth
            border.color: Theme.dividerStrong
        }

        // axes: a label under the centre of a cell, with a small tick
        Repeater {
            model: cells.xTicks
            delegate: Item {
                id: xTick
                required property var modelData
                readonly property real at: root.area.x + modelData.at * root.area.width
                Rectangle {
                    x: xTick.at
                    y: root.area.y + root.area.height + Theme.borderWidth
                    width: Theme.borderWidth
                    height: Theme.space1
                    color: Theme.dividerStrong
                }
                Text {
                    x: xTick.at - width / 2
                    y: root.area.y + root.area.height + Theme.space1 + Theme.space1
                    text: xTick.modelData.label
                    color: Theme.textMuted
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.textCaps
                    font.features: Theme.tabularDigits
                }
            }
        }
        Repeater {
            model: cells.yTicks
            delegate: Item {
                id: yTick
                required property var modelData
                readonly property real at: root.area.y + (1 - modelData.at) * root.area.height
                Rectangle {
                    x: root.area.x - Theme.space1 - Theme.borderWidth
                    y: yTick.at
                    width: Theme.space1
                    height: Theme.borderWidth
                    color: Theme.dividerStrong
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
        Text {
            objectName: "xTitle"
            x: root.area.x + (root.area.width - width) / 2
            y: parent.height - height - Theme.space1
            text: cells.xTitle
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
            text: cells.yTitle
            color: Theme.textMuted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textDetail
        }

        // colour bar: the gradient, and the labels of the range
        MapBar {
            id: bar
            objectName: "colourBar"
            visible: cells.zRange.length > 0
            x: root.area.x + root.area.width + Theme.space4
            y: root.area.y
            width: root.barWidth
            height: root.area.height
            colourScale: cells.colourScale
        }
        Rectangle {
            visible: bar.visible
            x: bar.x - Theme.borderWidth
            y: bar.y - Theme.borderWidth
            width: bar.width + Theme.borderWidth * 2
            height: bar.height + Theme.borderWidth * 2
            color: Theme.clear
            border.width: Theme.borderWidth
            border.color: Theme.dividerStrong
        }
        Repeater {
            model: cells.zTicks
            delegate: Item {
                id: zTick
                required property var modelData
                readonly property real at: bar.y + (1 - modelData.at) * bar.height
                Rectangle {
                    x: bar.x + bar.width + Theme.borderWidth
                    y: zTick.at
                    width: Theme.space1
                    height: Theme.borderWidth
                    color: Theme.dividerStrong
                }
                Text {
                    objectName: "zLabel"
                    x: bar.x + bar.width + Theme.space1 + Theme.space1 + Theme.borderWidth
                    y: zTick.at - height / 2
                    text: zTick.modelData.label
                    color: Theme.textMuted
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.textCaps
                    font.features: Theme.tabularDigits
                }
            }
        }

        // cells a log scale cannot show: grey, and said
        Text {
            objectName: "hiddenNote"
            visible: root.feed ? root.feed.hidden > 0 : false
            x: bar.x
            y: bar.y + bar.height + Theme.space3
            width: Math.max(0, parent.width - x - Theme.space3)
            wrapMode: Text.Wrap
            text: qsTr("%n cell(s) not above zero, shown grey", "", root.feed ? root.feed.hidden : 0)
            color: Theme.textMuted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textCaps
        }

        // empty state, and a grid too big to keep
        Text {
            objectName: "emptyText"
            visible: root.filled === 0 && !skipped.visible && root.emptyText !== ""
            x: root.area.x + (root.area.width - width) / 2
            y: root.area.y + (root.area.height - height) / 2
            width: Math.min(implicitWidth, root.area.width - Theme.space5)
            horizontalAlignment: Text.AlignHCenter
            text: root.emptyText
            wrapMode: Text.Wrap
            color: Theme.textMuted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textBody
        }
        Text {
            id: skipped
            objectName: "skippedText"
            visible: root.feed ? root.feed.skipped : false
            x: root.area.x + (root.area.width - width) / 2
            y: root.area.y + (root.area.height - height) / 2
            width: Math.min(implicitWidth, root.area.width - Theme.space5)
            horizontalAlignment: Text.AlignHCenter
            text: qsTr("This grid has too many cells to draw")
            wrapMode: Text.Wrap
            color: Theme.textMuted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textBody
        }

        // the cell the reading is about
        Rectangle {
            id: mark
            objectName: "cellMark"
            visible: root.readingShown
            readonly property real wide: Math.max(root.cellWidth, Theme.space3)
            readonly property real high: Math.max(root.cellHeight, Theme.space3)
            x: root.area.x + ((root.reading.column ?? 0) + 0.5) * root.cellWidth - wide / 2
            y: root.area.y + root.area.height - ((root.reading.row ?? 0) + 0.5) * root.cellHeight - high / 2
            width: wide
            height: high
            color: Theme.clear
            border.width: Theme.focusWidth
            border.color: Theme.markStroke
            Rectangle {
                anchors.fill: parent
                anchors.margins: Theme.focusWidth
                color: Theme.clear
                border.width: Theme.borderWidth
                border.color: Theme.text
            }
        }
        Rectangle {
            id: tip
            objectName: "readingLabel"
            visible: root.readingShown
            readonly property real beside: mark.x + mark.width + Theme.space2
            readonly property bool flip: beside + width > root.area.x + root.area.width
            x: flip ? mark.x - Theme.space2 - width : beside
            y: Math.max(root.area.y, Math.min(root.area.y + root.area.height - height, mark.y + mark.height / 2 - height / 2))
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
                    text: root.reading.xText ?? ""
                    color: Theme.textMuted
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.textCaps
                    font.features: Theme.tabularDigits
                }
                Text {
                    objectName: "readingY"
                    text: root.reading.yText ?? ""
                    color: Theme.textMuted
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.textCaps
                    font.features: Theme.tabularDigits
                }
                Text {
                    objectName: "readingZ"
                    text: (root.reading.zText ?? "") !== "" ? root.reading.zText : qsTr("No value yet")
                    color: (root.reading.zText ?? "") !== "" ? Theme.text : Theme.textMuted
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.textDetail
                    font.weight: Theme.weightBold
                    font.features: Theme.tabularDigits
                }
            }
        }

        Item {
            id: pad
            objectName: "mapPad"
            x: root.area.x
            y: root.area.y
            width: root.area.width
            height: root.area.height
            // where the pointer is, as fractions of the picture from its left and bottom edges
            property real fx: 0
            property real fy: 0
            // a click gives the map the keys
            TapHandler {
                onTapped: root.forceActiveFocus(Qt.MouseFocusReason)
            }
            HoverHandler {
                id: hover
                onPointChanged: {
                    if (hovered) {
                        pad.fx = point.position.x / pad.width
                        pad.fy = 1 - point.position.y / pad.height
                        root.reading = cells.readingAt(pad.fx, pad.fy)
                    }
                }
            }
        }

        FocusRing {
            visible: root.visualFocus
            outside: false
            controlRadius: Theme.radiusMedium
        }
    }
}
