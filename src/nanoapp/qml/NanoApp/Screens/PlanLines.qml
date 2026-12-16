pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Theme

// The lines of one heading of a form plan (`Run.formLayout`, `Run.picksLayout`): each item in its cells, the
// inputs of a line on one baseline, each line `gap` under the one before. Every member gets a `delegate` made
// once (a field keeps its focus when the choice beside it shows or hides others); one the plan leaves out
// stays where it is, hidden by its own `visible`. `drawing`, when the plan has one, goes in its free cell.
Item {
    id: root

    // `{cells, lines: [{gap, items: [{name, cell, span}]}], drawing: {line, cell} | null}`
    property var plan: ({ cells: 0, lines: [], drawing: null })
    // `{name, ...}` each: what the delegates are made for
    property var members: []
    // an Item, made with `required property var modelData` (one of `members`); `inputBottom`, when it has one, is
    // the foot of its input in it (what a line keeps level), else its height
    property Component delegate
    property Component drawing
    readonly property alias fields: fields
    // the drawing made, or null
    readonly property Item drawn: drawingLoader.item as Item
    // what was made, by name ("" for the drawing)
    property var made: ({})
    readonly property real cell: Theme.cellWidth + Theme.space3
    // where each name goes ({x, y, width}) and how tall it all is
    readonly property var laid: {
        const lines = Array.from(root.plan.lines, line => ({ gap: line.gap, items: Array.from(line.items) }))
        const at = root.plan.drawing
        if (at && at.line < lines.length)
            lines[at.line] = { gap: lines[at.line].gap, items: [...lines[at.line].items, { name: "", cell: at.cell, span: 1 }] }
        else if (at)
            lines.push({ gap: Theme.space3, items: [{ name: "", cell: 0, span: 1 }] })
        const spots = {}
        let top = 0
        for (const line of lines) {
            const made = line.items.filter(i => root.made[i.name] !== undefined)
            const foot = i => root.made[i.name].inputBottom ?? root.made[i.name].height
            const above = Math.max(0, ...made.map(foot))
            for (const i of made)
                spots[i.name] = { x: i.cell * root.cell, y: top + line.gap + above - foot(i), width: i.span * root.cell - Theme.space3 }
            top += line.gap + above + Math.max(0, ...made.map(i => root.made[i.name].height - foot(i)))
        }
        return { spots: spots, height: top }
    }

    implicitWidth: Math.max(0, root.plan.cells * root.cell - Theme.space3)
    implicitHeight: root.laid.height
    width: implicitWidth
    height: implicitHeight

    Repeater {
        id: fields
        model: root.members
        delegate: root.delegate
        onItemAdded: (index, item) => {
            const name = root.members[index].name
            item.x = Qt.binding(() => root.laid.spots[name]?.x ?? 0)
            item.y = Qt.binding(() => root.laid.spots[name]?.y ?? 0)
            item.width = Qt.binding(() => root.laid.spots[name]?.width ?? 0)
            root.made = Object.assign({}, root.made, { [name]: item })
        }
        onItemRemoved: (index, item) => root.made = Object.keys(root.made).filter(name => root.made[name] !== item).reduce((kept, name) => Object.assign(kept, { [name]: root.made[name] }), {})
    }
    Loader {
        id: drawingLoader
        active: !!root.plan.drawing && root.drawing !== null
        visible: active
        sourceComponent: root.drawing
        x: root.laid.spots[""]?.x ?? 0
        y: root.laid.spots[""]?.y ?? 0
        onLoaded: root.made = Object.assign({}, root.made, { "": drawingLoader })
    }
}
