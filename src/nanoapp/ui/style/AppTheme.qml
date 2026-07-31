pragma Singleton

import QtQuick

QtObject {
    // --- LAYOUT SPACING (8-Point Grid System) ---
    readonly property int spaceSmall: 8
    readonly property int spaceMedium: 16
    readonly property int spaceLarge: 24
    readonly property int spaceXLarge: 32

    // --- TYPOGRAPHY SCALE ---
    // We use Qt.application.font.pixelSize to grab the exact default text size 
    // chosen by the user's Operating System (usually 12px or 15px), and scale from there.
    
    readonly property int textSmall: Math.round(Qt.application.font.pixelSize * 0.8)
    readonly property int textBase: Qt.application.font.pixelSize
    readonly property int textBig: Math.round(Qt.application.font.pixelSize * 1.15)
    readonly property int textSubtitle: Math.round(Qt.application.font.pixelSize * 1.25)
    readonly property int textTitle: Math.round(Qt.application.font.pixelSize * 1.75)
    readonly property int textHeader: Math.round(Qt.application.font.pixelSize * 2.25)
}