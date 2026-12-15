pragma Singleton
import QtQuick
// Chips every title line shows first, set once by the shell (it holds the Bridge, the controls do not):
// `queue` is a Component, null where no shell stands (the controls' own tests).
QtObject {
    property Component queue: null
}
