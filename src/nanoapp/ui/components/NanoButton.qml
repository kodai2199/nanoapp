import QtQuick
import QtQuick.Controls
import "../style"

Button {
    id: control
    font.pixelSize: AppTheme.textBase

    // Properties for styling
    property bool isFlat: false
    // Options: "primary", "secondary", "success", "warning", "danger", "light", "dark"
    property string role: "secondary" 

    // Make text bold for important roles
    font.bold: control.role === "primary" || control.role === "danger"

    // Dynamically compute the text color based on role and flat state
    palette.buttonText: {
        // If flat, color the text instead of the background
        if (control.isFlat) {
            if (control.role === "primary") return appPalette.highlight
            if (control.role === "success") return "#4CAF50"
            if (control.role === "warning") return "#FF9800"
            if (control.role === "danger") return "#F44336"
            return appPalette.text
        }
        
        // Standard filled button text colors
        if (control.role === "primary") return appPalette.highlightedText
        if (control.role === "success" || control.role === "danger") return "#ffffff" // White text for dark/vibrant backgrounds
        if (control.role === "warning") return "#000000" // Black text for high contrast on orange
        if (control.role === "dark") return appPalette.base // Inverse of text for system theme adaptation
        if (control.role === "light") return appPalette.text
        return appPalette.text // secondary / default
    }
    
    implicitHeight: 40
    leftPadding: AppTheme.spaceMedium
    rightPadding: AppTheme.spaceMedium
    
    HoverHandler { cursorShape: Qt.PointingHandCursor }
    
    // Custom rounded background with hover/pressed states
    background: Rectangle {
        radius: 8
        
        color: {
            // Flat buttons just show a subtle highlight on hover
            if (control.isFlat) {
                return control.down ? appPalette.mid : 
                       control.hovered ? appPalette.alternateBase : 
                       "transparent"
            }

            // Route the base colors according to Bootstrap conventions
            let baseColor;
            if (control.role === "primary") baseColor = appPalette.highlight;
            else if (control.role === "success") baseColor = "#4CAF50"; // Solid Material Green
            else if (control.role === "warning") baseColor = "#FF9800"; // Solid Material Orange
            else if (control.role === "danger") baseColor = "#F44336";  // Solid Material Red
            else if (control.role === "light") baseColor = appPalette.light; // System Light Background
            else if (control.role === "dark") baseColor = appPalette.text;   // System High-Contrast (Text Color)
            else baseColor = appPalette.button; // secondary (Default system button)

            // Calculate the interactive state colors based on the baseColor
            return control.down ? Qt.darker(baseColor, 1.15) : 
                   control.hovered ? Qt.lighter(baseColor, 1.1) : 
                   baseColor
        }
                
        Behavior on color { 
            ColorAnimation { 
                duration: control.down ? 0 : 100
                easing.type: Easing.OutQuad
            } 
        }
    }
}