pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// The head of the content: an optional badge and crumbs, the title, a line under it, and room for the one
// main action (declare it inside).
Item {
    id: root

    property string initials
    property var crumbs: []
    // Keep the room of the badge and crumbs row when it is empty, so the head is as high as its neighbours'.
    property bool keepCrumbRow: false
    property string title
    property string subtitle
    // The end of the subtitle (a date) that stays whole while the rest of the line elides.
    property string subtitleTail
    // The title and the line under it wrap instead of eliding (the instruments, whose line is long).
    property bool wrapTexts: false
    // The most of the header's width the buttons may take (the title and the lines under it wrap in the rest).
    property real actionShare: 0.6
    default property alias action: actionSlot.data
    // Under the title: a line that is more than text (a state with its dot).
    property alias detail: detailSlot.data
    // Beside the title: a tag with the state.
    property alias beside: besideSlot.data
    // What the title line has left beside the title, once the title and the queue chip have their room: a
    // squeezable thing put in `beside` shows only while it fits.
    readonly property real besideRoom: titleRow.width - Math.ceil(titleLabel.implicitWidth)
        - (chipSlot.visible ? Theme.queueChipMinWidth : 0) - (chipSlot.visible ? 3 : 2) * titleRow.spacing
    // Beside the title, after the tag: more chips of the page's status. The shell puts the runs-queue chip first
    // (`HeaderChips`), so it shows on every page while a queue exists.
    property alias chips: chipSlot.data
    readonly property alias subtitleHead: subtitleLabel
    // The crumb that goes somewhere (-1: none): focusable, Enter and click send `crumbClicked`; `linkName` is
    // its objectName and `linkItem` the item itself.
    property int linkedCrumb: -1
    property string linkName
    property Item linkItem
    // More crumbs that go somewhere (their indexes): objectName `<header's>Crumb<index>`, and the click or
    // Enter sends `crumbPicked(index)`.
    property var linkedCrumbs: []
    // The item before the first link in the Tab order (null: the native order), and the first and the last
    // link, for a screen that chains its first control to them.
    property Item prevItem
    property Item nextItem
    property Item firstLink
    property Item lastLink
    readonly property var links: {
        const found = []
        for (let i = 0; i < root.crumbs.length; i++) {
            if (i === root.linkedCrumb || root.linkedCrumbs.indexOf(i) >= 0)
                found.push(i)
        }
        return found
    }

    signal crumbClicked
    signal crumbPicked(int index)

    function pick(index) {
        if (index === root.linkedCrumb)
            root.crumbClicked()
        root.crumbPicked(index)
    }

    // the actions start below the top, and what they say may wrap: both count
    implicitHeight: Math.max(texts.implicitHeight, actionSlot.implicitHeight + actionSlot.Layout.topMargin)
    implicitWidth: Theme.windowMinWidth - Theme.sidebarWidth
    Accessible.role: Accessible.Heading
    Accessible.name: title
    Accessible.description: subtitle

    // The crumb row's band: an empty stretch of the title bar (declared first, so the crumbs
    // and the action keep their clicks). The room above the head is the window's (Main).
    AppDragArea {
        width: root.width
        height: Theme.avatarSizeSmall + Theme.space2
    }
    RowLayout {
        anchors.fill: parent
        spacing: Theme.space4

        ColumnLayout {
            id: texts

            spacing: 0
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            // A column's largest width is the smallest of its rows' (a short crumb row caps the title row):
            // it takes all the room the action leaves, as the title and the lines under it need it.
            Layout.maximumWidth: Number.POSITIVE_INFINITY
            Layout.alignment: Qt.AlignTop

            RowLayout {
                visible: root.keepCrumbRow || root.initials !== "" || root.crumbs.length > 0
                // The window buttons may stand over this row (the action is lower, clear of them).
                Layout.rightMargin: Theme.titleInsetRight
                Layout.minimumHeight: Theme.avatarSizeSmall
                spacing: Theme.space2
                Layout.fillWidth: true
                Layout.bottomMargin: Theme.space2
                Layout.minimumWidth: 0  // long crumbs must not widen the title row under the buttons

                AppAvatar {
                    visible: root.initials !== ""
                    initials: root.initials
                    tone: "accent"
                    size: Theme.avatarSizeSmall
                }
                Repeater {
                    model: root.crumbs

                    RowLayout {
                        id: crumb

                        required property int index
                        required property string modelData

                        spacing: Theme.space2
                        Layout.fillWidth: true
                        Layout.maximumWidth: Math.ceil(implicitWidth)
                        // A crumb keeps its text (up to a quarter of the head) and the crumbs after it give way: the one
                        // that goes somewhere is a button, and the last one ("Project: ...") keeps its prefix.
                        Layout.minimumWidth: Math.min(Math.ceil(implicitWidth), Math.round(root.width * 0.25))

                        Icon {
                            visible: crumb.index > 0
                            name: "chevron-right"
                            size: Theme.iconTiny
                            color: Theme.textFaint
                        }
                        AppLabel {
                            id: crumbLabel

                            readonly property bool linked: crumb.index === root.linkedCrumb || root.linkedCrumbs.indexOf(crumb.index) >= 0

                            objectName: crumb.index === root.linkedCrumb ? root.linkName : linked ? root.objectName + "Crumb" + crumb.index : "" // lint-ok: an item's name, not shown
                            text: crumb.modelData
                            font.weight: Theme.weightMedium
                            color: !linked ? Theme.textMuted : crumbHover.containsMouse ? Theme.accentHover : Theme.accent
                            font.underline: linked && crumbHover.containsMouse
                            activeFocusOnTab: linked
                            Accessible.role: linked ? Accessible.Button : Accessible.StaticText
                            Accessible.name: text
                            Layout.fillWidth: true
                            Layout.preferredHeight: linked ? Theme.controlHeightSmall : -1
                            verticalAlignment: Text.AlignVCenter
                            Keys.onTabPressed: event => {
                                const last = linked && crumb.index === root.links[root.links.length - 1]
                                const to = !linked ? null : last ? root.nextItem : crumbLabel.nextItemInFocusChain(true)
                                event.accepted = to !== null
                                if (to)
                                    to.forceActiveFocus(Qt.TabFocusReason)
                            }
                            Keys.onBacktabPressed: event => {
                                const to = linked && crumb.index === root.links[0] ? root.prevItem : null
                                event.accepted = to !== null
                                if (to)
                                    to.forceActiveFocus(Qt.BacktabFocusReason)
                            }
                            Keys.onReturnPressed: event => {
                                event.accepted = linked && !(event.modifiers & Qt.ControlModifier)
                                if (event.accepted)
                                    root.pick(crumb.index)
                            }
                            Keys.onEnterPressed: event => {
                                event.accepted = linked && !(event.modifiers & Qt.ControlModifier)
                                if (event.accepted)
                                    root.pick(crumb.index)
                            }
                            Keys.onSpacePressed: event => {
                                event.accepted = linked
                                if (linked)
                                    root.pick(crumb.index)
                            }
                            Component.onCompleted: {
                                if (crumb.index === root.linkedCrumb)
                                    root.linkItem = crumbLabel
                                if (linked && crumb.index === root.links[0])
                                    root.firstLink = crumbLabel
                                if (linked && crumb.index === root.links[root.links.length - 1])
                                    root.lastLink = crumbLabel
                            }

                            MouseArea {
                                id: crumbHover

                                anchors.fill: parent
                                enabled: crumbLabel.linked
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.pick(crumb.index)
                            }
                            FocusRing {
                                visible: crumbLabel.linked && crumbLabel.activeFocus
                                controlRadius: Theme.radiusMedium
                            }
                            // A crumb that elides says its whole text on hover.
                            HoverHandler {
                                id: crumbHovered
                            }
                            AppToolTip {
                                objectName: "crumbTip"
                                text: crumb.modelData
                                visible: crumbHovered.hovered && crumbLabel.truncated
                            }
                        }
                    }
                }
            }
            RowLayout {
                id: titleRow

                spacing: Theme.space3
                Layout.fillWidth: true
                Layout.minimumWidth: 0

                AppLabel {
                    id: titleLabel

                    text: root.title
                    role: "title"
                    wrap: root.wrapTexts
                    Layout.fillWidth: true
                    Layout.maximumWidth: Math.ceil(implicitWidth)
                    // The title keeps its text (up to 40% of the header) while the chip is there: the chip gives way first.
                    Layout.minimumWidth: chipLoader.wanted ? Math.min(Math.ceil(implicitWidth), Math.round(root.width * 0.4)) : 0
                }
                RowLayout {
                    id: besideSlot

                    spacing: Theme.space2
                    Layout.alignment: Qt.AlignVCenter
                }
                RowLayout {
                    id: chipSlot

                    spacing: Theme.space2
                    // Empty, it takes no room: the loader (its first child) shows, or a page put a chip of its own.
                    visible: chipLoader.wanted || children.length > 1
                    Layout.fillWidth: true
                    Layout.maximumWidth: Math.ceil(implicitWidth)
                    Layout.alignment: Qt.AlignVCenter

                    Loader {
                        id: chipLoader

                        sourceComponent: HeaderChips.queue
                        // `visible` of a child follows its parent's: the slot is shown by this, not by that.
                        readonly property bool wanted: status === Loader.Ready
                        visible: wanted
                        Layout.fillWidth: true
                        Layout.maximumWidth: Math.ceil(implicitWidth)
                        // It gives way to the title before the chip is cut.
                        Layout.minimumWidth: Math.min(implicitWidth, Theme.queueChipMinWidth)
                    }
                }
                Item {
                    visible: besideSlot.children.length > 0 || chipSlot.visible
                    Layout.fillWidth: true
                }
            }
            RowLayout {
                id: subtitleRow

                // The end of the line (a date) that stays whole while the rest elides.
                readonly property bool tailed: root.subtitleTail !== "" && !root.wrapTexts && root.subtitle.endsWith(root.subtitleTail)
                    && root.subtitle.length > root.subtitleTail.length
                readonly property string head: tailed ? root.subtitle.slice(0, root.subtitle.length - root.subtitleTail.length).replace(/[\s·]+$/, "") : root.subtitle
                visible: root.subtitle !== ""
                spacing: Theme.space1
                Layout.fillWidth: true
                Layout.topMargin: Theme.space1

                // With a tail the name keeps room for it at its right (`rightPadding`, so it elides first) and
                // the date is drawn right after the name's text, not at the end of the row.
                AppLabel {
                    id: subtitleLabel

                    objectName: "subtitleHead"
                    visible: subtitleRow.head !== ""
                    text: subtitleRow.head
                    wrap: root.wrapTexts
                    font.pixelSize: Theme.textName
                    color: Theme.textMuted
                    rightPadding: subtitleRow.tailed ? Math.ceil(tailLabel.implicitWidth) + subtitleRow.spacing : 0
                    Layout.fillWidth: true

                    AppLabel {
                        id: tailLabel

                        objectName: "subtitleTail"
                        visible: subtitleRow.tailed
                        text: "· " + root.subtitleTail
                        elide: Text.ElideNone
                        font.pixelSize: Theme.textName
                        color: Theme.textMuted
                        x: subtitleLabel.leftPadding + Math.min(subtitleLabel.implicitWidth - subtitleLabel.leftPadding - subtitleLabel.rightPadding, subtitleLabel.width - subtitleLabel.leftPadding - subtitleLabel.rightPadding) + subtitleRow.spacing
                        y: subtitleLabel.topPadding
                        width: Math.ceil(implicitWidth)
                    }
                }
            }
            RowLayout {
                id: detailSlot

                visible: children.length > 0
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                // As tall as the subtitle line it replaces, so the header does not change size.
                Layout.minimumHeight: Math.ceil(subtitleLabel.implicitHeight)
                Layout.topMargin: Theme.space1
            }
        }
        RowLayout {
            id: actionSlot

            spacing: Theme.space2
            Layout.fillWidth: false
            // As the reference: its top is 20 below the top of the header.
            Layout.alignment: Qt.AlignTop
            Layout.topMargin: Theme.space4 + Theme.space1
            // buttons never elide: the slot keeps the width they ask for (up to 0.6 of the header, so the title keeps room); the title and the line under it wrap.
            Layout.maximumWidth: root.width * root.actionShare
            Layout.minimumWidth: Math.min(implicitWidth, root.width * root.actionShare)
        }
    }
}
