pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtGraphs

// Live line plot of manifest.plots[0]; batches arrive through bridge.pointsAppended.
Pane {
    id: root

    required property var bridge
    readonly property string xName: columnName(0)
    readonly property string yName: columnName(1)

    property real minX: 0
    property real maxX: 1
    property real minY: 0
    property real maxY: 1
    property bool hasData: false

    function columnName(i) {
        const plots = bridge.manifest.plots;
        return plots && plots.length > 0 ? plots[0][i] : "";
    }

    function reset() {
        series.clear();
        hasData = false;
        xAxis.min = 0;
        xAxis.max = 1;
        yAxis.min = 0;
        yAxis.max = 1;
    }

    // Axis range with a 5 % margin; a flat or single-valued range gets a fixed margin.
    function padded(lo, hi) {
        let pad = (hi - lo) * 0.05;
        if (pad === 0)
            pad = Math.abs(lo) * 0.05 || 1;
        return [lo - pad, hi + pad];
    }

    function append(points) {
        for (const p of points) {
            const x = p[xName];
            const y = p[yName];
            if (typeof x !== "number" || typeof y !== "number")
                continue;
            if (!hasData) {
                minX = maxX = x;
                minY = maxY = y;
                hasData = true;
            } else {
                minX = Math.min(minX, x);
                maxX = Math.max(maxX, x);
                minY = Math.min(minY, y);
                maxY = Math.max(maxY, y);
            }
            series.append(x, y);
        }
        if (!hasData)
            return;
        const rx = padded(minX, maxX);
        const ry = padded(minY, maxY);
        xAxis.min = rx[0];
        xAxis.max = rx[1];
        yAxis.min = ry[0];
        yAxis.max = ry[1];
    }

    Connections {
        target: root.bridge

        function onPointsAppended(points) {
            root.append(points);
        }
        function onRunStarted() {
            root.reset();
        }
    }

    ColumnLayout {
        anchors.fill: parent

        RowLayout {
            Layout.fillWidth: true

            Label {
                text: `${root.yName} vs ${root.xName}`
                font.bold: true
            }
            Item {
                Layout.fillWidth: true
            }
            Label {
                text: `${root.bridge.pointCount} points`
            }
        }

        GraphsView {
            Layout.fillWidth: true
            Layout.fillHeight: true

            theme: GraphsTheme {
                backgroundColor: root.palette.window
                plotAreaBackgroundColor: root.palette.base
                labelTextColor: root.palette.text
                grid.mainColor: root.palette.mid
                grid.subColor: root.palette.midlight
            }
            axisX: ValueAxis {
                id: xAxis

                min: 0
                max: 1
            }
            axisY: ValueAxis {
                id: yAxis

                min: 0
                max: 1
            }
            LineSeries {
                id: series

                color: root.palette.highlight
                width: 2
            }
        }
    }
}
