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
    property string refusedCode
    property string driver
    // The driver box's list is open.
    readonly property bool choosing: driverChoice.field.popup.visible
    // Handles for a test: the found rows, the searched lines, and each part of the form.
    readonly property Item found: foundList
    readonly property Item searched: searchedList
    readonly property alias searchingLine: searchingLine
    readonly property alias searchAgain: searchAgain
    readonly property alias driverChoice: driverChoice
    readonly property alias driverNeeds: driverNeeds
    readonly property alias addressField: addressField
    readonly property alias instrumentName: nameField
    readonly property alias otherLine: addOtherError
    readonly property alias cancelButton: addCancel
    readonly property alias addButton: addConfirm
    property bool nameEdited: false
    // The name of the instrument that was added: the screen puts the focus on its card.
    signal added(string name)

    // The rows found, kept in step with `Bench.found` by identity (driver and address): a row that stays is
    // the same item, so a search that finds more never takes the focus from the row that has it.
    function foundKey(item) {
        return item.driver + "\n" + item.address
    }

    function syncFound() {
        const found = Bench.found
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
    readonly property var chosen: Bench.drivers.find(item => item.driver === driver)
    readonly property var choosable: Bench.drivers.filter(item => item.problem === "")
    readonly property var nameCodes: ["empty-name", "bad-name", "exists"]  // lint-ok: refusal codes, not shown
    readonly property string nameError: nameCodes.includes(refusedCode)
        ? Messages.bench(refusedCode, nameField.text) : ""
    readonly property string addressError: refusedCode === "empty-address" ? Messages.bench(refusedCode, "")
        : refusedCode === "address-in-use" ? Messages.bench(refusedCode, refusedDetail) : ""
    readonly property string driverError: refusedCode === "unknown-driver" ? Messages.bench(refusedCode, "") : ""
    readonly property string otherError: refusedCode !== "" && nameError === "" && addressError === "" && driverError === ""
        ? Messages.bench(refusedCode, refusedDetail) : ""
    property string refusedDetail

    function refuse(code, detail) {
        refusedCode = code
        refusedDetail = detail
    }

    function suggest() {
        if (!nameEdited)
            nameField.text = Bench.suggestName(driver)
    }

    function pick(item) {
        driver = item.driver
        addressField.text = item.address
        suggest()
        refusedCode = ""
    }

    function submit() {
        refusedCode = ""
        const name = nameField.text.trim()
        Bench.addInstrument(name, driver, addressField.text.trim())
        if (refusedCode === "") {
            root.close()
            root.added(name)
        }
    }

    ListModel {
        id: foundModel
        dynamicRoles: true
    }
    Connections {
        target: Bench
        function onFoundChanged() { root.syncFound() }
    }

    title: qsTr("Add instrument")
    width: parent ? Math.min(Theme.finderWidth + Theme.space7, parent.width - Theme.space6 * 2) : Theme.finderWidth
    initialFocus: Bench.found.length > 0 ? foundList.itemAt(0) : addressField.field

    Component.onCompleted: syncFound()
    onAboutToShow: {
        syncFound()
        refusedCode = ""
        nameEdited = false
        addressField.text = ""
        driver = root.choosable.length > 0 ? root.choosable[0].driver : ""
        nameField.text = Bench.suggestName(driver)
        Bench.search()
    }
    onClosed: Bench.cancelSearch()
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
                    readonly property bool chosen: root.driver === modelData.driver && addressField.text === modelData.address

                    objectName: "foundRow"
                    enabled: !modelData.known
                    implicitHeight: Theme.navRowHeight
                    padding: Theme.space3
                    Layout.fillWidth: true
                    accessibleTitle: modelData.address
                    Accessible.description: [BenchWords.found(modelData), modelData.known ? qsTr("already here") : ""].filter(s => s !== "").join(", ")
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
                                text: BenchWords.found(row.modelData)
                                role: "detail"
                                color: row.enabled ? Theme.textMuted : Theme.textDisabled
                                Layout.fillWidth: true
                            }
                        }
                        AppTag {
                            objectName: "foundTag"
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
        objectName: "searchingLine"
        visible: Bench.searching
        quiet: true
        status: "busy"
        text: qsTr("Searching…")
        Layout.fillWidth: true
    }
    Repeater {
        id: searchedList
        model: Bench.searching ? [] : Bench.searched.filter(item => item.outcome !== "found")

        AppLabel {
            required property var modelData

            objectName: "searchedLine"
            text: BenchWords.searched(modelData)
            role: "detail"
            color: Theme.textMuted
            wrap: true
            Layout.fillWidth: true
        }
    }
    AppButton {
        id: searchAgain
        objectName: "searchAgain"
        text: qsTr("Search again")
        small: true
        enabled: !Bench.searching
        Layout.fillWidth: false
        onClicked: Bench.search()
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
            model: Bench.drivers.map(item => {
                const name = item.simulated ? qsTr("%1 · Simulated").arg(item.name) : item.name
                return { value: item.driver, text: item.problem !== "" ? qsTr("%1 · %2").arg(name).arg(SettingsWords.problemText(item)) : name }
            })
            currentValue: root.driver
            Accessible.name: qsTr("Model")
            onActivated: value => {
                if (Bench.drivers.find(item => item.driver === value)?.problem === "") {
                    if (root.refusedCode === "address-in-use")
                        root.refusedCode = ""
                    root.driver = value
                    root.suggest()
                }
            }
        }
        AppLabel {
            id: driverNeeds
            objectName: "driverNeeds"
            visible: text !== ""
            text: root.chosen ? BenchWords.needsText(root.chosen.needs) : ""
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
        placeholderText: BenchWords.addressExample
        errorText: root.addressError
        Layout.fillWidth: true
        onAccepted: root.submit()
        onTextChanged: if (root.refusedCode === "empty-address" || root.refusedCode === "address-in-use") root.refusedCode = ""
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
        onTextChanged: if (root.nameCodes.includes(root.refusedCode)) root.refusedCode = ""
        field.onTextEdited: root.nameEdited = true
    }
    AppLabel {
        id: addOtherError
        objectName: "addOtherError"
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
