pragma Singleton
import QtQuick
// Chips every title line shows first, set once by the shell (it holds the Bridge, the controls do not):
// `queue` is the runs-queue chip as a Component, null while there is no queue or no shell (the controls' own tests).
QtObject {
    property Component queue: null
}
