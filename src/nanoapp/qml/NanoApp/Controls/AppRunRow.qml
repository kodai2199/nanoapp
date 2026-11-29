import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// One row of the Runs list: when, experiment, name, sample, the parameters (tabular digits), points, duration and
// how it ended. The words are the caller's. `ending` is "done", "stopped", "failed", "interrupted" or "notsafe"
// (`endingText` its word); `tags` are `{text, tone}` more tags after it ("Simulated", "No limits"). The
// fixed columns keep their width, so rows line up with a header; the experiment and the parameters share the
// rest and elide, the tags never do (a tag that has no room is cut at the cell's edge).
RowControl {
    id: root

    property string when
    property string experiment
    property string runName
    property string sample
    property string parameters
    property string points
    property string duration
    property string ending
    property string endingText
    property var tags: []

    // Widths of the fixed columns: a header uses the same.
    readonly property int whenWidth: 128
    readonly property int nameWidth: 40
    readonly property int sampleWidth: 52
    readonly property int pointsWidth: 44
    readonly property int durationWidth: 48
    readonly property int endingWidth: 232
    readonly property var wordsOf: [when, experiment, runName, sample, parameters, points, duration, endingText]
        .concat(tags.map(tag => tag.text)).filter(word => word !== "")

    implicitHeight: Theme.controlHeightLarge
    implicitWidth: Theme.windowMinWidth - Theme.sidebarWidth - Theme.contentPadding * 2
    leftPadding: Theme.space4
    rightPadding: Theme.space4
    accessibleTitle: wordsOf.join(", ")
    Layout.fillWidth: true
    Layout.minimumWidth: 0

    background: Rectangle {
        color: root.selected ? Theme.surfaceSelected : root.down ? Theme.surfacePressed
            : root.hot || root.focusShown ? Theme.surfaceHover : Theme.clear

        Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: Theme.borderWidth
            color: Theme.divider
        }
        FocusRing {
            visible: root.focusShown
            outside: false
            controlRadius: 0
        }
    }

    contentItem: RowLayout {
        spacing: Theme.space3

        AppLabel {
            objectName: "when"
            text: root.when
            color: Theme.textSecondary
            font.features: Theme.tabularDigits
            Layout.preferredWidth: root.whenWidth
            Layout.maximumWidth: root.whenWidth
        }
        AppLabel {
            objectName: "experiment"
            text: root.experiment
            Layout.fillWidth: true
            Layout.preferredWidth: 0
            Layout.horizontalStretchFactor: 3
        }
        AppLabel {
            objectName: "runName"
            text: root.runName
            font.weight: Theme.weightBold
            Layout.preferredWidth: root.nameWidth
            Layout.maximumWidth: root.nameWidth
        }
        AppLabel {
            objectName: "sample"
            text: root.sample
            color: Theme.textSecondary
            Layout.preferredWidth: root.sampleWidth
            Layout.maximumWidth: root.sampleWidth
        }
        Text {
            objectName: "parameters"
            text: root.parameters
            elide: Text.ElideRight
            color: Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textDetail
            font.features: Theme.tabularDigits
            Layout.fillWidth: true
            Layout.preferredWidth: 0
            Layout.horizontalStretchFactor: 2
            Layout.minimumWidth: 0
        }
        AppLabel {
            objectName: "points"
            text: root.points
            horizontalAlignment: Text.AlignRight
            font.features: Theme.tabularDigits
            Layout.preferredWidth: root.pointsWidth
            Layout.maximumWidth: root.pointsWidth
        }
        AppLabel {
            objectName: "duration"
            text: root.duration
            horizontalAlignment: Text.AlignRight
            color: Theme.textSecondary
            font.features: Theme.tabularDigits
            Layout.preferredWidth: root.durationWidth
            Layout.maximumWidth: root.durationWidth
        }
        Item {
            id: cell

            objectName: "ending"
            clip: true
            implicitHeight: Theme.tagHeight
            Layout.preferredWidth: root.endingWidth
            Layout.maximumWidth: root.endingWidth
            Layout.alignment: Qt.AlignVCenter

            // One line of tags; a tag that does not fit is not drawn (never half a tag).
            Flow {
                width: parent.width
                height: Theme.tagHeight
                spacing: Theme.space2

                Row {
                    visible: root.ending === "done"
                    spacing: Theme.space1
                    height: Theme.tagHeight
                    opacity: y > 0 ? 0 : 1

                    Icon {
                        anchors.verticalCenter: parent.verticalCenter
                        name: "check"
                        size: Theme.iconSmall
                        color: Theme.success
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: root.endingText
                        color: Theme.success
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.textBody
                        font.weight: Theme.weightBold
                    }
                }
                AppTag {
                    objectName: "endingTag"
                    visible: root.ending !== "done" && root.ending !== ""
                    opacity: y > 0 ? 0 : 1
                    text: root.endingText
                    tone: root.ending === "stopped" || root.ending === "interrupted" ? "warning" : "danger"
                }
                Repeater {
                    model: root.tags

                    AppTag {
                        required property var modelData

                        opacity: y > 0 ? 0 : 1
                        text: modelData.text
                        tone: modelData.tone
                    }
                }
            }
        }
    }
}
