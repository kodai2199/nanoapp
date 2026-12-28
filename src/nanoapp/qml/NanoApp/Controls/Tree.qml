pragma Singleton
import QtQuick

QtObject {
    // Whether `item` is `ancestor` or sits under it.
    function holds(ancestor, item) {
        for (let found = item; found; found = found.parent) {
            if (found === ancestor)
                return true
        }
        return false
    }
}
