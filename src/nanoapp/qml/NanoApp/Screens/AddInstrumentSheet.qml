pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// Add an instrument: what the drivers found, or a driver and an address by hand, and a name. The bridge
// decides; a refusal shows under the field it concerns and the sheet stays.
AppDialog {
    id: root
    objectName: "addInstrumentSheet"

    // The refusal of the last Add, as a code (empty when it went through).
    property var refused: ({})
    property string driver
    // The driver box's list is open.
    readonly property bool choosing: driverChoice.field.popup.visible
    // Drivers that could not search (not "nothing found", not "not searched").
    readonly property int failedCount: Instruments.searching ? 0
        : Instruments.searched.filter(item => InstrumentsWords.searchKind(item) === "failed").length
    // Handles for a test: the found rows, the lines under them, the details dialog, and each part of the form.
    readonly property Item found: foundList
    readonly property alias noneFound: noneFound
    readonly property alias failedLine: failedLine
    readonly property alias searchDetails: searchDetails
    readonly property alias details: details
    readonly property alias searchingLine: searchingLine
    readonly property alias searchAgain: searchAgain
    readonly property alias driverChoice: driverChoice
    readonly property alias driverNeeds: driverNeeds
    readonly property alias addressField: addressField
    readonly property alias instrumentName: nameField
    readonly property alias cancelButton: addCancel
    readonly property alias addButton: addConfirm
    property bool nameEdited: false
    // The name of the instrument that was added: the screen puts the focus on its card.
    signal added(string name)

    // The rows found, kept in step with `Instruments.found` by identity (driver and address): a row that stays is
    // the same item, so a search that finds more never takes the focus from the row that has it.
    function foundKey(item) {
        return item.driver + "\n" + item.address
    }

    function syncFound() {
        const found = Instruments.found
        const keys = found.map(item => root.foundKey(item))
        const wasEmpty = foundModel.count === 0
        for (let i = foundModel.count - 1; i >= 0; i--) {
            if (!keys.includes(root.foundKey(foundModel.get(i).entry)))
                foundModel.remove(i)
        }
        for (let i = 0; i < found.length; i++) {
            let at = -1
            for (let j = i; j < foundModel.count && at < 0; j++) {
                if (root.foundKey(foundModel.get(j).entry) === keys[i])
                    at = j
            }
            if (at < 0)
                foundModel.insert(i, { entry: found[i] })
            else if (at !== i)
                foundModel.move(at, i, 1)
            else
                foundModel.set(i, { entry: found[i] })
        }
        // First focus only when the first row appears, and only if nothing was typed or chosen yet.
        if (wasEmpty && foundModel.count > 0 && root.opened && addressField.field.activeFocus && addressField.text === "")
            Qt.callLater(() => foundList.itemAt(0)?.forceActiveFocus(Qt.TabFocusReason))
    }

    // The driver chosen: the sheet says what it needs, in the plugin's own words.
    readonly property var chosen: Instruments.drivers.find(item => item.driver === driver)
    readonly property var choosable: Instruments.drivers.filter(item => !Messages.has(item.problem))
    readonly property var nameCodes: ["empty-name", "bad-name", "exists"]  // lint-ok: refusal codes, not shown
    readonly property string nameError: nameCodes.includes(refused.code) ? Messages.said(refused) : ""
    readonly property string addressError: ["empty-address", "address-in-use"].includes(refused.code) ? Messages.said(refused) : "" // lint-ok: refusal codes, not shown
    readonly property string driverError: refused.code === "unknown-driver" ? Messages.said(refused) : ""
    readonly property string otherError: Messages.has(refused) && nameError === "" && addressError === "" && driverError === ""
        ? Messages.said(refused) : ""

    function refuse(problem) {
        refused = problem
    }

    function suggest() {
        if (!nameEdited)
            nameField.text = Instruments.suggestName(driver)
    }

    function pick(item) {
        driver = item.driver
        addressField.text = item.address
        suggest()
        refused = ({})
    }

    function submit() {
        refused = ({})
        const name = nameField.text.trim()
        Instruments.addInstrument(name, driver, addressField.text.trim())
        if (!Messages.has(refused)) {
            root.close()
            root.added(name)
        }
    }

    ListModel {
        id: foundModel
        dynamicRoles: true
    }
    Connections {
        target: Instruments
        function onFoundChanged() { root.syncFound() }
    }

    title: qsTr("Add instrument")
    width: parent ? Math.min(Theme.finderWidth + Theme.space7, parent.width - Theme.space6 * 2) : Theme.finderWidth
    initialFocus: Instruments.found.length > 0 ? foundList.itemAt(0) : addressField.field

    Component.onCompleted: syncFound()
    onAboutToShow: {
        syncFound()
        refused = ({})
        nameEdited = false
        addressField.text = ""
        driver = root.choosable.length > 0 ? root.choosable[0].driver : ""
        nameField.text = Instruments.suggestName(driver)
        Instruments.search()
    }
    onClosed: Instruments.cancelSearch()
    onChoosableChanged: if (opened && !root.choosable.some(item => item.driver === driver)) {
        driver = root.choosable.length > 0 ? root.choosable[0].driver : ""
        suggest()
    }

    AppLabel {
        text: qsTr("Found")
        role: "caps"
        color: Theme.textMuted
        Layout.fillWidth: true
    }
    AppScroller {
        id: flick
        contentHeight: foundColumn.height
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(foundColumn.height, Theme.space7 * 4)

        ColumnLayout {
            id: foundColumn
            width: flick.width
            spacing: Theme.space1

            Repeater {
                id: foundList
                model: foundModel

                AppRow {
                    id: row

                    required property var model
                    readonly property var modelData: model.entry
                    readonly property alias simulatedTag: foundTag
                    readonly property bool chosen: root.driver === modelData.driver && addressField.text === modelData.address

                    objectName: "foundRow"
                    enabled: !modelData.known
                    implicitHeight: Theme.navRowHeight
                    padding: Theme.space3
                    Layout.fillWidth: true
                    accessibleTitle: modelData.address
                    Accessible.description: [InstrumentsWords.found(modelData), modelData.known ? qsTr("already here") : ""].filter(s => s !== "").join(", ")
                    onClicked: root.pick(modelData)
                    onActivated: root.pick(modelData)

                    background: Rectangle {
                        radius: Theme.radiusMedium
                        color: row.chosen ? Theme.accentSoft : row.hot ? Theme.surfaceHover : Theme.surfaceCard
                        border.width: Theme.borderWidth
                        border.color: row.chosen || row.focusShown ? Theme.accent : Theme.divider

                        SelectionRing {
                            visible: row.chosen
                        }
                    }
                    contentItem: RowLayout {
                        spacing: Theme.space3

                        ColumnLayout {
                            spacing: 0
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0

                            AppLabel {
                                text: row.modelData.address
                                font.weight: Theme.weightMedium
                                color: row.enabled ? Theme.text : Theme.textDisabled
                                Layout.fillWidth: true
                            }
                            AppLabel {
                                text: InstrumentsWords.found(row.modelData)
                                role: "detail"
                                color: row.enabled ? Theme.textMuted : Theme.textDisabled
                                Layout.fillWidth: true
                            }
                        }
                        AppTag {
                            id: foundTag
                            visible: row.modelData.simulated
                            text: qsTr("Simulated")
                            tone: "neutral"
                        }
                        AppLabel {
                            visible: row.modelData.known
                            text: qsTr("already here")
                            role: "detail"
                            color: Theme.textMuted
                        }
                    }
                }
            }
        }
    }
    AppStateDot {
        id: searchingLine
        visible: Instruments.searching
        quiet: true
        status: "busy"
        text: qsTr("Searching…")
        Layout.fillWidth: true
    }
    AppLabel {
        id: noneFound

        visible: !Instruments.searching && foundModel.count === 0
        text: qsTr("No instruments found")
        role: "detail"
        color: Theme.textMuted
        Layout.fillWidth: true
    }

    AppLabel {
        id: failedLine

        visible: root.failedCount > 0
        text: qsTr("%n driver(s) could not search", "", root.failedCount)
        role: "detail"
        color: Theme.warning
        wrap: true
        Layout.fillWidth: true
    }

    RowLayout {
        spacing: Theme.space2
        Layout.fillWidth: true

        AppButton {
            id: searchAgain

            objectName: "searchAgain"
            text: qsTr("Search again")
            small: true
            enabled: !Instruments.searching
            Layout.fillWidth: false
            onClicked: Instruments.search()
        }

        AppButton {
            id: searchDetails

            objectName: "searchDetails"
            text: qsTr("Search details")
            small: true
            enabled: !Instruments.searching && Instruments.searched.length > 0
            Layout.fillWidth: false
            onClicked: details.open()
        }
    }

    SearchDetailsDialog {
        id: details
    }

    Rectangle {
        color: Theme.divider
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.borderWidth
    }
    AppLabel {
        text: qsTr("By address")
        role: "caps"
        color: Theme.textMuted
        Layout.fillWidth: true
    }
    ColumnLayout {
        spacing: Theme.space1
        Layout.fillWidth: true

        AppComboBox {
            id: driverChoice
            objectName: "driverChoice"
            label: qsTr("Model")
            model: Instruments.drivers.map(item => {
                const name = item.simulated ? qsTr("%1 · Simulated").arg(item.name) : item.name
                return { value: item.driver, text: Messages.has(item.problem) ? qsTr("%1 · %2").arg(name).arg(Messages.said(item.problem)) : name }
            })
            currentValue: root.driver
            Accessible.name: qsTr("Model")
            onActivated: value => {
                if (Instruments.drivers.find(item => item.driver === value)?.problem.code === undefined) {
                    if (root.refused.code === "address-in-use")
                        root.refused = ({})
                    root.driver = value
                    root.suggest()
                }
            }
        }
        AppLabel {
            id: driverNeeds
            visible: text !== ""
            text: root.chosen ? InstrumentsWords.needsText(root.chosen.needs) : ""
            role: "small"
            color: Theme.textMuted
            wrap: true
            Layout.fillWidth: true
        }
        AppLabel {
            visible: root.driverError !== ""
            text: root.driverError
            role: "small"
            color: Theme.danger
            Layout.fillWidth: true
        }
    }
    AppTextField {
        id: addressField
        objectName: "addressField"
        field.objectName: "addressInput"
        field.maximumLength: 200
        label: qsTr("Address")
        placeholderText: InstrumentsWords.addressExample
        errorText: root.addressError
        Layout.fillWidth: true
        onAccepted: root.submit()
        onTextChanged: if (root.refused.code === "empty-address" || root.refused.code === "address-in-use") root.refused = ({})
    }
    AppTextField {
        id: nameField
        objectName: "instrumentName"
        field.objectName: "instrumentNameInput"
        field.maximumLength: 40
        label: qsTr("Name")
        errorText: root.nameError
        Layout.fillWidth: true
        onAccepted: root.submit()
        onTextChanged: if (root.nameCodes.includes(root.refused.code)) root.refused = ({})
        field.onTextEdited: root.nameEdited = true
    }
    AppLabel {
        id: addOtherError
        visible: root.otherError !== ""
        text: root.otherError
        role: "small"
        color: Theme.danger
        wrap: true
        Layout.fillWidth: true
    }

    buttons: [
        AppButton {
            id: addCancel
            objectName: "addCancel"
            text: qsTr("Cancel")
            onClicked: root.close()
        },
        AppButton {
            id: addConfirm
            objectName: "addConfirm"
            text: qsTr("Add")
            variant: "accent"
            keys: [KeyLabels.enter]
            onClicked: root.submit()
        }
    ]
}
