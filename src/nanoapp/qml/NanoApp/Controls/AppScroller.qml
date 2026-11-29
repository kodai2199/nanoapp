import QtQuick
import QtQuick.Controls.Basic

// A column of content that scrolls, with the scroll bar of the lists. The width of the content is the width
// of the scroller; set `contentHeight`.
Flickable {
    clip: true
    contentWidth: width
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: AppScrollBar {}
}
