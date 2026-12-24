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
  readonly property color alertColor: Commons.Color.urgent.hsvSaturation < 0.25 ? "#ef7373" : Commons.Color.urgent
  property string storage: ""
  property double lastBackup: 0
  property string cadence: "manual"
  property string clock: ""
  property int cursor: 0
  readonly property bool setup: !storage
  property bool hasHistory: false
  property var disk: ({})
  property string repository: ""
  property var report: ({})
  property double tick: Date.now()
  property bool checkedDisk: false
  property bool disconnected: false
  property bool remoteDisk: false
  property bool triedReconnect: false
  readonly property bool needsLogin: remoteDisk && offline && disk.reconnect === true
  readonly property var job: repository && report.fingerprint === repository ? report : ({})
  readonly property bool live: ["running","stopping"].includes(job.state)
  readonly property bool stale: live && tick - job.updated > 30000
  readonly property bool copying: live && !stale
  readonly property bool failed: stale || job.state === "error" || (!job.state && disk.service === "failed")
  readonly property bool offline: !setup && !copying && (disconnected || (checkedDisk && !disk.total))
  readonly property string percent: job.progress >= 0 ? Math.min(99, Math.floor(job.progress * 100)) + "%" : ""
  property bool confirmStop: false
  readonly property var actions: {
    if (setup) return ["add"]
    if (copying) return ["stop"]
    if (needsLogin) return ["reconnect", "settings"]
    const items = ["schedule", "backup"]
    if (hasHistory) items.push("list")
    if (failed) items.push("failure")
    return items.concat(["settings"])
  }
  readonly property string autoStatus: {
    if (copying) return job.state === "stopping" ? "stopping" : "running"
    if (needsLogin) return "loginRequired"
    if (failed) return "failed"
    if (offline && usage.running && usage.connecting) return "connecting"
    if (offline) return "offline"
    if (cadence === "manual") return "unscheduled"
    if (!checkedDisk) return "loadingStatus"
    if (!disk.total) return "offline"
    if (!disk.timer) return "unknown"
    if (disk.timer !== "active") return "stopped"
    if (disk.service === "activating" && !job.state) return "running"
    return "enabled"
  }
  readonly property bool waitingForFirst: !setup && job.state !== "cancelled" && autoStatus === "enabled" && disk.history === false
  property bool keyboardNavigation: false
  function statusLabel() {
    if (setup) return words.t("title")
    if (copying && job.state === "running") return percent ? words.t("progress").arg(percent) : words.t("preparing")
    if (job.state === "cancelled" && !offline) return words.t("cancelled")
    if (!["enabled", "unscheduled"].includes(autoStatus)) return words.t(autoStatus)
    const locale = Qt.locale(Commons.I18n.formatLocale)
    const now = new Date()
    if (hasHistory && lastBackup) {
      const last = new Date(lastBackup)
      const label = last.toDateString() === now.toDateString()
        ? words.t("createdToday").arg(last.toLocaleString(locale, "HH:mm"))
        : words.t("createdDate").arg(last.toLocaleString(locale, "dd MMM")).arg(last.toLocaleString(locale, "HH:mm"))
      return "✓ " + label
    }
    if (autoStatus === "unscheduled") return words.t("unscheduled")
    if (waitingForFirst) return words.t("enabled")
    return nextLabel() || words.t("enabled")
  }
  function nextLabel() {
    const now = new Date()
    if (!(disk.nextMs > now.getTime()) || typeof disk.history !== "boolean") return ""
    const locale = Qt.locale(Commons.I18n.formatLocale)
    const next = new Date(disk.nextMs)
    const time = next.toLocaleString(locale, "HH:mm")
    const prefix = hasHistory ? "next" : "first"
    if (next.toDateString() === now.toDateString()) return words.t(prefix + "Today").arg(time)
    now.setDate(now.getDate() + 1)
    if (next.toDateString() === now.toDateString()) return words.t(prefix + "Tomorrow").arg(time)
    return words.t(prefix + "Date").arg(next.toLocaleString(locale, "dd MMM")).arg(time)
  }
  function sizeLabel(bytes) {
    const large = bytes >= 1099511627776
    const scale = large ? 1099511627776 : 1073741824
    return (bytes / scale).toLocaleString(Qt.locale(Commons.I18n.formatLocale), "f", large ? 2 : 1) + " " + words.t(large ? "tib" : "gib")
  }
  function etaText(seconds) {
    if (!(seconds > 0)) return words.t("estimating")
    const minutes = Math.ceil(seconds / 60)
    return words.t("eta").arg(minutes < 60 ? words.t("minutes").arg(minutes)
      : words.t("hours").arg(Math.floor(minutes / 60)).arg(minutes % 60))
  }
  FileView {
    id: activity
    path: Quickshell.env("HOME") + "/.cache/omachrono/backup.json"
    printErrors: false
    watchChanges: true
    onFileChanged: reload()
    onLoaded: {
      try { root.report = JSON.parse(text()) } catch (e) { root.report = {} }
    }
    onLoadFailed: root.report = ({})
  }
  Timer {
    running: !root.setup
    interval: root.copying || root.opened ? 1500 : 5000
    repeat: true
    onTriggered: { root.tick = Date.now(); activity.reload() }
  }
  Timer {
    running: !root.setup && !root.copying
    interval: 30000
    repeat: true
    onTriggered: {
      if (root.opened) root.refreshStatus()
      else if (!presence.running) presence.running = true
    }
  }
  Process {
    id: presence
    command: ["timeout","5"].concat(usage.reader, ["--mounted"])
    stdout: StdioCollector {
      onStreamFinished: {
        if (root.opened) return
        try {
          const mounted = JSON.parse(text).mounted
          root.disconnected = !mounted
          if (mounted && !root.disk.total) root.checkedDisk = false
        } catch (e) { root.disconnected = true }
      }
    }
  }
  onCopyingChanged: {
    confirmStop = false
    cursor = copying ? 0 : (setup || cadence === "manual" ? 0 : 1)
    if (!copying) { checkedDisk = false; refreshStatus() }
  }
  function refreshStatus() {
    if (setup) return
    if (opened && !usage.running) {
      usage.connecting = remoteDisk && !triedReconnect && !copying
      if (usage.connecting) triedReconnect = true
      usage.running = true
    }
    else if (!opened && !checkedDisk && !presence.running) presence.running = true
  }
  Process {
    id: usage
    property bool connecting: false
    readonly property var reader: ["/usr/bin/python3", "-B", Quickshell.env("HOME") + "/.local/lib/omachrono/disk_status.py"]
    command: ["timeout", connecting ? "60" : "5"].concat(reader, connecting ? ["--reconnect"] : [])
    stdout: StdioCollector {
      onStreamFinished: {
        let data = {}
        try { data = JSON.parse(text) } catch (e) {}
        if (!data.total && !usage.connecting && root.disk.reconnect) data.reconnect = true
        root.disk = data
        root.checkedDisk = true
        root.disconnected = false
        if (typeof data.history === "boolean") root.hasHistory = data.history
        if (root.cursor >= root.actions.length) root.cursor = 0
      }
    }
  }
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
        root.cadence = data.schedule && ["hourly", "daily", "weekly", "monthly"].includes(data.schedule.kind) ? data.schedule.kind : "manual"
        root.clock = root.cadence !== "manual" && data.schedule.when ? data.schedule.when.slice(-5) : ""
        if (root.repository !== data.fingerprint) { root.checkedDisk = false; root.disk = {} }
        root.remoteDisk = !!data.remote
        root.repository = data.fingerprint || ""
        root.storage = String(data.name || data.storage || "").slice(0,512)
        root.lastBackup = Number.isSafeInteger(data.last) && data.last > 0 && data.last <= Date.now() ? data.last : 0
        root.hasHistory = root.lastBackup > 0 || data.hasHistory === true
        root.refreshStatus()
      } catch (e) { root.storage = ""; root.lastBackup = 0 }
      root.cursor = root.copying || root.setup || root.cadence === "manual" ? 0 : 1
    }
    onLoadFailed: { root.storage = ""; root.lastBackup = 0 }
  }
  onOpenedChanged: {
    keyboardNavigation = false
    confirmStop = false
    cursor = copying || setup || cadence === "manual" ? 0 : 1
    if (opened) { triedReconnect = false; activity.reload(); profile.reload(); refreshStatus() }
  }
  function activate(action) {
    if (!actions.includes(action)) return
    if (action === "stop") {
      if (job.state !== "running") return
      if (!confirmStop) { confirmStop = true; return }
      Quickshell.execDetached(["/usr/bin/python3","-B",Quickshell.env("HOME") + "/.local/lib/omachrono/backup_job.py",job.id])
      confirmStop = false
      return
    }
    if (action === "failure") {
      const reason = stale ? "interrupted" : job.error || "operationError"
      action = "failure." + reason + "." + (stale ? 0 : job.updated || 0)
    }
    if (action === "backup" && job.error === "passwordError") action = "backupPassword"
    close()
    Quickshell.execDetached(["omarchy-shell", "shell", "summon", "kuraeow.chrono-ui",
      action])
  }
  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    slotSize: Style.bar.statusSlot
    text: "󰔟"
    foreground: root.failed ? root.alertColor : bar ? bar.barForeground : Commons.Color.foreground
    opacity: root.offline && !root.failed ? 0.48 : 1
    tooltipText: root.setup ? "OmaChrono" : "OmaChrono · " + root.statusLabel()
    labelText: root.copying ? root.percent : ""
    SequentialAnimation on textRotation {
      running: root.copying
      loops: Animation.Infinite
      NumberAnimation { from: 0; to: 180; duration: 560; easing.type: Easing.InOutCubic }
      PauseAnimation { duration: 850 }
      onRunningChanged: if (!running) button.textRotation = 0
    }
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
    contentWidth: popup.fittedContentWidth(Style.space(384))
    contentHeight: popup.fittedContentHeight(popup.loadedContentHeight)
    content: PanelKeyCatcher {
      anchors.fill: parent
      implicitHeight: stack.implicitHeight
      onCloseRequested: root.close()
      onTabRequested: direction => root.switchPanel(direction)
      onMoveRequested: (dx, dy) => {
        root.keyboardNavigation = true
        if (dx && !root.setup && !root.copying && root.cursor < 2) root.cursor = dx > 0 ? 1 : 0
        else root.cursor = (root.cursor + dy + root.actions.length) % root.actions.length
      }
      onActivateRequested: root.activate(root.actions[root.cursor])
      Column {
        id: stack
        width: parent.width
        spacing: Style.space(9)
        Item {
          width: parent.width
          height: Math.max(title.implicitHeight, gear.implicitHeight)
          Label { id: title; anchors.verticalCenter: parent.verticalCenter; text: "OmaChrono"; font.bold: true; font.pixelSize: Style.font.heading }
          Label {
            anchors.left: title.right
            anchors.leftMargin: Style.space(8)
            anchors.right: gear.visible ? gear.left : parent.right
            anchors.rightMargin: root.setup ? 0 : Style.space(9)
            anchors.baseline: title.baseline
            horizontalAlignment: Text.AlignRight
            elide: Text.ElideRight
            opacity: root.waitingForFirst || root.failed ? 1 : 0.8
            color: root.failed ? root.alertColor : root.ink
            text: root.statusLabel()
            font.underline: root.failed && (failureLink.containsMouse || root.actions[root.cursor] === "failure")
            MouseArea {
              id: failureLink
              visible: root.failed
              enabled: visible
              anchors.right: parent.right
              anchors.verticalCenter: parent.verticalCenter
              width: Math.min(parent.width, parent.paintedWidth + Style.space(6))
              height: Math.max(parent.height, Style.space(22))
              cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
              hoverEnabled: enabled
              onClicked: root.activate("failure")
            }
          }
          PanelActionButton {
            id: gear
            visible: !root.setup && !root.copying
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            iconText: "󰒓"
            tooltipText: words.t("settings")
            hasCursor: root.actions[root.cursor] === "settings"
            onClicked: root.activate("settings")
          }
        }
        Label {
          visible: root.setup
          width: parent.width
          text: words.t("hint")
          font.bold: true
          wrapMode: Text.Wrap
        }
        Label {
          visible: text.length > 0
          width: parent.width
          text: {
            if (!root.failed) return root.waitingForFirst ? root.nextLabel() : ""
            if (root.lastBackup && root.hasHistory)
              return words.t("lastGood").arg(new Date(root.lastBackup).toLocaleString(Qt.locale(Commons.I18n.formatLocale), "dd MMM HH:mm"))
            return root.disk.timer === "active" ? root.nextLabel() : ""
          }
          wrapMode: Text.Wrap
          opacity: 0.86
        }
        Column {
          visible: root.copying
          width: parent.width
          spacing: Style.space(9)
          Rectangle {
            id: progressTrack
            width: parent.width
            height: Style.space(9)
            color: Qt.alpha(root.ink, 0.16)
            readonly property bool preparing: !(root.job.progress > 0)
            Item {
              id: fill
              clip: true
              property real fraction: Math.min(1, Math.max(0, root.job.progress || 0))
              width: parent.width * (progressTrack.preparing ? 1 : fraction)
              height: parent.height
              Behavior on fraction {
                enabled: root.opened && !progressTrack.preparing
                NumberAnimation { duration: 380; easing.type: Easing.OutCubic }
              }
              Rectangle { anchors.fill: parent; color: root.ink; opacity: progressTrack.preparing ? 0 : 0.94 }
              Item {
                id: stripes
                readonly property int pitch: Style.space(14)
                height: parent.height
                NumberAnimation on x {
                  running: root.opened && root.copying && root.job.state === "running"
                  from: 0; to: stripes.pitch; duration: 640; loops: Animation.Infinite
                }
                Repeater {
                  model: root.copying ? Math.ceil(progressTrack.width / stripes.pitch) + 4 : 0
                  Rectangle {
                    required property int index
                    x: (index - 2) * stripes.pitch
                    anchors.verticalCenter: parent.verticalCenter
                    width: Style.space(4); height: stripes.height * 2
                    rotation: 32
                    color: progressTrack.preparing ? root.ink : Commons.Color.menu.background
                    opacity: 0.44
                  }
                }
              }
            }
          }
          Item {
            width: parent.width; height: count.implicitHeight
            Label { id: count; text: words.t("files").arg(root.job.files || 0) }
            Label { anchors.right: parent.right; text: root.etaText(root.job.eta); opacity: 0.82 }
          }
          Button {
            width: parent.width; height: Style.space(34); bordered: true
            text: words.t(root.confirmStop ? "confirmStop" : "stop")
            enabled: root.job.state === "running"
            onClicked: root.activate("stop")
          }
        }
        Grid {
          id: controls
          visible: !root.copying && !root.needsLogin
          width: parent.width
          spacing: Style.space(8)
          columns: root.setup || plan.implicitWidth + nowButton.implicitWidth + spacing > width ? 1 : 2
          Button {
            id: plan
            visible: !root.setup
            width: controls.columns === 1 ? controls.width : Math.round((controls.width - controls.spacing + implicitWidth - nowButton.implicitWidth) / 2)
            height: Style.space(36)
            horizontalPadding: Style.space(12)
            iconText: "󰥔"
            text: root.cadence === "manual" ? words.t("configure") : words.t(root.cadence) + " ›"
            tooltipText: root.clock && root.cadence !== "hourly" ? words.t("at").arg(words.t(root.cadence)).arg(root.clock) : ""
            selected: root.cadence === "manual"
            bordered: true
            hasCursor: root.actions[root.cursor] === "schedule"
            onClicked: root.activate("schedule")
          }
          Button {
            id: nowButton
            width: controls.columns === 1 ? controls.width : controls.width - controls.spacing - plan.width
            height: Style.space(36)
            horizontalPadding: Style.space(12)
            iconText: root.setup ? "󱘳" : root.cadence === "manual" ? "" : "󰁯"
            text: words.t(root.setup ? "add" : root.failed || root.job.state === "cancelled" ? "retry" : "backup")
            selected: root.setup || (root.cadence !== "manual" && !root.waitingForFirst)
            bordered: true
            hasCursor: root.setup || (root.actions[root.cursor] === "backup" && (!root.waitingForFirst || root.keyboardNavigation))
            onClicked: root.activate(root.setup ? "add" : "backup")
          }
        }
        Button {
          visible: root.needsLogin
          width: parent.width
          height: Style.space(36)
          text: words.t("reconnect")
          selected: true
          bordered: true
          hasCursor: root.actions[root.cursor] === "reconnect"
          onClicked: root.activate("reconnect")
        }
        PopupMenuRow {
          visible: !root.setup && !root.copying && root.hasHistory && !root.needsLogin
          text: "󰋚  " + words.t("list")
          highlighted: root.actions[root.cursor] === "list"
          onTriggered: root.activate("list")
        }
        Rectangle { visible: !root.setup; width: parent.width; height: 1; color: Qt.alpha(root.ink,0.2) }
        Label {
          visible: !root.setup
          width: parent.width
          text: "󰒋  " + root.storage
          wrapMode: Text.NoWrap
          elide: Text.ElideMiddle
          opacity: 0.8
        }
        Column {
          visible: !root.setup && !root.needsLogin
          width: parent.width
          spacing: Style.space(6)
          Rectangle {
            visible: root.disk.total > 0
            width: parent.width
            height: Style.space(4)
            color: Qt.alpha(root.ink, 0.13)
            radius: Math.min(Style.cornerRadius, height/2)
            Rectangle {
              width: parent.width * (root.disk.total ? Math.min(1,root.disk.used / root.disk.total) : 0)
              height: parent.height; radius: parent.radius; color: Qt.alpha(root.ink, 0.53)
            }
          }
          Item {
            width: parent.width; height: used.implicitHeight
            Label {
              id: used
              text: root.disk.total ? words.t("used").arg(root.sizeLabel(root.disk.used)) : words.t(usage.running ? "loading" : "unavailable")
              opacity: 0.82
            }
            Label {
              anchors.right: parent.right
              text: root.disk.total ? words.t("free").arg(root.sizeLabel(root.disk.free)) : ""
              opacity: 0.82
            }
          }
        }
      }
    }
  }
}
