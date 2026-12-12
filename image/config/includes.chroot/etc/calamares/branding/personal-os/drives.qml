/* Personal OS: the installer's page about drives.
 *
 * The person picks a disk, then says how big drive C (the system and the programs) is; what is left can be
 * drive D (their files). Nothing is changed here: the page writes its choice into a small file
 * (/run/personal-os-install/choice.ini; the installer runs as administrator, so only the administrator's
 * programs can change that folder), and the step "personal-os-disk" reads it when the installation starts.
 * (A page cannot write into the installer's shared store; it can only read it.)
 *
 * The disks come from a data file that the launcher writes before the installer starts
 * (/run/personal-os-install/disks.qml, made by the disk step's own program from what the computer reports).
 * Only the basic Qt Quick parts are used, so the installer needs no further packages for this page.
 */

import QtQuick
import QtCore

Item {
    id: page
    focus: true

    readonly property color ink: "#0b1a2b"
    readonly property color soft: "#4a5a70"
    readonly property color line: "#c5cfdd"
    readonly property color sky: "#3fa7ec"
    readonly property color gold: "#e3b04b"

    property var disks: data.item ? data.item.disks : []
    property string firmware: data.item ? data.item.firmware : "efi"
    property int current: -1
    property int systemGiB: 16
    property bool second: false

    readonly property var disk: (current >= 0 && current < disks.length) ? disks[current] : null
    readonly property bool usable: disk !== null && disk.ok === true
    readonly property int room: usable ? disk.room : 0
    readonly property bool canSplit: usable && disk.split === true
    readonly property int cSize: second ? systemGiB : room
    property Item firstCard: null
    readonly property int dSize: second ? room - systemGiB : 0

    Loader {
        id: data
        source: "file:///run/personal-os-install/disks.qml"
        onLoaded: page.pickFirst()
        onStatusChanged: if (status === Loader.Error) console.log("personal-os: the list of disks could not be read")
    }

    function pickFirst() {
        for (var i = 0; i < disks.length; i++) {
            if (disks[i].ok) { choose(i); return }
        }
        publish()
    }

    function choose(i) {
        if (!disks[i].ok) return
        current = i
        systemGiB = disks[i].system
        second = disks[i].second
        publish()
    }

    function setSystem(value) {
        if (!canSplit) return
        systemGiB = Math.max(disk.min, Math.min(disk.max, Math.round(value)))
        publish()
    }

    function setSecond(on) {
        if (on && !canSplit) return
        second = on
        publish()
    }

    // What is chosen, kept in a file by Qt itself (a few moments after each change).
    Settings {
        id: choice
        location: "file:///run/personal-os-install/choice.ini"
        category: "drives"
        property string device: ""
        property string diskSize: ""                 // the size in bytes that this page showed for that disk (as text)
        property int systemGiB: 0
        property bool secondDrive: false
    }

    function publish() {
        if (usable) {
            choice.device = disk.path
            choice.diskSize = String(disk.size)
            choice.systemGiB = cSize
            choice.secondDrive = second
            console.log("personal-os: drives chosen: " + disk.path + ", C " + cSize + " GB, D " + dSize + " GB")
        } else {
            choice.device = ""
            choice.diskSize = ""
        }
    }

    // The next parts are for the installer's own test. They only say something when the installer is started
    // with -d (the debug output): where the controls are within the page, and where the pointer is within it.
    readonly property bool traced: Qt.application.arguments.indexOf("-d") >= 0

    function where(name, item) {
        if (!item) return name + "=none"
        var p = item.mapToItem(page, 0, 0)
        return name + "=" + Math.round(p.x) + "," + Math.round(p.y) + "," + Math.round(item.width) + "," + Math.round(item.height)
    }

    function report() {
        if (!traced) return
        console.log("personal-os: places " + where("card", firstCard) + " " + where("minus", minus) + " " +
                    where("plus", plus) + " " + where("toggle", toggle) + " " + where("bar", bar) +
                    " C=" + cSize + " D=" + dSize + " second=" + second)
    }

    function onActivate() { publish(); report() }
    function onLeave() { }

    Timer { interval: 2500; running: true; repeat: false; onTriggered: page.report() }

    function kind(d) {
        if (d.bus === "usb") return "USB drive"
        if (d.bus === "nvme") return "Internal SSD"
        return d.removable ? "Removable disk" : "Internal disk"
    }

    function holds(d) {
        if (!d.ok) return d.why
        if (d.parts.length === 0) return "empty"
        var names = []
        for (var i = 0; i < d.parts.length && i < 3; i++)
            names.push((d.parts[i].fs ? d.parts[i].fs : "unknown") + " " + Math.max(1, Math.round(d.parts[i].size / 1073741824)) + " GB")
        return "has now: " + names.join(", ") + (d.parts.length > 3 ? ", ..." : "")
    }

    Keys.onPressed: function (event) {
        if (event.key === Qt.Key_D) { setSecond(!second); event.accepted = true; return }
        if (!second) return
        if (event.key === Qt.Key_Left || event.key === Qt.Key_Minus) { setSystem(systemGiB - 1); event.accepted = true }
        else if (event.key === Qt.Key_Right || event.key === Qt.Key_Plus) { setSystem(systemGiB + 1); event.accepted = true }
        else if (event.key === Qt.Key_PageDown) { setSystem(systemGiB - 5); event.accepted = true }
        else if (event.key === Qt.Key_PageUp) { setSystem(systemGiB + 5); event.accepted = true }
    }

    Rectangle { anchors.fill: parent; color: "#efefef" }

    // behind everything, takes no clicks: tells the test where the pointer is within the page
    MouseArea {
        z: -1
        anchors.fill: parent
        enabled: page.traced
        hoverEnabled: true
        acceptedButtons: Qt.NoButton
        onPositionChanged: function (mouse) { console.log("personal-os: pointer " + Math.round(mouse.x) + "," + Math.round(mouse.y)) }
    }

    Column {
        id: top
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 18 }
        spacing: 10

        Text {
            text: "Where should Personal OS go?"
            font.pixelSize: 20; font.bold: true; color: page.ink
        }
        Text {
            width: parent.width
            wrapMode: Text.WordWrap
            font.pixelSize: 14; color: page.soft
            text: "Choose the disk, then decide how much room drive C: (the system and your programs) gets. " +
                  "What is left can be drive D: for your files."
        }

        // the disks (the list scrolls when there are more than three)
        Flickable {
            id: diskScroll
            width: parent.width
            height: Math.min(diskList.height, 3 * 50)
            contentWidth: width
            contentHeight: diskList.height
            clip: true
            interactive: diskList.height > height
            Column {
                id: diskList
                width: diskScroll.width
                spacing: 6
                Repeater {
                    model: page.disks
                    delegate: Rectangle {
                        id: card
                        width: diskList.width
                        height: 44
                        radius: 8
                        color: index === page.current ? "#e1f1fc" : "#ffffff"
                        border.width: index === page.current ? 2 : 1
                        border.color: index === page.current ? page.sky : page.line
                        opacity: modelData.ok ? 1 : 0.6
                        Component.onCompleted: if (index === 0) page.firstCard = card
                        Rectangle {
                            x: 14; anchors.verticalCenter: parent.verticalCenter
                            width: 18; height: 18; radius: 9
                            color: "#ffffff"; border.width: 2; border.color: modelData.ok ? page.sky : "#9aa5b8"
                            Rectangle {
                                anchors.centerIn: parent; width: 8; height: 8; radius: 4
                                color: page.sky; visible: index === page.current
                            }
                        }
                        Text {
                            x: 46; anchors.verticalCenter: parent.verticalCenter
                            width: parent.width - 60
                            elide: Text.ElideRight
                            font.pixelSize: 14; color: page.ink
                            textFormat: Text.PlainText
                            text: modelData.name + "   (" + page.kind(modelData) + ", " + page.holds(modelData) + ")"
                        }
                        MouseArea {
                            anchors.fill: parent
                            enabled: modelData.ok
                            cursorShape: modelData.ok ? Qt.PointingHandCursor : Qt.ArrowCursor
                            onClicked: page.choose(index)
                        }
                    }
                }
            }
        }

        Text {
            visible: page.disks.length === 0 || (!page.usable && page.current < 0)
            width: parent.width
            wrapMode: Text.WordWrap
            font.pixelSize: 14; color: "#8a1c13"
            text: "No disk was found that Personal OS can be put on. It needs a disk of at least 18 GB " +
                  "that is not the stick or disc you started from."
        }

        // the bar: drive C and drive D side by side; a click or a drag sets where they meet
        Item {
            id: bar
            visible: page.usable
            width: parent.width
            height: 46
            Rectangle {
                id: cPart
                x: 0; width: page.second ? Math.max(40, Math.round(bar.width * page.systemGiB / page.room)) - 1 : bar.width
                height: bar.height; radius: 6; color: page.sky
                Text {
                    anchors.centerIn: parent
                    font.pixelSize: 15; font.bold: true; color: "#ffffff"
                    text: "C:   " + page.cSize + " GB"
                }
            }
            Rectangle {
                id: dPart
                visible: page.second
                x: cPart.width + 2; width: bar.width - cPart.width - 2
                height: bar.height; radius: 6; color: page.gold
                Text {
                    anchors.centerIn: parent
                    font.pixelSize: 15; font.bold: true; color: "#3a2a05"
                    text: "D:   " + page.dSize + " GB"
                }
            }
            Rectangle {
                visible: page.second && page.canSplit
                x: cPart.width - 3; y: -4; width: 8; height: bar.height + 8; radius: 4
                color: page.ink; border.width: 1; border.color: "#ffffff"
            }
            MouseArea {
                anchors.fill: parent
                enabled: page.second && page.canSplit
                cursorShape: enabled ? Qt.SizeHorCursor : Qt.ArrowCursor
                onPressed: function (mouse) { page.setSystem(mouse.x / bar.width * page.room) }
                onPositionChanged: function (mouse) { if (pressed) page.setSystem(mouse.x / bar.width * page.room) }
            }
        }
        Text {
            visible: page.usable && page.firmware === "efi"
            font.pixelSize: 12; color: page.soft
            text: "A small boot area (0.5 GB) is added in front of drive C: so that this computer can start."
        }

        // the sizes
        Row {
            visible: page.usable
            spacing: 28
            Column {
                spacing: 4
                Text { font.pixelSize: 14; font.bold: true; color: page.ink; text: "Drive C:  the system and programs" }
                Row {
                    spacing: 8
                    Rectangle {
                        id: minus
                        width: 34; height: 32; radius: 8; color: "#ffffff"
                        border.width: 1; border.color: page.line; opacity: page.second ? 1 : 0.4
                        Text { anchors.centerIn: parent; font.pixelSize: 20; color: page.ink; text: "−" }
                        MouseArea { anchors.fill: parent; enabled: page.second; onClicked: page.setSystem(page.systemGiB - 5) }
                    }
                    Rectangle {
                        width: 92; height: 32; radius: 8; color: "#ffffff"
                        border.width: 1; border.color: page.line
                        Text { anchors.centerIn: parent; font.pixelSize: 15; font.bold: true; color: page.ink; text: page.cSize + " GB" }
                    }
                    Rectangle {
                        id: plus
                        width: 34; height: 32; radius: 8; color: "#ffffff"
                        border.width: 1; border.color: page.line; opacity: page.second ? 1 : 0.4
                        Text { anchors.centerIn: parent; font.pixelSize: 20; color: page.ink; text: "+" }
                        MouseArea { anchors.fill: parent; enabled: page.second; onClicked: page.setSystem(page.systemGiB + 5) }
                    }
                }
                Text {
                    font.pixelSize: 12; color: page.soft
                    text: page.second ? "at least " + page.disk.min + " GB; steps of 5 GB, or drag the bar" : "all the room"
                }
            }
            Column {
                spacing: 4
                Text { font.pixelSize: 14; font.bold: true; color: page.ink; text: "Drive D:  your files" }
                Item {
                    id: toggle
                    width: toggleRow.width
                    height: 30
                    opacity: page.canSplit ? 1 : 0.45
                    Row {
                        id: toggleRow
                        spacing: 10
                        anchors.verticalCenter: parent.verticalCenter
                        Rectangle {
                            width: 24; height: 24; radius: 6; anchors.verticalCenter: parent.verticalCenter
                            color: page.second ? page.sky : "#ffffff"; border.width: 2; border.color: page.second ? page.sky : "#9aa5b8"
                            Text { anchors.centerIn: parent; font.pixelSize: 16; font.bold: true; color: "#ffffff"; text: "✓"; visible: page.second }
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            font.pixelSize: 14; color: page.ink
                            text: "Make a separate drive D: for my files"
                        }
                    }
                    MouseArea { anchors.fill: parent; enabled: page.canSplit; onClicked: page.setSecond(!page.second) }
                }
                Text {
                    width: 330; wrapMode: Text.WordWrap
                    font.pixelSize: 12; color: page.soft
                    text: !page.canSplit ? "This disk is too small for two drives." :
                          page.second ? "Drive D: gets what is left (" + page.dSize + " GB), for your documents, pictures and downloads." :
                                        "Turn this on to keep your documents, pictures and downloads apart from the system."
                }
            }
        }
    }

    // the warning that never goes away
    Rectangle {
        visible: page.usable
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 18 }
        height: 52; radius: 8; color: "#fdecea"; border.width: 1; border.color: "#f1b0a8"
        Text {
            anchors { fill: parent; margins: 10 }
            verticalAlignment: Text.AlignVCenter
            wrapMode: Text.WordWrap
            font.pixelSize: 13; color: "#8a1c13"
            textFormat: Text.PlainText
            text: "Everything on " + (page.disk ? page.disk.name : "") + " will be erased when you click Install. " +
                  "Copy what you want to keep first."
        }
    }
}
