pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// The finder overlay: a field and the results the caller sets for each query. `results`: `{kind, title,
// subtitle, trailing, iconName, initials}`; `hints`: `{keys, label}`. Up, Down, Enter and Esc work.
Popup {
    id: root

    property alias text: input.text
    property alias placeholderText: input.placeholderText
    property var results: []
    property int currentIndex: 0
    property var hints: []
    // Shown under the field when a query has no result.
    property string emptyText
    property Item previousFocus
    // The keyboard opened the finder, or the last thing used was a key (not a click).
    property bool keyboard: false
    readonly property int maxRows: 6
    signal queryChanged(string text)
    signal activated(int index)

    // Opens with `query` in the field and the caret at its end.
    // The item is a control that shows its keyboard ring (not every focus item has `visualFocus`).
    function hasRing(item: var): bool {
        return item?.visualFocus === true
    }
    function openWith(query: string): void {
        text = query
        open()
    }

    function move(by: int): void {
        if (results.length > 0)
            currentIndex = Math.max(0, Math.min(results.length - 1, currentIndex + by))
    }

    function keyedActivate(): void {
        keyboard = true
        activate()
    }
    function activate(): void {
        if (currentIndex >= 0 && currentIndex < results.length) {
            const picked = currentIndex
            close()
            activated(picked)
        }
    }

    parent: Overlay.overlay
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    padding: 0
    x: parent ? (parent.width - width) / 2 : 0
    y: parent ? Math.round(parent.height * 0.12) : 0
    width: Math.min(Theme.finderWidth, parent ? parent.width - Theme.space5 * 2 : Theme.finderWidth)
    implicitHeight: contentHeight

    onAboutToShow: {
        previousFocus = root.parent ? root.parent.Window.activeFocusItem : null
        keyboard = hasRing(previousFocus)
        currentIndex = 0
    }
    onOpened: {
        input.forceActiveFocus(Qt.PopupFocusReason)
        input.cursorPosition = input.length
        input.deselect()
    }
    onClosed: {
        if (previousFocus)
            // The ring comes back if the keyboard opened the finder or closed it.
            // Qt may have given the focus back already, with its own reason: take it and give it again.
            previousFocus.focus = false
            previousFocus.forceActiveFocus(root.keyboard ? Qt.TabFocusReason : Qt.MouseFocusReason)
        previousFocus = null
    }
    onResultsChanged: {
        currentIndex = 0
        view.positionViewAtBeginning()
    }
    onCurrentIndexChanged: view.positionViewAtIndex(currentIndex, ListView.Contain)

    enter: Transition {
        NumberAnimation {
            property: "opacity"
            from: 0
            to: 1
            duration: Theme.durationNormal
        }
    }

    Overlay.modal: Rectangle {
        color: Theme.scrim
    }

    background: Rectangle {
        radius: Theme.radiusLargeFrame
        color: Theme.surfaceOverlay
        border.width: Theme.borderWidth
        border.color: Theme.dividerStrong

        AppShadow {
            radius: parent.radius
        }
    }

    contentItem: ColumnLayout {
        spacing: 0
        Accessible.role: Accessible.Dialog
        Accessible.name: input.placeholderText

        RowLayout {
            spacing: Theme.space3
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.rowHeight
            Layout.leftMargin: Theme.space4
            Layout.rightMargin: Theme.space4

            Icon {
                name: "search"
                size: Theme.iconMedium
                color: Theme.textMuted
                Layout.alignment: Qt.AlignVCenter
            }
            TextField {
                id: input

                background: null
                padding: 0
                font.family: Theme.fontFamily
                font.pixelSize: Theme.textName
                color: Theme.text
                placeholderTextColor: Theme.textMuted
                selectionColor: Theme.accent
                selectedTextColor: Theme.accentContrast
                verticalAlignment: TextInput.AlignVCenter
                selectByMouse: true
                Layout.fillWidth: true
                Layout.fillHeight: true
                Accessible.role: Accessible.EditableText
                Accessible.name: placeholderText
                onTextEdited: root.queryChanged(text)
                Keys.onUpPressed: event => {
                    root.keyboard = true
                    root.move(-1)
                    event.accepted = true
                }
                Keys.onDownPressed: event => {
                    root.keyboard = true
                    root.move(1)
                    event.accepted = true
                }
                Keys.onReturnPressed: root.keyedActivate()
                Keys.onEnterPressed: root.keyedActivate()
                Keys.onEscapePressed: {
                    root.keyboard = true
                    root.close()
                }
            }
            AppKeys {
                keys: ["Esc"]
                small: true
                Layout.alignment: Qt.AlignVCenter
            }
        }
        Rectangle {
            color: Theme.divider
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.borderWidth
        }
        ListView {
            id: view

            visible: root.results.length > 0
            model: root.results
            currentIndex: root.currentIndex
            clip: true
            interactive: contentHeight > height
            boundsBehavior: Flickable.StopAtBounds
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(root.results.length, root.maxRows) * Theme.navRowHeight
            Layout.minimumHeight: 0
            ScrollBar.vertical: AppScrollBar {}
            Accessible.role: Accessible.List
            Accessible.name: input.placeholderText

            delegate: Item {
                id: row

                required property int index
                required property var modelData
                readonly property bool current: root.currentIndex === index
                readonly property string icon: modelData.iconName ?? ""

                width: view.width
                height: Theme.navRowHeight
                Accessible.role: Accessible.ListItem
                Accessible.name: modelData.title
                Accessible.description: modelData.subtitle ?? ""

                Rectangle {
                    anchors.fill: parent
                    anchors.margins: Theme.space1
                    radius: Theme.radiusMediumFrame
                    color: row.current ? Theme.accentSoft : area.containsMouse ? Theme.surfaceHover : Theme.clear
                }
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: Theme.space3
                    anchors.rightMargin: Theme.space3
                    spacing: Theme.space3

                    AppAvatar {
                        visible: (row.modelData.initials ?? "") !== ""
                        initials: row.modelData.initials ?? ""
                        tone: row.modelData.tone ?? "neutral"
                        size: Theme.avatarSizeSmall + Theme.space2
                        Layout.alignment: Qt.AlignVCenter
                    }
                    Icon {
                        visible: (row.modelData.initials ?? "") === "" && (row.modelData.iconName ?? "") !== ""
                        name: row.icon
                        size: Theme.iconMedium
                        color: Theme.textMuted
                        Layout.alignment: Qt.AlignVCenter
                    }
                    ColumnLayout {
                        spacing: 0
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        Layout.alignment: Qt.AlignVCenter

                        AppLabel {
                            text: row.modelData.title
                            role: "strong"
                            Layout.fillWidth: true
                        }
                        AppLabel {
                            visible: (row.modelData.subtitle ?? "") !== ""
                            text: row.modelData.subtitle ?? ""
                            role: "detail"
                            Layout.fillWidth: true
                        }
                    }
                    AppLabel {
                        visible: (row.modelData.trailing ?? "") !== ""
                        text: row.modelData.trailing ?? ""
                        role: "detail"
                        Layout.maximumWidth: row.width * 0.3
                        Layout.alignment: Qt.AlignVCenter
                    }
                }
                MouseArea {
                    id: area

                    anchors.fill: parent
                    hoverEnabled: true
                    onClicked: {
                        root.keyboard = false
                        root.currentIndex = row.index
                        root.activate()
                    }
                }
            }
        }
        AppLabel {
            visible: root.results.length === 0 && root.emptyText !== ""
            text: root.emptyText
            color: Theme.textMuted
            horizontalAlignment: Text.AlignHCenter
            Layout.fillWidth: true
            Layout.margins: Theme.space4
        }
        Rectangle {
            visible: root.hints.length > 0
            color: Theme.divider
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.borderWidth
        }
        RowLayout {
            visible: root.hints.length > 0
            spacing: Theme.space4
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.statusLineHeight
            Layout.leftMargin: Theme.space4
            Layout.rightMargin: Theme.space4

            Repeater {
                model: root.hints

                RowLayout {
                    required property var modelData

                    spacing: Theme.space2 - Theme.space1 / 2
                    Layout.fillWidth: true
                    Layout.maximumWidth: Math.ceil(implicitWidth)
                    Layout.minimumWidth: 0

                    AppKeys {
                        keys: parent.modelData.keys
                        small: true
                        Layout.alignment: Qt.AlignVCenter
                    }
                    AppLabel {
                        text: parent.modelData.label
                        role: "detail"
                        Layout.fillWidth: true
                    }
                }
            }
        }
    }
}
