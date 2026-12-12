pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// One channel of a list role, a row of the list's card: its place, its channel, its limits in a line (Edit
// opens the limit fields), its state or reading, Zero when a run left it kept, up and down, and Take off. It
// shows what `Bench` says (`entry`) and passes what is typed or clicked back; Alt+Up and Alt+Down move it.
ColumnLayout {
    id: root

    required property string listRole
    required property int place
    // The instruments are on loan to a run: the core would refuse "in-run".
    property bool locked: false
    readonly property var entry: Bench.roles.find(item => item.role === root.listRole && item.index === root.place) ?? blank
    readonly property var blank: ({ name: "", role: "", index: -1, label: "", channel: "", limits: [], limitsState: "", missingCode: "", accepted: false, kept: null, readings: [], readingsSi: [], readAt: "" })
    readonly property bool member: root.entry.name !== ""
    readonly property bool holdsKept: !!root.entry.kept
    readonly property int count: Bench.lists[root.listRole]?.count ?? 0
    // The limit fields: open when they need doing as the row arrives (none, incomplete, refused), or when asked; they
    // then stay until Done, so the field being typed in never goes when its limits become complete.
    // Which channels have them open is the list's to keep (`openChannels`, by channel): the editor belongs to the
    // channel, so it follows a move and is not handed on to the one that slides up after a take-off.
    property var openChannels: ({})
    readonly property bool needsLimits: root.member && !root.entry.accepted
        && (root.entry.limitsState === "none" || root.entry.limitsState === "incomplete" || root.entry.limits.some(item => item.error !== ""))
    readonly property bool open: root.entry.channel !== "" && root.openChannels[root.entry.channel] === true
    readonly property bool hot: hover.hovered || root.activeFocus || root.within
    readonly property bool within: Window.window !== null && holdsFocus(Window.window.activeFocusItem)
    readonly property alias limitRow: limitRow
    readonly property alias zeroButton: zeroButton
    readonly property alias removeButton: removeButton
    readonly property alias removeChannel: removeButton
    readonly property alias memberChannel: memberChannel
    readonly property alias memberPlace: memberPlace
    readonly property alias memberLimits: summary
    readonly property alias memberReading: memberReading
    readonly property alias moveUp: upButton
    readonly property alias moveDown: downButton
    readonly property alias editLimits: editButton
    readonly property alias confirmLimits: confirmLimits
    readonly property alias warnButton: warnButton

    // Alt+Up and Alt+Down moved it to place `to`.
    signal moved(string role, int to)
    // The limit fields of `channel` opened or closed.
    signal openRequested(string channel, bool open)
    // Take off asked.
    signal removed(string role)
    // Work without limits asked for this channel.
    signal warnRequested(string role)

    function holdsFocus(item: var): bool {
        for (let found = item; found; found = found.parent) {
            if (found === root)
                return true
        }
        return false
    }

    function move(delta: int): void {
        const to = root.place + delta
        if (!root.member || root.locked || to < 0 || to >= root.count)
            return
        root.moved(root.listRole, to)
        Bench.moveChannel(root.listRole, root.place, to)
    }

    // The controls, in Tab order.
    function stops(): var {
        const found = []
        for (let i = 0; i < limitRow.count; i++)
            found.push((limitRow.itemAt(i) as BenchLimitField).field)
        found.push(warnButton, zeroButton, upButton, downButton, editButton, removeButton)
        return found
    }

    // The first control of the row (the limits when open, else Take off): where focus goes after a move.
    function focusFirst(): void {
        const first = root.open && limitRow.count > 0 ? (limitRow.itemAt(0) as BenchLimitField).field : editButton
        first.forceActiveFocus(Qt.TabFocusReason)
    }

    // A limit typed and not yet handed to the bench: the Confirm limits button shows.
    readonly property bool limitsPending: {
        for (let i = 0; i < limitRow.count; i++) {
            if ((limitRow.itemAt(i) as BenchLimitField)?.pending)
                return true
        }
        return false
    }

    objectName: "memberRow"
    spacing: 0
    onMemberChanged: {
        if (root.member && root.needsLimits)
            root.openRequested(root.entry.channel, true)
    }
    Component.onCompleted: {
        if (root.member && root.needsLimits)
            root.openRequested(root.entry.channel, true)
    }
    Keys.onPressed: event => {
        if (root.member && (event.modifiers & Qt.AltModifier) && (event.key === Qt.Key_Up || event.key === Qt.Key_Down)) {
            root.move(event.key === Qt.Key_Up ? -1 : 1)
            event.accepted = true
        }
    }

    HoverHandler {
        id: hover
    }
    Rectangle {
        visible: root.place > 0
        color: Theme.divider
        opacity: 0.6
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.borderWidth
    }
    RowLayout {
        spacing: Theme.space3
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.controlHeight + Theme.space1

        AppLabel {
            id: memberPlace
            objectName: "memberPlace"
            text: String(root.place + 1)
            role: "detail"
            horizontalAlignment: Text.AlignRight
            Layout.preferredWidth: Theme.space5
            Layout.alignment: Qt.AlignVCenter
        }
        AppLabel {
            id: memberChannel
            objectName: "memberChannel"
            text: BenchWords.channelName(root.entry.channel)
            role: "strong"
            Layout.preferredWidth: Theme.space7 * 2
            Layout.minimumWidth: 0
            Layout.alignment: Qt.AlignVCenter
        }
        AppLabel {
            id: summary
            objectName: "memberLimits"
            text: BenchWords.limitsSummary(root.entry)
            role: "detail"
            color: root.entry.limitsState === "set" || root.entry.accepted ? Theme.textMuted : Theme.warning
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.alignment: Qt.AlignVCenter

            HoverHandler {
                id: summaryHover
            }
            AppToolTip {
                text: BenchWords.limitsLine(root.entry.limits)
                visible: summaryHover.hovered && text !== ""
            }
        }
        AppLabel {
            id: memberReading
            objectName: root.entry.kept ? "memberKept" : "memberReading"
            text: root.entry.kept ? BenchWords.keptText(root.entry.kept) : (BenchWords.readingsSi(root.entry.readingsSi)[0] ?? "")
            color: root.entry.kept ? Theme.warning : Theme.textSecondary
            horizontalAlignment: Text.AlignRight
            Layout.minimumWidth: implicitWidth
            Layout.alignment: Qt.AlignVCenter
        }
        // The Zero slot is there on every row, so the readings end at the same edge whether a run left this one kept or not.
        Item {
            implicitWidth: zeroButton.implicitWidth
            implicitHeight: zeroButton.implicitHeight
            Layout.minimumWidth: implicitWidth
            Layout.alignment: Qt.AlignVCenter

            AppButton {
                id: zeroButton

                objectName: "memberZero"
                visible: !!root.entry.kept && !root.entry.keepOnly // a kind that only holds has no way back to zero
                text: qsTr("Zero")
                small: true
                enabled: !root.locked && !Bench.zeroing
                anchors.verticalCenter: parent.verticalCenter
                Accessible.name: qsTr("Zero %1").arg(BenchWords.roleName(root.entry))
                onClicked: Bench.stop(root.entry.name)
            }
        }
        RowLayout {
            spacing: 0
            Layout.alignment: Qt.AlignVCenter

            AppIconButton {
                id: upButton

                objectName: "moveUp"
                iconName: "chevron-up"
                label: qsTr("Move %1 up").arg(BenchWords.roleName(root.entry))
                enabled: !root.locked && root.place > 0
                opacity: root.hot ? 1 : 0
                onClicked: root.move(-1)
            }
            AppIconButton {
                id: downButton

                objectName: "moveDown"
                iconName: "chevron-down"
                label: qsTr("Move %1 down").arg(BenchWords.roleName(root.entry))
                enabled: !root.locked && root.place < root.count - 1
                opacity: root.hot ? 1 : 0
                onClicked: root.move(1)
            }
        }
        AppButton {
            id: editButton

            objectName: "editLimits"
            text: root.open ? qsTr("Done") : qsTr("Edit limits")
            small: true
            variant: "quiet"
            Layout.minimumWidth: implicitWidth
            Accessible.name: qsTr("Limits of %1").arg(BenchWords.roleName(root.entry))
            onClicked: root.openRequested(root.entry.channel, !root.open)
        }
        AppIconButton {
            id: removeButton

            objectName: "removeChannel"
            iconName: "x"
            label: qsTr("Take %1 off").arg(BenchWords.roleName(root.entry))
            enabled: !root.locked
            onClicked: {
                root.removed(root.listRole)
                Bench.removeChannel(root.listRole, root.place)
            }
        }
    }
    RowLayout {
        visible: root.open
        spacing: Theme.space2
        Layout.fillWidth: true
        Layout.leftMargin: Theme.space5 + Theme.space3
        Layout.bottomMargin: Theme.space3

        Repeater {
            id: limitRow

            model: root.open ? root.entry.limits.length : 0

            BenchLimitField {
                id: field

                required property int index
                // The delegate reads the row once: the binding below reads this.
                readonly property var shown: root.entry.limits[index] ?? BenchWords.blankLimit

                objectName: "limitField"
                enabled: !root.locked
                // A third each; a label that does not fit elides.
                Layout.preferredWidth: 1
                Layout.minimumWidth: 0
                role: root.entry.name
                limit: field.shown.name
                label: BenchWords.limitLabel(field.shown.name, field.shown.label)
                unit: field.shown.unit
                saved: field.shown.text
                good: field.shown.good
                fromFile: field.shown.fromFile
                code: field.shown.error
                detail: field.shown.error !== "" ? Bench.errorDetail(root.entry.name, field.shown.name) : ""
                warn: field.shown.text === "" && !root.entry.accepted
            }
        }
        AppButton {
            id: confirmLimits
            objectName: "confirmLimits"
            // Leaving a field or Enter confirms it too; the button says so to a mouse. It takes no focus, so the
            // field keeps it and is sent once, by the click.
            focusPolicy: Qt.NoFocus
            visible: root.limitsPending
            enabled: !root.locked
            text: qsTr("Confirm limits")
            variant: "accent"
            small: true
            Layout.fillWidth: false
            onClicked: {
                for (let i = 0; i < limitRow.count; i++)
                    (limitRow.itemAt(i) as BenchLimitField).send()
            }
        }
        AppButton {
            id: warnButton

            objectName: "warnButton"
            visible: root.entry.missingCode === "" && !root.entry.accepted
                && (root.entry.limitsState === "none" || root.entry.limitsState === "incomplete")
            enabled: !root.locked
            text: qsTr("Work without limits…")
            tone: "warning"
            small: true
            Layout.fillWidth: false
            onClicked: root.warnRequested(root.entry.name)
        }
    }
}
