import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

BarWidget {
  id: root
  moduleName: "dorlerolyat.printgod"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  property bool popupOpen: false
  function close() { popupOpen = false }

  function launch(args) {
    root.popupOpen = false
    const cmd = args ? ("sleep 0.12 && ~/.local/bin/printgod " + args) : "~/.local/bin/printgod"
    root.bar.run(cmd)
  }

  Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "󰐪"
    tooltipText: strings.t("tooltip")
    onPressed: function(mouseButton) {
      if (mouseButton === Qt.RightButton) {
        root.launch("--region")
      } else {
        root.popupOpen = !root.popupOpen
      }
    }
  }

  component ActionRow: Rectangle {
    id: row
    property string glyph: ""
    property string label: ""
    signal triggered()

    width: parent ? parent.width : Style.space(220)
    height: Style.space(32)
    radius: Style.space(6)
    color: area.containsMouse ? Qt.alpha(Commons.Color.popups.text, 0.10) : "transparent"

    Behavior on color {
      ColorAnimation { duration: Style.duration(120); easing.type: Easing.OutCubic }
    }

    Row {
      anchors.fill: parent
      anchors.leftMargin: Style.space(8)
      anchors.rightMargin: Style.space(8)
      spacing: Style.space(10)

      Text {
        anchors.verticalCenter: parent.verticalCenter
        textFormat: Text.PlainText
        text: row.glyph
        color: Commons.Color.popups.text
        font.family: Style.font.family
        font.pixelSize: Style.font.body
        width: Style.space(18)
        horizontalAlignment: Text.AlignHCenter
      }

      Text {
        anchors.verticalCenter: parent.verticalCenter
        textFormat: Text.PlainText
        text: row.label
        color: Commons.Color.popups.text
        font.family: Style.font.family
        font.pixelSize: Style.font.body
        elide: Text.ElideRight
        width: parent.width - Style.space(28)
      }
    }

    MouseArea {
      id: area
      anchors.fill: parent
      hoverEnabled: true
      cursorShape: Qt.PointingHandCursor
      onClicked: row.triggered()
    }
  }

  PopupCard {
    id: popup
    anchorItem: root
    bar: root.bar
    owner: root
    open: root.popupOpen
    contentWidth: popup.fittedContentWidth(Style.space(236))
    contentHeight: popup.fittedContentHeight(column.implicitHeight)

    Column {
      id: column
      width: parent.width
      spacing: Style.space(4)

      Text {
        textFormat: Text.PlainText
        text: strings.t("title")
        color: Commons.Color.popups.text
        font.family: Style.font.family
        font.pixelSize: Style.font.subtitle
        font.bold: true
        leftPadding: Style.space(8)
        bottomPadding: Style.space(4)
      }

      ActionRow {
        glyph: "󰆞"
        label: strings.t("action.region")
        onTriggered: root.launch("--region")
      }
      ActionRow {
        glyph: "󰞓"
        label: strings.t("action.scroll")
        onTriggered: root.launch("--scroll")
      }
      ActionRow {
        glyph: "󱄽"
        label: strings.t("action.ocr")
        onTriggered: root.launch("--ocr")
      }
      ActionRow {
        glyph: "󰅎"
        label: strings.t("action.clipboard")
        onTriggered: root.launch("--clipboard")
      }
      ActionRow {
        glyph: "󰈙"
        label: strings.t("action.open")
        onTriggered: root.launch("")
      }
    }
  }
}
