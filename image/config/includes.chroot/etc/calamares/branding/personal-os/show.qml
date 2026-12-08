/* Personal OS: what the installer shows while it copies the system. */

import QtQuick 2.0;
import calamares.slideshow 1.0;

Presentation
{
    id: presentation

    Slide {
        Image {
            id: picture
            source: "slide1.png"
            width: 480; height: 288
            fillMode: Image.PreserveAspectFit
            anchors.centerIn: parent
        }
        Text {
            anchors.horizontalCenter: picture.horizontalCenter
            anchors.top: picture.bottom
            anchors.topMargin: 14
            text: qsTr("Personal OS is being put on this computer.<br/>" +
                  "It takes a few minutes, and you do not need to do anything.")
            wrapMode: Text.WordWrap
            width: 600
            horizontalAlignment: Text.Center
        }
    }
}
