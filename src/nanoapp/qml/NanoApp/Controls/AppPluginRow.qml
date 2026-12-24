import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// One plugin in a list: its name, where it comes from, its state (`status` as in AppStateDot) and, when
// `updateText` is set, an Update button. The words are the caller's. The ⋯ button (or the Menu key, or
// a right click) asks for the menu: the caller owns it. `hidden`: dimmed and tagged `hiddenText`.
AppRow {
    id: root

    // What the caller knows the plugin by.
    property string path
    property string title
    property string source
    // Why it is not ready, in danger colour under the source ("" none).
    property string why
    // What the core found out and is not wrong, in the plain colour under `why` ("" for none).
    property string note
    property string status: "idle"
    property string stateText
    property bool hidden: false
    property string hiddenText
    // The Update button's words (empty: no button).
    property string updateText

    // Of a plugin that did not load: the words of the button that reads it again (empty: neither
    // button), and of the one that shows its folder.
    property string againText
    property string folderText
    // Of a driver the open instruments do not have yet: its line and the button that opens them again.
    property string waitText
    property string refreshText
    property bool refreshEnabled: true
    // Lines the reason asks to paste somewhere: "Copy" beside it (empty: none).
    property string copyValue

    // The Update button was pressed, and these two.
    signal updateRequested
    signal againRequested
    signal folderRequested
    signal refreshRequested

    hasMenu: true
    accessibleTitle: [title, source, hidden ? hiddenText : "", stateText, waitText].filter(word => word !== "").join(", ")
    implicitHeight: Math.max(Theme.controlHeightLarge, content.implicitHeight + Theme.space3 * 2)
    leftPadding: Theme.space4
    rightPadding: Theme.controlHeightSmall + Theme.space5
    opacity: hidden ? 0.6 : 1
    Layout.fillWidth: true
    Layout.minimumWidth: 0

    background: Rectangle {
        color: root.down ? Theme.surfacePressed : root.hot || root.focusShown ? Theme.surfaceHover : Theme.clear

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
        id: content
        spacing: Theme.space4

        ColumnLayout {
            spacing: Theme.space1
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.alignment: Qt.AlignVCenter

            RowLayout {
                spacing: Theme.space2

                AppLabel {
                    text: root.title
                    role: "name"
                    elide: Text.ElideRight
                    Layout.maximumWidth: content.width / 2
                }

                AppTag {
                    objectName: "pluginHidden"
                    visible: root.hidden
                    text: root.hiddenText
                    tone: "neutral"
                }
            }

            AppLabel {
                text: root.source
                role: "detail"
                wrap: true  // a path goes onto a second line: the version before it is never cut
                Layout.fillWidth: true
                Layout.preferredWidth: 0
            }

            AppLabel {
                objectName: "pluginWhy"
                visible: root.why !== ""
                text: root.why
                role: "detail"
                color: Theme.danger
                wrap: true  // the whole cause, whatever its length: a build's own words are what tells what to do
                Layout.fillWidth: true
                Layout.preferredWidth: 0
            }
            AppLabel {
                objectName: "pluginNote"
                visible: root.note !== ""
                text: root.note
                role: "detail"
                wrap: true
                maximumLineCount: 4
                elide: Text.ElideRight
                Layout.fillWidth: true
                Layout.preferredWidth: 0
            }

            AppLabel {
                objectName: "pluginWaits"
                visible: root.waitText !== ""
                text: root.waitText
                role: "detail"
                wrap: true
                Layout.fillWidth: true
                Layout.preferredWidth: 0
            }

            // Under the reason: beside it they would be cut, and they are the next action.
            Flow {
                visible: root.againText !== "" || root.folderText !== "" || root.waitText !== "" || root.copyValue !== ""
                spacing: Theme.space2
                Layout.fillWidth: true
                Layout.preferredWidth: 0

                AppCopyButton {
                    objectName: "pluginCopy"
                    visible: root.copyValue !== ""
                    value: root.copyValue
                    small: true
                }

                AppButton {
                    objectName: "pluginRefresh"
                    visible: root.waitText !== ""
                    text: root.refreshText
                    enabled: root.refreshEnabled
                    variant: "accent"
                    small: true
                    onClicked: root.refreshRequested()
                }

                AppButton {
                    objectName: "pluginAgain"
                    visible: root.againText !== ""
                    text: root.againText
                    variant: "accent"
                    small: true
                    onClicked: root.againRequested()
                }

                AppButton {
                    objectName: "pluginFolder"
                    visible: root.folderText !== ""
                    text: root.folderText
                    small: true
                    onClicked: root.folderRequested()
                }
            }
        }

        AppStateDot {
            status: root.status
            text: root.stateText
            maxLines: 3 // the progress of a preparation, with its count, is not cut
            Layout.preferredWidth: Math.min(Math.ceil(naturalWidth) + 1, Theme.settingChoiceWidth) // a pixel of slack: "Ready" fits
            Layout.minimumWidth: Layout.preferredWidth // the state never breaks inside a word
            Layout.fillWidth: false
            Layout.alignment: Qt.AlignVCenter
        }

        AppButton {
            objectName: "pluginUpdate"
            visible: root.updateText !== ""
            text: root.updateText
            variant: "accent"
            small: true
            Layout.alignment: Qt.AlignVCenter
            onClicked: root.updateRequested()
        }
    }
}
