import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

Panel {
  id: root
  moduleName: "kuraeow.omachrono"
  ipcTarget: moduleName
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight
  readonly property color ink: Commons.Color.popups.text
  property string storage: ""
  property double lastBackup: 0
  property string cadence: "manual"
  property int cursor: 0
  property bool switching: false
  readonly property bool setup: !storage || switching
  readonly property var actions: setup ? ["init", "connect"] : ["backup", "list", "restore", "check", "schedule", "change"]
  readonly property var icons: ({"schedule":"󰥔","init":"󱘳","connect":"󰷏","backup":"󰁯","list":"󰋚","restore":"󰦛","check":"󰳈","change":"󰋊"})
  Commons.Translations { id: words; directory: Qt.resolvedUrl("i18n") }
  FileView {
    id: profile
    path: Quickshell.env("HOME") + "/.local/state/omachrono/panel.json"
    printErrors: false
    watchChanges: true
    onFileChanged: reload()
    onLoaded: {
      try {
        const data = JSON.parse(text())
        root.cadence = data.schedule && ["hourly", "daily", "weekly"].includes(data.schedule.kind) ? data.schedule.kind : "manual"
        root.storage = typeof data.storage === "string" ? data.storage.slice(0,4096) : ""
        root.lastBackup = Number.isSafeInteger(data.last) && data.last > 0 && data.last <= Date.now() ? data.last : 0
      } catch (e) { root.storage = ""; root.lastBackup = 0 }
      root.cursor = 0
    }
    onLoadFailed: { root.storage = ""; root.lastBackup = 0 }
  }
  onOpenedChanged: {
    cursor = 0
    switching = false
    if (opened) profile.reload()
  }
  function activate(action) {
    if (action === "change") { switching = true; cursor = 0; return }
    if (!actions.includes(action)) return
    close()
    Quickshell.execDetached(["omarchy-launch-tui", "--title=OmaChrono", "--app-id=org.omarchy.omachrono",
      Quickshell.env("HOME") + "/.local/lib/omachrono/panel", action])
  }
  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    slotSize: Style.bar.statusSlot
    text: "󰔟"
    tooltipText: "OmaChrono"
    onPressed: root.toggle()
  }
  component Label: Text {
    textFormat: Text.PlainText
    font.family: Style.font.family
    font.pixelSize: Style.font.body
    color: root.ink
  }
  KeyboardPanel {
    id: popup
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.opened
    focusTarget: popup.loadedContent
    contentWidth: popup.fittedContentWidth(Style.space(316))
    contentHeight: popup.fittedContentHeight(popup.loadedContentHeight)
    content: PanelKeyCatcher {
      anchors.fill: parent
      implicitHeight: stack.implicitHeight
      onCloseRequested: { if (root.switching) root.switching = false; else root.close() }
      onTabRequested: direction => root.switchPanel(direction)
      onMoveRequested: (dx, dy) => { root.cursor = (root.cursor + dy + root.actions.length) % root.actions.length }
      onActivateRequested: root.activate(root.actions[root.cursor])
      Column {
        id: stack
        width: parent.width
        spacing: Style.space(5)
        Item {
          width: parent.width
          height: title.implicitHeight + Style.space(6)
          Label { id: title; text: "OmaChrono"; font.bold: true; font.pixelSize: Style.font.heading }
          Label { anchors.right: parent.right; anchors.baseline: title.baseline; opacity: 0.65; text: words.t(root.setup ? "title" : root.cadence) }
        }
        Label {
          width: parent.width
          text: root.setup ? words.t("hint") : root.storage
          wrapMode: root.setup ? Text.Wrap : Text.NoWrap
          elide: Text.ElideMiddle
          opacity: 0.8
        }
        Label {
          visible: !root.setup
          width: parent.width
          wrapMode: Text.Wrap
          text: words.t("last") + " · " + (root.lastBackup ? new Date(root.lastBackup).toLocaleString(Qt.locale(Commons.I18n.formatLocale), "dd MMM HH:mm") : words.t("none"))
          opacity: 0.65
        }
        Item { width: parent.width; height: Style.space(10)
          Rectangle { anchors.verticalCenter: parent.verticalCenter; width: parent.width; height: 1; color: Qt.alpha(root.ink, 0.22) }
        }
        Repeater {
          model: root.actions
          PopupMenuRow {
            required property string modelData
            required property int index
            text: root.icons[modelData] + "  " + words.t(modelData)
            highlighted: index === root.cursor
            onHoveredChanged: if (hovered) root.cursor = index
            onTriggered: root.activate(modelData)
          }
        }
      }
    }
  }
}
