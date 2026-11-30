import QtQuick
import QtQuick.Layouts
import NanoApp.Bridge
import NanoApp.Controls
import NanoApp.Theme

// Every component of NanoApp.Controls in its states: pictures (shots.py) and tests. The top is a believable
// frame (side bar, header, grid of cards, status line); the loose parts follow.
Item {
    id: root

    // "dialog", "confirm" or "both" opens a dialog (or two, side by side), "menu" a card's menu and
    // "finder" the finder, once the page is shown (used by the pictures).
    property string openDialog
    // "bench", "plot" or "run" scrolls the page to those parts (used by the pictures).
    property string showPart
    // False while what openDialog asks for is still opening.
    readonly property bool ready: (openDialog !== "dialog" && openDialog !== "both" || plainDialog.opened)
        && (openDialog !== "confirm" && openDialog !== "both" || confirmDialog.opened)
        && (openDialog !== "both" || limitsDialog.opened)
        && (openDialog !== "menu" || cardMenu.opened)
        && (openDialog !== "finder" || finder.opened)
    readonly property bool side: openDialog === "both"
    readonly property var people: [
        { name: qsTr("Anna Rossi"), initials: qsTr("AR"), info: qsTr("14 runs · 21 May"), when: "" },
        { name: qsTr("Bruno Verdi"), initials: qsTr("BV"), info: qsTr("3 runs"), when: "" },
        { name: qsTr("Chiara Neri"), initials: qsTr("CN"), info: qsTr("No runs yet"), when: "" }
    ]
    readonly property var projects: [
        { name: qsTr("Transfer curves"), parent: qsTr("in Graphene FETs"), runs: qsTr("9 runs"), when: qsTr("21 May 2026") },
        { name: qsTr("Output curves"), parent: qsTr("in Graphene FETs"), runs: qsTr("3 runs"), when: qsTr("17 May 2026") },
        { name: qsTr("Graphene FETs"), parent: qsTr("Top level · 2 projects inside"), runs: qsTr("12 runs"), when: qsTr("21 May 2026") },
        { name: qsTr("MoS₂ pilot"), parent: qsTr("Top level"), runs: qsTr("2 runs"), when: qsTr("3 Apr 2026") }
    ]

    // A transfer curve as the run screens show it: Ids (in A) against Vg from -20 V in 0.5 V steps.
    function transfer(count: int): var {
        const xs = []
        const ys = []
        for (let i = 0; i < count; i++) {
            const vg = -20 + 0.5 * i
            xs.push(vg)
            ys.push(1e-6 * (0.4 + 24 / (1 + Math.exp((vg + 4) / 7))))
        }
        return { xs: xs, ys: ys }
    }

    component SampleCard: Rectangle {
        default property alias content: column.data

        implicitHeight: column.implicitHeight + Theme.space4 * 2
        radius: Theme.radiusLarge
        color: Theme.surfaceCard
        border.width: Theme.borderWidth
        border.color: Theme.divider
        Layout.fillWidth: true
        Layout.preferredWidth: 1
        Layout.alignment: Qt.AlignTop

        ColumnLayout {
            id: column

            x: Theme.space4
            y: Theme.space4
            width: parent.width - Theme.space4 * 2
            spacing: Theme.space3
        }
    }

    implicitWidth: Theme.windowMinWidth
    implicitHeight: page.implicitHeight
    Component.onCompleted: {
        if (openDialog === "dialog" || openDialog === "both")
            plainDialog.open()
        if (openDialog === "confirm" || openDialog === "both")
            confirmDialog.open()
        if (openDialog === "both")
            limitsDialog.open()
        if (openDialog === "finder")
            finder.openWith(qsTr("tra"))
    }

    Rectangle {
        anchors.fill: parent
        color: Theme.surfaceCanvas
    }

    Flickable {
        id: flick

        anchors.fill: parent
        contentWidth: width
        contentHeight: page.implicitHeight
        clip: true

        ColumnLayout {
            id: page

            width: parent.width
            spacing: 0

            // --- the frame ---------------------------------------------------------------------
            RowLayout {
                spacing: 0
                Layout.fillWidth: true
                Layout.preferredHeight: Theme.windowMinHeight

                AppSidebar {
                    objectName: "frameSidebar"
                    name: qsTr("NanoApp")
                    Layout.fillHeight: true
                    Layout.preferredWidth: Theme.sidebarWidth

                    AppNavLabel {
                        text: qsTr("Who is measuring?")
                        actionLabel: qsTr("New user")
                    }
                    Repeater {
                        model: root.people

                        AppNavItem {
                            required property int index
                            required property var modelData

                            title: modelData.name
                            subtitle: modelData.info
                            initials: modelData.initials
                            trailingText: modelData.when
                            selected: index === 0
                            hasMenu: true
                            menuLabel: qsTr("User menu")
                        }
                    }
                    AppNavItem {
                        small: true
                        title: qsTr("New user")
                        iconName: "user-plus"
                        keys: [qsTr("Ctrl U")]
                    }
                    Item {
                        Layout.fillHeight: true
                    }
                    AppUserProjectCard {
                        initials: qsTr("AR")
                        userName: qsTr("Anna Rossi")
                        projectName: qsTr("Transfer curves")
                        Layout.fillWidth: true
                    }

                    foot: [
                        AppNavItem {
                            small: true
                            title: qsTr("Settings")
                            iconName: "settings"
                            keys: [qsTr("Ctrl ,")]
                        },
                        RowLayout {
                            spacing: Theme.space2

                            AppSegmented {
                                label: qsTr("Language")
                                currentValue: 0
                                model: [{ value: 0, text: qsTr("EN") },
                                        { value: 1, text: qsTr("IT") }]
                                Layout.fillWidth: true
                            }
                            AppSegmented {
                                label: qsTr("Appearance")
                                currentValue: Theme.dark ? 1 : 0
                                model: [{ value: 0, text: qsTr("Light"), iconName: "sun" },
                                        { value: 1, text: qsTr("Dark"), iconName: "moon" }]
                                Layout.fillWidth: true
                            }
                        }
                    ]
                }
                ColumnLayout {
                    spacing: 0
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    ColumnLayout {
                        spacing: 0
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.leftMargin: Theme.space6
                        Layout.rightMargin: Theme.space6
                        Layout.topMargin: Theme.contentPadding

                        AppContentHeader {
                            initials: qsTr("AR")
                            crumbs: [qsTr("Anna Rossi")]
                            title: qsTr("Projects")
                            subtitle: qsTr("4 projects · last opened Transfer curves, 21 May 2026")
                            Layout.fillWidth: true
                            Layout.bottomMargin: Theme.space5

                            AppButton {
                                text: qsTr("Open Transfer curves")
                                variant: "accent"
                                large: true
                                keys: ["↵"]
                            }
                        }
                        RowLayout {
                            spacing: Theme.space4
                            Layout.fillWidth: true
                            Layout.bottomMargin: Theme.space4

                            AppSearchField {
                                placeholderText: qsTr("Find a project")
                                clearLabel: qsTr("Clear")
                                keys: ["/"]
                                Layout.fillWidth: false
                                Layout.preferredWidth: Theme.findFieldWidth
                            }
                            Item {
                                Layout.fillWidth: true
                            }
                            AppLabel {
                                text: qsTr("Sorted by last opened")
                                color: Theme.textMuted
                            }
                        }
                        AppCardGrid {
                            id: frameGrid
                            objectName: "frameGrid"

                            label: qsTr("Projects")
                            model: root.projects
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.leftMargin: -margin
                            Layout.rightMargin: -margin
                            delegate: AppSelectCard {
                                required property int index
                                required property var modelData

                                title: modelData.name
                                subtitle: modelData.parent
                                iconName: "folder"
                                tag: index === 0 ? qsTr("Last used") : ""
                                leftText: modelData.runs
                                rightText: modelData.when
                                hasMenu: true
                                menuLabel: qsTr("Project menu")
                            }
                            trailing: AppDashedCard {
                                text: qsTr("New project")
                                keys: [qsTr("Ctrl N")]
                            }
                        }
                    }
                    AppStatusLine {
                        stateText: qsTr("No instruments in use")
                        hints: [
                            { keys: ["←", "→", "↑", "↓"], label: qsTr("move") },
                            { keys: ["↵"], label: qsTr("open") },
                            { keys: [qsTr("Ctrl N")], label: qsTr("new project") },
                            { keys: ["/"], label: qsTr("find") },
                            { keys: ["Del"], label: qsTr("move to trash") }
                        ]
                        Layout.fillWidth: true
                    }
                }
            }

            // --- loose parts -------------------------------------------------------------------
            ColumnLayout {
                id: loose

                spacing: Theme.space4
                Layout.fillWidth: true
                Layout.margins: Theme.contentPadding

                AppLabel {
                    text: qsTr("Loose parts")
                    role: "title"
                    Layout.fillWidth: true
                }
                AppLabel {
                    text: qsTr("Mark, badges, keys and tags")
                    role: "caps"
                    Layout.fillWidth: true
                }
                RowLayout {
                    spacing: Theme.space3
                    Layout.fillWidth: true

                    AppMark {}
                    AppMark {
                        size: Theme.avatarSize
                    }
                    AppAvatar {
                        initials: qsTr("AR")
                        tone: "accent"
                    }
                    AppAvatar {
                        initials: qsTr("BV")
                    }
                    AppAvatar {
                        initials: qsTr("AR")
                        tone: "accent"
                        size: Theme.avatarSizeSmall
                    }
                    AppKeys {
                        keys: [qsTr("Ctrl ,")]
                    }
                    AppKeys {
                        keys: ["←", "→"]
                        small: true
                    }
                    AppTag {
                        text: qsTr("Last used")
                    }
                    AppTag {
                        text: qsTr("Neutral")
                        tone: "neutral"
                    }
                    Item {
                        Layout.fillWidth: true
                    }
                }
                AppLabel {
                    text: qsTr("Rows and cards")
                    role: "caps"
                    Layout.fillWidth: true
                }
                RowLayout {
                    spacing: Theme.space4
                    Layout.fillWidth: true

                    ColumnLayout {
                        spacing: Theme.space1
                        Layout.preferredWidth: Theme.sidebarWidth
                        Layout.alignment: Qt.AlignTop

                        AppNavItem {
                            title: qsTr("Selected")
                            subtitle: qsTr("with a menu")
                            initials: qsTr("BV")
                            selected: true
                            hasMenu: true
                            menuLabel: qsTr("User menu")
                        }
                        AppNavItem {
                            title: qsTr("Plain")
                            subtitle: qsTr("3 runs")
                            initials: qsTr("CN")
                            trailingText: qsTr("Today")
                        }
                        AppNavItem {
                            title: qsTr("A name that is much too long to fit in the side bar at all")
                            subtitle: qsTr("A line under it that is just as long as the name above")
                            initials: qsTr("DB")
                        }
                        AppNavItem {
                            small: true
                            title: qsTr("Quiet action")
                            iconName: "plus"
                            keys: [qsTr("Ctrl N")]
                        }
                        AppNavItem {
                            enabled: false
                            small: true
                            title: qsTr("Disabled")
                            iconName: "settings"
                        }
                    }
                    ColumnLayout {
                        spacing: Theme.space4
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignTop

                        RowLayout {
                            spacing: Theme.space4
                            Layout.fillWidth: true

                            AppSelectCard {
                                title: qsTr("Selected")
                                subtitle: qsTr("in Graphene FETs")
                                iconName: "folder"
                                tag: qsTr("Last used")
                                leftText: qsTr("9 runs")
                                rightText: qsTr("21 May 2026")
                                selected: true
                                hasMenu: true
                                menuLabel: qsTr("Project menu")
                                Layout.fillWidth: true
                            }
                            AppSelectCard {
                                title: qsTr("A project with a name too long to fit on one line of a card")
                                subtitle: qsTr("Top level")
                                iconName: "folder"
                                leftText: qsTr("2 runs")
                                rightText: qsTr("3 Apr 2026")
                                hasMenu: true
                                menuLabel: qsTr("Project menu")
                                Layout.fillWidth: true
                            }
                        }
                        AppDashedCard {
                            text: qsTr("New project")
                            keys: [qsTr("Ctrl N")]
                            Layout.fillWidth: true
                        }
                    }
                }
                AppLabel {
                    text: qsTr("Buttons and fields")
                    role: "caps"
                    Layout.fillWidth: true
                }
                RowLayout {
                    spacing: Theme.space3
                    Layout.fillWidth: true

                    AppButton {
                        text: qsTr("Plain")
                    }
                    AppButton {
                        text: qsTr("Accent")
                        variant: "accent"
                        iconName: "plus"
                        keys: ["↵"]
                    }
                    AppButton {
                        text: qsTr("Remove")
                        variant: "danger"
                    }
                    AppButton {
                        text: qsTr("Quiet")
                        variant: "quiet"
                    }
                    AppButton {
                        text: qsTr("Busy")
                        busy: true
                    }
                    AppButton {
                        text: qsTr("Disabled")
                        enabled: false
                    }
                    AppIconButton {
                        label: qsTr("Settings")
                        iconName: "settings"
                    }
                    AppBusy {}
                    Item {
                        Layout.fillWidth: true
                    }
                }
                RowLayout {
                    spacing: Theme.space4
                    Layout.fillWidth: true

                    AppTextField {
                        label: qsTr("Name")
                        placeholderText: qsTr("Type a name")
                        Layout.fillWidth: true
                    }
                    AppTextField {
                        label: qsTr("With an error")
                        text: qsTr("Anna")
                        errorText: qsTr("That name is taken.")
                        Layout.fillWidth: true
                    }
                    AppSearchField {
                        placeholderText: qsTr("Find")
                        clearLabel: qsTr("Clear")
                        keys: [qsTr("Ctrl K")]
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignBottom
                    }
                }
                AppLabel {
                    text: qsTr("Choices, steps and settings")
                    role: "caps"
                    Layout.fillWidth: true
                }
                RowLayout {
                    spacing: Theme.space5
                    Layout.fillWidth: true

                    ColumnLayout {
                        spacing: Theme.space4
                        Layout.preferredWidth: Theme.cardMinWidth
                        Layout.alignment: Qt.AlignTop

                        AppSegmented {
                            label: qsTr("Appearance")
                            currentValue: 0
                            model: [{ value: 0, text: qsTr("System") },
                                    { value: 1, text: qsTr("Light") },
                                    { value: 2, text: qsTr("Dark") }]
                            Layout.fillWidth: true
                        }
                        AppSteps {
                            Layout.fillWidth: true
                            steps: [
                                { title: qsTr("Add yourself"), text: qsTr("Your runs are kept in a folder of your own."), state: "done" },
                                { title: qsTr("Make a project"), text: qsTr("One for each line of work."), state: "current" },
                                { title: qsTr("Set up the bench"), text: qsTr("Instruments and safety limits."), state: "todo" }
                            ]
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignTop

                        AppSettingRow {
                            title: qsTr("Language")
                            note: qsTr("Applied at once.")

                            AppSegmented {
                                label: qsTr("Language")
                                currentValue: 1
                                model: [{ value: 0, text: qsTr("English") }, { value: 1, text: qsTr("Italiano") }]
                                Layout.preferredWidth: Theme.cardMinWidth / 2 + Theme.space6
                            }
                        }
                        AppSettingRow {
                            title: qsTr("Dark appearance")
                            note: qsTr("Kept for each user.")

                            AppButton {
                                text: qsTr("On")
                            }
                        }
                        AppSettingRow {
                            title: qsTr("Data folder")
                            note: qsTr("Everything you make is kept here.")

                            AppButton {
                                text: qsTr("Change")
                            }
                        }
                    }
                }
                AppLabel {
                    text: qsTr("Messages, empty state and shadow")
                    role: "caps"
                    Layout.fillWidth: true
                }
                RowLayout {
                    spacing: Theme.space4
                    Layout.fillWidth: true

                    ColumnLayout {
                        spacing: Theme.space2
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignTop

                        AppMessage {
                            tone: "info"
                            text: qsTr("Your settings are kept for each user.")
                            Layout.fillWidth: true
                        }
                        AppMessage {
                            tone: "success"
                            text: qsTr("The project was created.")
                            closeLabel: qsTr("Close")
                            Layout.fillWidth: true
                        }
                        AppMessage {
                            tone: "warning"
                            text: qsTr("The data folder is almost full.")
                            actionLabel: qsTr("Open")
                            Layout.fillWidth: true
                        }
                        AppMessage {
                            tone: "error"
                            text: qsTr("The folder could not be moved to the trash.")
                            closeLabel: qsTr("Close")
                            Layout.fillWidth: true
                        }
                        RowLayout {
                            spacing: Theme.space2

                            AppButton {
                                text: qsTr("Open a dialog")
                                onClicked: plainDialog.open()
                            }
                            AppButton {
                                text: qsTr("Open a confirmation")
                                variant: "danger"
                                onClicked: confirmDialog.open()
                            }
                        }
                    }
                    ColumnLayout {
                        Layout.preferredWidth: Theme.cardMinWidth
                        Layout.alignment: Qt.AlignTop

                        AppEmptyState {
                            iconName: "users"
                            title: qsTr("No users yet")
                            text: qsTr("Add the first one to begin.")
                            Layout.fillWidth: true
                            Layout.preferredHeight: Theme.cardHeight * 2

                            AppButton {
                                text: qsTr("Add a user")
                                variant: "accent"
                            }
                        }
                    }
                    Item {
                        Layout.preferredWidth: Theme.cardMinWidth / 2 + Theme.space6
                        Layout.preferredHeight: Theme.cardHeight
                        Layout.alignment: Qt.AlignTop

                        Rectangle {
                            id: shadowed

                            anchors.centerIn: parent
                            width: Theme.cardMinWidth / 2
                            height: Theme.avatarSize * 2
                            radius: Theme.radiusLarge
                            color: Theme.surfaceOverlay
                            border.width: Theme.borderWidth
                            border.color: Theme.dividerStrong

                            AppShadow {
                                radius: parent.radius
                            }
                        }
                    }
                }
                AppLabel {
                    id: benchTitle

                    text: qsTr("Bench: instruments and channels")
                    role: "caps"
                    Layout.fillWidth: true
                }
                GridLayout {
                    columns: 3
                    columnSpacing: Theme.gridGap
                    rowSpacing: Theme.gridGap
                    Layout.fillWidth: true

                    AppInstrumentCard {
                        objectName: "benchConnected"
                        name: qsTr("smu1")
                        tag: qsTr("Simulated")
                        description: qsTr("Simulated source meter")
                        address: qsTr("SIM::1")
                        status: "ok"
                        statusText: qsTr("Connected")
                        channels: [qsTr("a"), qsTr("b")]
                        hasMenu: true
                        menuLabel: qsTr("Instrument menu")
                        Layout.fillWidth: true
                    }
                    AppInstrumentCard {
                        name: qsTr("smu2")
                        tag: qsTr("Simulated")
                        description: qsTr("Simulated source meter")
                        address: qsTr("SIM::2")
                        status: "busy"
                        statusText: qsTr("Connecting")
                        hasMenu: true
                        menuLabel: qsTr("Instrument menu")
                        Layout.fillWidth: true
                    }
                    AppInstrumentCard {
                        name: qsTr("smu3")
                        tag: qsTr("Simulated")
                        description: qsTr("Simulated source meter")
                        address: qsTr("SIM::7")
                        status: "bad"
                        statusText: qsTr("Not reachable: nothing answers at SIM::7")
                        actionText: qsTr("Try again")
                        hasMenu: true
                        menuLabel: qsTr("Instrument menu")
                        Layout.fillWidth: true
                    }
                    AppInstrumentCard {
                        name: qsTr("keithley")
                        description: qsTr("Source meter")
                        address: qsTr("GPIB0::24")
                        status: "idle"
                        statusText: qsTr("Not connected")
                        hasMenu: true
                        menuLabel: qsTr("Instrument menu")
                        Layout.fillWidth: true
                    }
                }
                RowLayout {
                    spacing: Theme.gridGap
                    Layout.fillWidth: true

                    AppChannelCard {
                        objectName: "benchGate"
                        title: qsTr("gate")
                        subtitle: qsTr("Source meter · Transfer curve")
                        tag: qsTr("Limits set")
                        tagTone: "success"
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        Layout.alignment: Qt.AlignTop

                        AppComboBox {
                            currentValue: 0
                            model: [{ value: 0, text: qsTr("smu1 · channel a") },
                                    { value: 1, text: qsTr("smu1 · channel b") }]
                            Layout.fillWidth: true
                        }
                        RowLayout {
                            spacing: Theme.space3
                            Layout.fillWidth: true

                            AppNumberField {
                                label: qsTr("Maximum voltage")
                                text: qsTr("25")
                                unit: qsTr("V")
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                            }
                            AppNumberField {
                                label: qsTr("Largest jump")
                                text: qsTr("1")
                                unit: qsTr("V")
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                            }
                            AppNumberField {
                                label: qsTr("Delay between steps")
                                text: qsTr("0.01")
                                unit: qsTr("s")
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                            }
                        }
                        Rectangle {
                            color: Theme.divider
                            Layout.fillWidth: true
                            Layout.preferredHeight: Theme.borderWidth
                        }
                        RowLayout {
                            spacing: Theme.space2
                            Layout.fillWidth: true
                            Layout.topMargin: Theme.space1

                            ColumnLayout {
                                spacing: Theme.space1 / 2
                                Layout.fillWidth: true

                                RowLayout {
                                    spacing: Theme.space4

                                    AppReading {
                                        value: qsTr("0.000")
                                        unit: qsTr("V")
                                    }
                                    AppReading {
                                        value: qsTr("1.24")
                                        unit: qsTr("pA")
                                    }
                                }
                                AppStateDot {
                                    status: "ok"
                                    quiet: true
                                    text: qsTr("live · 13:02:14")
                                }
                            }
                            AppNumberField {
                                compact: true
                                text: qsTr("2")
                                placeholderText: qsTr("Set to")
                                unit: qsTr("V")
                                Layout.alignment: Qt.AlignVCenter
                            }
                            AppButton {
                                text: qsTr("Set")
                                Layout.alignment: Qt.AlignVCenter
                            }
                        }
                    }
                    AppChannelCard {
                        objectName: "benchDrain"
                        title: qsTr("drain")
                        subtitle: qsTr("Source meter · Transfer curve")
                        tag: qsTr("No limits")
                        tagTone: "warning"
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        Layout.alignment: Qt.AlignTop

                        AppComboBox {
                            currentValue: 0
                            model: [{ value: 0, text: qsTr("smu2 · channel a") },
                                    { value: 1, text: qsTr("smu2 · channel b") }]
                            Layout.fillWidth: true
                        }
                        RowLayout {
                            spacing: Theme.space3
                            Layout.fillWidth: true

                            AppNumberField {
                                label: qsTr("Maximum voltage")
                                placeholderText: qsTr("–")
                                unit: qsTr("V")
                                warn: true
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                            }
                            AppNumberField {
                                label: qsTr("Largest jump")
                                placeholderText: qsTr("–")
                                unit: qsTr("V")
                                warn: true
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                            }
                            AppNumberField {
                                label: qsTr("Delay between steps")
                                placeholderText: qsTr("–")
                                unit: qsTr("s")
                                errorText: qsTr("A number, please.")
                                text: qsTr("x")
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                            }
                        }
                        AppButton {
                            text: qsTr("Work without limits…")
                            tone: "warning"
                            small: true
                            iconName: "triangle-alert"
                        }
                        Rectangle {
                            color: Theme.divider
                            Layout.fillWidth: true
                            Layout.preferredHeight: Theme.borderWidth
                        }
                        RowLayout {
                            spacing: Theme.space2
                            Layout.fillWidth: true
                            Layout.topMargin: Theme.space1

                            ColumnLayout {
                                spacing: Theme.space1 / 2
                                Layout.fillWidth: true

                                RowLayout {
                                    spacing: Theme.space4

                                    AppReading {
                                        value: qsTr("–")
                                        muted: true
                                    }
                                    AppReading {
                                        value: qsTr("–")
                                        muted: true
                                    }
                                }
                                AppStateDot {
                                    status: "idle"
                                    quiet: true
                                    text: qsTr("not connected")
                                }
                            }
                            AppNumberField {
                                compact: true
                                enabled: false
                                placeholderText: qsTr("Set to")
                                unit: qsTr("V")
                                Layout.alignment: Qt.AlignVCenter
                            }
                            AppButton {
                                text: qsTr("Set")
                                enabled: false
                                Layout.alignment: Qt.AlignVCenter
                            }
                        }
                    }
                }
                AppLabel {
                    text: qsTr("Older parts")
                    role: "caps"
                    Layout.fillWidth: true
                }
                RowLayout {
                    spacing: Theme.space4
                    Layout.fillWidth: true

                    AppComboBox {
                        label: qsTr("Language")
                        currentValue: 1
                        model: [{ value: 1, text: qsTr("English") }, { value: 2, text: qsTr("Italiano") }]
                        Layout.fillWidth: true
                    }
                }
                AppLabel {
                    id: plotTitle

                    text: qsTr("Plot")
                    role: "caps"
                    Layout.fillWidth: true
                }
                PlotFeed {
                    id: runningFeed

                    xName: qsTr("Vg")
                    xUnit: "V"
                    yName: qsTr("Ids")
                    yUnit: "A"
                    Component.onCompleted: {
                        const c = root.transfer(47)
                        append(c.xs, c.ys)
                        flush()
                        runningPlot.pinned = true  // the reading of the newest point, as the picture of a run shows
                        runningPlot.show(46)
                    }
                }
                PlotFeed {
                    id: doneFeed

                    xName: qsTr("Vg")
                    xUnit: "V"
                    yName: qsTr("Ids")
                    yUnit: "A"
                    Component.onCompleted: {
                        const c = root.transfer(81)
                        append(c.xs, c.ys)
                        flush()
                    }
                }
                PlotFeed {
                    id: logFeed

                    xName: qsTr("Vg")
                    xUnit: "V"
                    yName: qsTr("Ids")
                    yUnit: "A"
                    logY: true
                    Component.onCompleted: {
                        const c = root.transfer(81)
                        append(c.xs, c.ys)
                        flush()
                    }
                }
                PlotFeed {
                    id: emptyFeed

                    xName: qsTr("Vg")
                    xUnit: "V"
                    yName: qsTr("Ids")
                    yUnit: "A"
                }
                RowLayout {
                    spacing: Theme.gridGap
                    Layout.fillWidth: true

                    SampleCard {
                        AppProgress {
                            leftText: qsTr("47 of 81 points")
                            middleText: qsTr("00:38 elapsed")
                            rightText: qsTr("about 00:26 left")
                            value: 47 / 81
                            Layout.fillWidth: true
                        }
                        AppPlot {
                            id: runningPlot

                            objectName: "galleryRunningPlot"
                            feed: runningFeed
                            emptyText: qsTr("The plot appears when the run starts")
                            Layout.fillWidth: true
                            Layout.preferredHeight: Theme.cardHeight * 2
                        }
                    }
                    SampleCard {
                        AppResultLine {
                            tone: "done"
                            text: qsTr("Done")
                            detail: qsTr("81 points · 01:04 · safe")
                            Layout.fillWidth: true
                        }
                        AppPlot {
                            feed: doneFeed
                            emptyText: qsTr("The plot appears when the run starts")
                            Layout.fillWidth: true
                            Layout.preferredHeight: Theme.cardHeight * 2
                        }
                    }
                }
                RowLayout {
                    spacing: Theme.gridGap
                    Layout.fillWidth: true

                    SampleCard {
                        AppProgress {
                            leftText: qsTr("81 points")
                            value: -1
                            Layout.fillWidth: true
                        }
                        AppPlot {
                            feed: logFeed
                            emptyText: qsTr("The plot appears when the run starts")
                            Layout.fillWidth: true
                            Layout.preferredHeight: Theme.cardHeight * 2
                        }
                    }
                    SampleCard {
                        AppPlot {
                            feed: emptyFeed
                            emptyText: qsTr("The plot appears when the run starts")
                            Layout.fillWidth: true
                            Layout.preferredHeight: Theme.cardHeight * 2
                        }
                    }
                }
                AppLabel {
                    id: runTitle

                    text: qsTr("Run: banner, results, log, runs and queue")
                    role: "caps"
                    Layout.fillWidth: true
                }
                AppBanner {
                    text: qsTr("NOT safe · smu1 did not answer while gate was at 3.000 V. Check the instrument.")
                    actionLabel: qsTr("All outputs 0 V")
                    Layout.fillWidth: true
                }
                RowLayout {
                    spacing: Theme.gridGap
                    Layout.fillWidth: true

                    SampleCard {
                        AppResultLine {
                            tone: "done"
                            text: qsTr("Done")
                            detail: qsTr("81 points · 01:04 · safe · Exported: CSV, PNG")
                            actionsBelow: true
                            Layout.fillWidth: true

                            AppButton {
                                text: qsTr("Export…")
                                iconName: "external-link"
                                small: true
                            }
                            AppButton {
                                text: qsTr("Show in the file manager")
                                iconName: "folder"
                                small: true
                            }
                            AppButton {
                                text: qsTr("Open in Runs")
                                small: true
                            }
                        }
                        AppResultLine {
                            tone: "stopped"
                            text: qsTr("Stopped")
                            detail: qsTr("47 points kept · outputs at zero, safe")
                            Layout.fillWidth: true
                        }
                        AppResultLine {
                            tone: "failed"
                            text: qsTr("Failed: smu1 stopped answering")
                            Layout.fillWidth: true

                            AppButton {
                                text: qsTr("Details")
                                small: true
                            }
                            AppButton {
                                text: qsTr("Copy details")
                                small: true
                            }
                        }
                        AppResultLine {
                            tone: "notsafe"
                            text: qsTr("NOT safe")
                            detail: qsTr("smu1 did not answer while gate was at 3.000 V")
                            Layout.fillWidth: true
                        }
                    }
                    SampleCard {
                        ListModel {
                            id: logLines

                            Component.onCompleted: {
                                append({ time: "14:02:50", level: "info", source: "", text: qsTr("Point 46 of 81 · Vg 2.5 V · Ids 6.2 µA") })
                                append({ time: "14:02:51", level: "info", source: "", text: qsTr("Point 47 of 81 · Vg 3.0 V · Ids 6.0 µA") })
                                append({ time: "14:02:51", level: "info", source: "", text: qsTr("State: running") })
                                append({ time: "14:02:52", level: "warning", source: "smu1", text: qsTr("slow answer, trying again") })
                                append({ time: "14:02:52", level: "error", source: "smu1", text: qsTr("no answer after 3 tries (set gate to 3.000 V)") })
                                logView.model = logLines
                            }
                        }
                        AppLogView {
                            id: logView

                            Layout.fillWidth: true
                            Layout.preferredHeight: Theme.cardHeight * 1.5
                        }
                        AppSwitch {
                            label: qsTr("Auto-save")
                            checked: true
                        }
                        AppSwitch {
                            label: qsTr("Hold after this run")
                        }
                        AppTextArea {
                            label: qsTr("Notes")
                            optionalText: qsTr("optional")
                            placeholderText: qsTr("What is special about this run")
                            Layout.fillWidth: true
                        }
                    }
                }
                SampleCard {
                    Layout.preferredWidth: -1

                    AppRunRow {
                        when: "2026-11-29 14:02"
                        experiment: qsTr("Transfer curve")
                        runName: qsTr("S12")
                        sample: qsTr("A-07")
                        parameters: qsTr("vds=0.1V")
                        points: "81"
                        duration: "01:04"
                        ending: "done"
                        endingText: qsTr("Done")
                        tags: [{ text: qsTr("Simulated"), tone: "neutral" }]
                    }
                    AppRunRow {
                        selected: true
                        when: "2026-11-29 13:41"
                        experiment: qsTr("Transfer curve")
                        runName: qsTr("S11")
                        sample: qsTr("A-07")
                        parameters: qsTr("vds=0.1V")
                        points: "47"
                        duration: "00:38"
                        ending: "stopped"
                        endingText: qsTr("Stopped")
                        tags: [{ text: qsTr("Simulated"), tone: "neutral" }]
                    }
                    AppRunRow {
                        when: "2026-11-29 11:20"
                        experiment: qsTr("Transfer curve")
                        runName: qsTr("S10")
                        sample: qsTr("A-06")
                        parameters: qsTr("vds=0.1V")
                        points: "23"
                        duration: "00:19"
                        ending: "failed"
                        endingText: qsTr("Failed")
                        tags: [{ text: qsTr("Simulated"), tone: "neutral" }]
                    }
                    AppRunRow {
                        when: "2026-11-28 15:12"
                        experiment: qsTr("Transfer curve")
                        runName: qsTr("S07")
                        sample: qsTr("A-05")
                        parameters: qsTr("vds=0.05V")
                        points: "36"
                        duration: "00:29"
                        ending: "interrupted"
                        endingText: qsTr("Interrupted")
                    }
                    AppRunRow {
                        when: "2026-11-27 10:15"
                        experiment: qsTr("Transfer curve")
                        runName: qsTr("S05")
                        sample: qsTr("A-05")
                        parameters: qsTr("vds=0.1V")
                        points: "12"
                        duration: "00:10"
                        ending: "notsafe"
                        endingText: qsTr("NOT safe")
                        tags: [{ text: qsTr("Simulated"), tone: "neutral" },
                               { text: qsTr("No limits"), tone: "warning" }]
                    }
                }
                SampleCard {
                    Layout.preferredWidth: -1
                    Layout.maximumWidth: Theme.cardMinWidth * 1.5

                    AppQueueRow {
                        position: 1
                        experiment: qsTr("Transfer curve")
                        parameters: qsTr("vds = 0.2 V")
                        tagText: qsTr("next")
                    }
                    AppQueueRow {
                        id: focusedQueueRow

                        position: 2
                        experiment: qsTr("Transfer curve")
                        parameters: qsTr("vds = 0.5 V")
                        Component.onCompleted: forceActiveFocus(Qt.TabFocusReason)
                    }
                    AppQueueRow {
                        position: 3
                        experiment: qsTr("Transfer curve")
                        parameters: qsTr("vds = 1 V")
                    }
                }
            }
        }
    }

    Binding {
        target: flick
        property: "contentY"
        value: {
            const title = root.showPart === "plot" ? plotTitle : root.showPart === "run" ? runTitle : benchTitle
            return Math.max(0, Math.min(loose.y + title.y - Theme.space4, flick.contentHeight - flick.height))
        }
        when: root.showPart !== ""
    }

    // The picture of a card's menu waits until the second card has its place.
    Timer {
        interval: 1
        repeat: true
        running: root.openDialog === "menu" && !cardMenu.opened
        onTriggered: {
            const card = frameGrid.cardAt(1)
            if (card && card.width > 0 && card.mapToItem(root, 0, 0).x > 0)
                cardMenu.openAt(card, Qt.point(card.width - Theme.menuWidth, card.height - Theme.space5))
        }
    }
    AppDialog {
        id: plainDialog

        anchors.centerIn: root.side ? null : parent
        x: Theme.space6
        y: Theme.space7 * 2
        title: qsTr("New project")
        buttons: [
            AppButton {
                text: qsTr("Cancel")
                onClicked: plainDialog.close()
            },
            AppButton {
                text: qsTr("Create")
                variant: "accent"
                onClicked: plainDialog.close()
            }
        ]

        AppTextField {
            label: qsTr("Name")
            placeholderText: qsTr("Type a name")
            Layout.fillWidth: true
        }
    }
    AppConfirmDialog {
        id: confirmDialog

        anchors.centerIn: root.side ? null : parent
        x: root.width - width - Theme.space6
        y: Theme.space7 * 3
        title: qsTr("Remove project?")
        message: qsTr("It holds 12 runs. The folder goes to the trash.")
        confirmText: qsTr("Move to trash")
        cancelText: qsTr("Cancel")
        danger: true
    }
    AppConfirmDialog {
        id: limitsDialog

        anchors.centerIn: null
        x: Theme.space6
        y: Theme.space7 * 2 + Theme.cardHeight * 2 + Theme.space6
        title: qsTr("Work without limits?")
        message: qsTr("NanoApp will send gate whatever voltage an experiment asks, in one jump.")
        confirmText: qsTr("Confirm (10)")
        confirmWidthText: qsTr("Confirm (10)")
        cancelText: qsTr("Cancel")
        alternateText: qsTr("Set limits")
        confirmEnabled: false
        danger: true
    }
    AppMenu {
        id: cardMenu

        items: [
            { id: "open", text: qsTr("Open"), keys: ["↵"], iconName: "folder-open" },  // lint-ok: the id of a menu entry, not shown
            { id: "inside", text: qsTr("New project inside"), iconName: "folder-plus" },  // lint-ok: the id of a menu entry, not shown
            { id: "show", text: qsTr("Show in file manager"), iconName: "external-link" },  // lint-ok: the id of a menu entry, not shown
            { separator: true },
            { id: "trash", text: qsTr("Move to trash"), keys: ["Del"], danger: true, iconName: "trash-2" },  // lint-ok: the id of a menu entry, not shown
            { note: true, text: qsTr("Goes to the system trash. Nothing is deleted.") }
        ]
    }
    AppFinder {
        id: finder

        placeholderText: qsTr("Find a user, a project or a command")
        emptyText: qsTr("Nothing found")
        results: [
            { kind: "project", title: qsTr("Transfer curves"), subtitle: qsTr("Anna Rossi, Graphene FETs"), trailing: qsTr("project"), iconName: "folder" },
            { kind: "project", title: qsTr("Transport, cold"), subtitle: qsTr("Bruno Verdi"), trailing: qsTr("project"), iconName: "folder" },
            { kind: "user", title: qsTr("Anna Rossi"), subtitle: qsTr("14 runs"), trailing: qsTr("user"), initials: qsTr("AR") },
            { kind: "command", title: qsTr("Move Transfer curves to the trash"), trailing: qsTr("command"), iconName: "trash-2" }
        ]
        hints: [
            { keys: ["↑", "↓"], label: qsTr("choose") },
            { keys: ["↵"], label: qsTr("go") },
            { keys: ["Esc"], label: qsTr("close") }
        ]
    }
}
