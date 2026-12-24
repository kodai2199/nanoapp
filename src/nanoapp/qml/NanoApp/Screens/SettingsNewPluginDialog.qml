pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// "New plugin…": an example and a name; the app makes the folder. The name's problem is said as it is
// typed (nothing on an empty field), a failure in the dialog, which keeps the name and the choice.
AppFormDialog {
    id: root

    readonly property string typed: name.text.trim()
    // Why the name cannot be used, as the bridge says it ({} for none, and for an empty field).
    readonly property var nameProblem: root.typed === "" ? ({}) : Plugins.nameProblem(name.text)
    // What the last `create` was refused for ({} for none).
    property var failure: ({})
    // A name's own codes: said under the field, the others under the buttons' line.
    readonly property bool failedName: ["name-no-letter", "name-reserved", "name-taken", "folder-exists"].indexOf(root.failure.code) >= 0 // lint-ok: codes, not shown

    // The plugin was made, in the folder `path`, from the example of this kind.
    signal created(string path, string name, bool driver)

    function edited(): void {
        root.failure = ({})
    }

    onSubmitted: {
        if (Plugins.creating)
            return
        root.failure = ({})
        Plugins.create(Plugins.examples[examples.current].id, name.text)
    }

    objectName: "newPluginDialog"
    title: qsTr("New plugin")
    ready: root.typed !== "" && root.nameProblem.code === undefined && !Plugins.creating
    error: root.failedName ? "" : Messages.said(root.failure)
    errorName: "newPluginError"
    cancelText: qsTr("Cancel")
    cancelName: "newPluginCancel"
    submitText: Plugins.creating ? qsTr("Creating…") : qsTr("Create")
    submitName: "newPluginCreate"
    initialFocus: name.field
    cancelButton.enabled: !Plugins.creating
    closePolicy: Plugins.creating ? Popup.NoAutoClose : Popup.CloseOnEscape
    onAboutToShow: {
        name.text = ""
        examples.current = 0
        root.failure = ({})
    }

    Connections {
        target: Plugins
        enabled: root.opened

        function onDone(action: string, detail: string): void {
            if (action !== "create")
                return
            const made = root.typed
            const driver = Plugins.examples[examples.current].kind === "driver" // lint-ok: a code, not shown
            root.close()
            root.created(detail, made, driver)
        }

        function onRefusedProblem(action: string, problem: var): void {
            if (action !== "create")
                return
            root.failure = problem
            name.field.forceActiveFocus(Qt.TabFocusReason)
        }
    }

    AppLabel {
        text: qsTr("Start from an example. It works as it is; then change it.")
        role: "detail"
        wrap: true
        Layout.fillWidth: true
    }

    AppChoiceList {
        id: examples
        objectName: "newPluginExamples"
        items: Plugins.examples
        maxRows: 12
        rowName: "newPluginExample"
        nameOf: entry => root.exampleTitle(entry) + ". " + root.sentence(entry)
        Accessible.name: qsTr("Example")
        Layout.fillWidth: true
        onChosen: root.edited()
        onActivated: root.submit()

        rowContent: Component {
            Rectangle {
                id: line

                property var entry
                property int index
                property bool picked

                implicitHeight: words.implicitHeight + Theme.space2 * 2
                radius: Theme.radiusMedium
                color: line.picked ? Theme.surfaceSelected : Theme.clear
                border.width: line.picked && examples.visualFocus ? Theme.focusWidth : Theme.borderWidth
                border.color: line.picked ? Theme.accent : Theme.divider

                ColumnLayout {
                    id: words
                    anchors.fill: parent
                    anchors.margins: Theme.space2
                    spacing: 0

                    AppLabel {
                        text: root.exampleTitle(line.entry)
                        role: "name"
                        wrap: true
                        Layout.fillWidth: true
                    }
                    AppLabel {
                        text: root.sentence(line.entry)
                        role: "detail"
                        wrap: true
                        Layout.fillWidth: true
                    }
                }
            }
        }
    }

    AppTextField {
        id: name
        objectName: "newPluginName"
        field.objectName: "newPluginNameInput"
        label: qsTr("Name")
        errorText: root.failedName ? Messages.said(root.failure) : Messages.said(root.nameProblem)
        Layout.fillWidth: true
        onTextChanged: root.edited()
        // the example changes without leaving the name
        field.Keys.onUpPressed: examples.previous()
        field.Keys.onDownPressed: examples.next()
    }

    AppLabel {
        objectName: "newPluginFolder"
        readonly property string folder: Plugins.folderFor(name.text)
        visible: folder !== "" && root.nameProblem.code === undefined
        text: qsTr("Folder: %1").arg(folder)
        role: "detail"
        wrapMode: Text.WrapAnywhere
        Layout.fillWidth: true
    }

    function exampleTitle(entry: var): string {
        if (!entry)
            return ""
        const kind = entry.kind === "driver" ? qsTr("instrument driver") // lint-ok: a code, not shown
            : entry.kind === "analysis" ? qsTr("analysis") : qsTr("experiment") // lint-ok: a code, not shown
        return entry.name + " · " + kind
    }

    function sentence(entry: var): string {
        return entry ? entry.sentence[Language.language] ?? entry.sentence.en : ""
    }
}
