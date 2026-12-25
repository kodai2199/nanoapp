pragma Singleton
import QtQml

// The popups that are fading out, each with the item it gives the focus back to (see `FocusReturn`).
QtObject {
    property var list: []

    function add(owner: var): void {
        list = list.filter(x => x !== owner).concat([owner])
    }
    function remove(owner: var): void {
        list = list.filter(x => x !== owner)
    }
}
