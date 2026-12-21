import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons
import qs.Ui

Item {
  id: root
  property var shell: null
  property var manifest: null
  property bool opened: false
  property string page: "add"
  property string phase: ""
  property string currentApp: ""
  property int appIndex: 0
  property int appTotal: 0
  property int elapsed: 0
  readonly property bool installing: restoring && ["packages","flatpaks"].includes(phase)
  onPhaseChanged: { elapsed = 0; currentApp = ""; appIndex = 0; appTotal = 0 }
  Timer {
    interval: 1000; repeat: true; running: root.installing
    onTriggered: root.elapsed++
  }
  property var prepared: ({})
  property var report: ({})
  readonly property bool restoring: worker.running && ["stageSystem","applySystem"].includes(task)
  property string task: ""
  property string failureReason: "operationError"
  property double failureTime: 0
  property string errorKey: ""
  property string pending: ""
  property string resultText: ""
  property string outputPath: ""
  property var retry: ({})
  property var target: ({})
  property var rows: []
  property var history: []
  property var picked: ({})
  property var presets: ({})
  property string kind: "off"
  property string day: "Mon"
  property bool remember: true
  property bool answered: false
  property bool discovered: true
  property real requiredBytes: 0
  property real fraction: -1
  property int files: 0
  readonly property int gap: Style.space(10)
  readonly property int line: Math.max(Style.space(36), Style.font.body * 2 + gap)
  readonly property color ink: Commons.Color.menu.text
  readonly property color edge: Commons.Color.menu.border
  readonly property string home: Quickshell.env("HOME")
  readonly property var days: ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"]
  Commons.Translations { id: trn; directory: Qt.resolvedUrl("i18n") }

  function formatSize(n) {
    const large = n >= 1073741824
    return (n / (large ? 1073741824 : 1048576)).toLocaleString(Qt.locale(Commons.I18n.formatLocale), "f", 1)
           + " " + trn.t(large ? "gib" : "mib")
  }
  function dateLabel(r) {
    if (!r.stamp) return ""
    return new Date(r.stamp).toLocaleString(Qt.locale(Commons.I18n.formatLocale), "d MMM yyyy · HH:mm")
  }
  function clearSecrets() { oldPass.clear(); pass.clear(); repeatPass.clear(); pending = "" }
  function show(p) {
    page = p
    errorKey = ""
    clearSecrets()
    Qt.callLater(function() {
      if (p === "changePassword") oldPass.forceActiveFocus()
      else if (p === "networkLogin") { if (address.text) user.forceActiveFocus(); else address.forceActiveFocus() }
      else if (["unlock","create","password","reconnect"].includes(p)) pass.forceActiveFocus()
      else if (p === "add" || p === "history") list.forceActiveFocus()
      else form.forceActiveFocus()
    })
  }
  function open(payload) {
    if (worker.running) {
      if (task !== "backup") opened = true
      return
    }
    const action = String(payload || "add")
    if (action === "backup") page = "backup"
    opened = true
    rows = []; history = []; target = {}; picked = {}; remember = true
    address.clear(); user.clear()
    if (action === "add") { show("add"); request({action:"scan"}) }
    else if (action === "list" || action === "restore") { show("history"); request({action:"list"}) }
    else if (action === "schedule") { show("schedule"); request({action:"state"}) }
    else if (action.startsWith("failure.")) {
      const parts = action.split(".")
      failureReason = ["interrupted","wrongDisk","passwordError","loginError","missingRestic","partial",
                       "diskFull","locked","keyring","sourceMissing","permission"].includes(parts[1]) ? parts[1] : "operationError"
      failureTime = Number(parts[2]) || 0
      show("failure")
    }
    else if (action === "backupPassword") { retry = {action:"backup"}; show("password") }
    else if (action === "reconnect") { show("reconnect"); request({action:"remoteInfo"}) }
    else if (action === "network") { show("networkLogin") }
    else if (action === "backup") request({action:"backup"})
    else if (["check","settings"].includes(action)) show(action)
    else show("add")
  }
  function close() { opened = false; if (!worker.running) clearSecrets() }
  function dismiss() { close(); if (shell) shell.hide(manifest.id) }
  function toggle() { if (opened) dismiss(); else open("add") }
  function back() {
    if (restoring) return
    if (worker.running) { dismiss(); return }
    if (page === "applyRestore" || (page === "password" && retry.action === "applySystem")) {
      request({action:"discardStage",stageId:prepared.stageId})
      return
    }
    if (["networkLogin","create","unlock"].includes(page)) show("add")
    else if (page === "restore") { rows = history; show("history") }
    else dismiss()
  }
  function request(data) {
    if (worker.running) return
    errorKey = ""; resultText = ""; answered = false; fraction = -1; files = 0
    phase = ""
    task = data.action
    pending = JSON.stringify(data)
    delete data.secret
    delete data.newSecret
    retry = data
    oldPass.clear(); pass.clear(); repeatPass.clear()
    worker.stdinEnabled = true
    worker.running = true
  }
  function receive(lineText) {
    try {
      const data = JSON.parse(lineText)
      if (data.phase) {
        phase = data.phase
        currentApp = data.item || ""
        appIndex = data.index || 0
        appTotal = data.total || 0
        return
      }
      if (data.started) { dismiss(); return }
      if (data.progress !== undefined) { fraction = Number(data.progress); files = Number(data.files); return }
      answered = true
      if (data.error) { errorKey = data.error; return }
      if (data.page === "add") {
        requiredBytes = data.required
        discovered = data.discovery
        rows = data.rows
      }
      if (data.page === "history") {
        if (data.rows) { history = data.rows; picked = {} }
        rows = history
      }
      if (data.page === "reconnect") { address.text = data.uri; user.text = data.user }
      if (data.page === "applyRestore") prepared = data
      if (data.page === "report") report = data.report
      if (data.target) target = data.target
      if (data.page === "done") { resultText = data.message; outputPath = data.path || "" }
      if (data.page === "schedule") {
        presets = data.presets || {}
        selectKind(data.plan.kind || "off", data.plan.when)
      }
      show(data.page)
    } catch(e) { errorKey = "operationError" }
  }
  function selectKind(value, activeWhen) {
    kind = value
    const when = activeWhen || presets[value] || ""
    clock.text = when.includes(":") ? when.slice(-5) : (presets.last || "12:00")
    day = kind === "weekly" && when ? when.split(" ")[0] : "Mon"
    month.text = kind === "monthly" && when ? String(Number(when.split(" ")[0].split("-").pop())) : "1"
  }
  function selectRow(row) {
    if (!row || worker.running || row.short) return
    if (page === "history") {
      picked = row
      list.currentIndex = rows.findIndex(item => item.snapshot === row.snapshot)
      list.forceActiveFocus()
      return
    }
    if (row.kind === "mount") request({action:"mount",device:row.device})
    else if (row.uri) { address.text = row.uri; user.clear(); show("networkLogin") }
    else request({action:"probe",path:row.path,volume:row.volume})
  }
  function submit() {
    if (worker.running) return
    if (page === "history") {
      if (picked.snapshot) show("restore")
      return
    }
    if (page === "reconnect") {
      if (!pass.text) { errorKey = "loginError"; return }
      request({action:"reconnect",uri:address.text,user:user.text,secret:pass.text})
    } else if (page === "networkLogin") {
      if (!address.text.trim() || !user.text.trim() || !pass.text) { errorKey = "loginError"; return }
      request({action:"connect",uri:address.text,user:user.text,secret:pass.text})
    } else if (page === "create" || page === "unlock") {
      if (!pass.text || (page === "create" && pass.text !== repeatPass.text)) { errorKey="mismatch"; return }
      request({action:"save",target:target,secret:pass.text,remember:remember})
    } else if (page === "changePassword") {
      if (!oldPass.text || !pass.text || pass.text !== repeatPass.text) { errorKey="mismatch"; return }
      if (oldPass.text === pass.text) { errorKey="differentPassword"; return }
      request({action:"changePassword",secret:oldPass.text,newSecret:pass.text})
    } else if (page === "password") {
      if (!pass.text) { errorKey="passwordError"; return }
      request(Object.assign({}, retry, {secret:pass.text}))
    } else if (page === "schedule") {
      if (timed.visible && (!/^([01][0-9]|2[0-3]):[0-5][0-9]$/.test(clock.text) ||
          (kind === "monthly" && !/^([1-9]|1[0-9]|2[0-8])$/.test(month.text)))) { errorKey="timeError"; return }
      request({action:"schedule",kind:kind,day:kind==="monthly" ? month.text : day,clock:clock.text})
    } else if (page === "restore") request({action:"stageSystem",snapshot:picked.snapshot})
    else if (page === "applyRestore") request({action:"applySystem",snapshot:picked.snapshot,stageId:prepared.stageId})
    else if (page === "check") request({action:page})
    else dismiss()
  }

  Process {
    id: worker
    command: ["/usr/bin/python3","-B",root.home + "/.local/lib/omachrono/desktop.py"]
    onStarted: { write(root.pending + "\n"); root.pending = ""; stdinEnabled = false }
    stdout: SplitParser { onRead: text => root.receive(text) }
    onExited: function(code) {
      root.pending = ""
      root.phase = ""
      if (!root.answered) root.errorKey = "operationError"
      if (root.page === "backup" && root.opened) root.dismiss()
      if (!root.opened && (root.errorKey || root.resultText) && ["backup","check","restore","changePassword"].includes(root.task))
        Quickshell.execDetached(["notify-send","OmaChrono",trn.t(root.errorKey || root.resultText)])
    }
  }
  component Ink: Text {
    textFormat: Text.PlainText
    font.family: Style.font.family
    font.pixelSize: Style.font.body
    color: root.ink
    elide: Text.ElideRight
  }
  component Note: Ink {
    width: form.width
    wrapMode: Text.Wrap
    opacity: 0.78
    lineHeight: 1.22
  }
  component Field: TextField {
    width: form.width
    height: root.line
    maximumLength: 512
    onTextEdited: root.errorKey = ""
  }
  component Action: Button {
    height: root.line
    bordered: true
    focusable: true
  }
  component Rule: Rectangle {
    width: form.width
    height: 1
    color: Qt.alpha(root.ink,0.19)
  }

  OverlayWindow {
    id: win
    shown: root.opened && root.page !== "backup" && root.phase !== "authorizing"
    WlrLayershell.namespace: "omachrono"
    Rectangle { anchors.fill: parent; color: Commons.Color.menu.scrim }
    MouseArea { anchors.fill: parent; onClicked: { if (!root.restoring && root.page !== "applyRestore") root.dismiss() } }
    BorderSurface {
      id: card
      anchors.centerIn: parent
      width: Math.min(Style.space(504),win.width - 2 * Style.gapsOut)
      height: form.implicitHeight + contentTopInset + contentBottomInset
      radius: Style.cornerRadius
      color: Commons.Color.menu.background
      borderSpec: Border.surfaceSpec("menu","border",root.edge,Style.space(2))
      padding: Style.spacing.panelPadding
      MouseArea { anchors.fill: parent; onClicked: {} }
      Column {
        id: form
        x: card.contentLeftInset; y: card.contentTopInset
        width: card.width - card.contentLeftInset - card.contentRightInset
        spacing: root.gap
        Keys.onEscapePressed: root.back()
        LayoutMirroring.enabled: Commons.I18n.rightToLeft
        LayoutMirroring.childrenInherit: true
        Item {
          width: form.width; height: heading.implicitHeight + Style.space(6)
          Ink { id: heading; anchors.verticalCenter: parent.verticalCenter; width: parent.width-(refreshHistory.visible ? refreshHistory.width : brand.width)-root.gap
            text: trn.t(root.installing ? root.phase + "Title" : root.page); font.pixelSize: Style.font.heading; font.bold: true }
          PanelActionButton {
            id: refreshHistory
            visible: root.page === "history" && !worker.running
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            focusable: true
            iconText: "󰑐"
            tooltipText: trn.t("refresh")
            onClicked: root.open("list")
          }
          Ink { id: brand; visible: root.page !== "history"; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
            text: "󰔟  OmaChrono"; opacity: 0.65 }
        }
        Rule {}
        Note { visible: worker.running && !root.installing; text: trn.t(root.phase || (root.task === "scan" ? "scan" : "working")) }
        Column {
          visible: root.installing
          width: form.width; spacing: root.gap
          Row {
            width: form.width; spacing: root.gap
            Ink {
              width: parent.width - timeLabel.width - root.gap
              text: root.currentApp || trn.t("gettingApps")
              elide: Text.ElideMiddle
            }
            Ink {
              id: timeLabel
              text: (root.appIndex ? trn.t("appIndex").arg(root.appIndex).arg(root.appTotal) + "   " : "")
                    + Math.floor(root.elapsed / 60) + ":" + String(root.elapsed % 60).padStart(2, "0")
            }
          }
          Rectangle {
            width: form.width; height: Style.space(5); color: Qt.alpha(root.ink,0.18)
            clip: true
            Rectangle {
              height: parent.height; color: root.ink
              width: root.appTotal ? parent.width * Math.max(0,root.appIndex-1) / root.appTotal : 0
            }
            Rectangle {
              height: parent.height; width: root.appIndex ? parent.width / root.appTotal : parent.width
              x: width * Math.max(0,root.appIndex-1)
              clip: true; color: "transparent"
              Rectangle {
                id: shine; height: parent.height; width: parent.width * 0.42; color: root.ink
                NumberAnimation on x {
                  from: -shine.width; to: shine.parent.width; duration: 1200
                  running: root.installing; loops: Animation.Infinite
                }
              }
            }
          }
        }
        Column {
          width: form.width; spacing: root.gap
          visible: root.restoring && root.phase==="downloading" && root.fraction >= 0
          Rectangle {
            width: form.width; height: Style.space(5); color: Qt.alpha(root.ink,0.18)
            Rectangle { height: parent.height; width: parent.width * Math.max(0,root.fraction); color: root.ink }
          }
          Ink { text: Math.round(Math.max(0,root.fraction)*100) + "%    " + trn.t("files").arg(root.files) }
        }
        Column {
          id: content
          visible: !worker.running
          spacing: root.gap
          width: form.width
          Column {
            width: form.width
            visible: root.page === "settings"
            spacing: root.gap
            Action { width: form.width; leftAlign: true; iconText:"󰋊"; text:trn.t("change"); onClicked:root.open("add") }
            Action { width: form.width; leftAlign: true; iconText:"󰌆"; text:trn.t("changePassword"); onClicked:root.show("changePassword") }
            Action { width: form.width; leftAlign: true; iconText:"󰳈"; text:trn.t("check"); onClicked:root.open("check") }
          }
          Action { visible: root.page==="settings"; width:form.width; leftAlign:true; iconText:"󰋚"; text:trn.t("report"); onClicked:root.request({action:"restoreReport"}) }
          Note { visible: root.page === "add" && root.requiredBytes>0; text: trn.t("needed").arg(root.formatSize(root.requiredBytes)) }
          Note { visible: root.page === "add" && !root.discovered; text: trn.t("noBonjour") }
          Note { visible: root.page === "history" && !root.rows.length && !root.errorKey; text: trn.t("empty") }
          ListView {
            id: list
            visible: (root.page === "add" || root.page === "history") && count > 0
            width: form.width
            height: Math.min(contentHeight,Style.space(352), Math.max(Style.space(80),win.height-Style.space(280)))
            clip: true; boundsBehavior: Flickable.StopAtBounds
            model: root.rows
            section.property: "group"
            section.delegate: Item {
              required property string section
              width: list.width
              height: root.page === "add" ? Style.space(30) : 0
              Ink { anchors.verticalCenter: parent.verticalCenter; visible: parent.height>0; text: trn.t(parent.section || "local"); font.bold: true }
            }
            Keys.onSpacePressed: if (root.page === "history") root.selectRow(root.rows[currentIndex])
            Keys.onReturnPressed: root.selectRow(root.rows[currentIndex])
            Keys.onEnterPressed: root.selectRow(root.rows[currentIndex])
            Keys.onEscapePressed: root.back()
            delegate: Rectangle {
              id: entry
              required property int index
              required property var modelData
              readonly property var rowData: modelData
              width: list.width; height: root.line + Style.space(3)
              radius: Style.cornerRadius
              opacity: rowData.short ? 0.53 : 1
              readonly property bool chosen: root.page === "history" && !!rowData.snapshot && root.picked.snapshot === rowData.snapshot
              color: chosen ? Style.selectedFill : hover.containsMouse || (list.activeFocus && list.currentIndex===index) ? Style.hoverFill : "transparent"
              Ink {
                id: symbol; anchors.left: parent.left; anchors.leftMargin: root.gap; anchors.verticalCenter: parent.verticalCenter
                font.pixelSize: Style.font.icon
                text: entry.rowData.stamp ? (entry.chosen ? "✓" : "○") : entry.rowData.group==="network" ? "󰒋" : "󰋊"
              }
              Ink {
                anchors.left: symbol.right; anchors.leftMargin: root.gap
                anchors.right: detail.left; anchors.rightMargin: root.gap
                anchors.verticalCenter: parent.verticalCenter
                elide: Text.ElideMiddle
                text: entry.rowData.stamp ? root.dateLabel(entry.rowData) : String(entry.rowData.name).slice(0,512)
              }
              Ink {
                id: detail; anchors.right: parent.right; anchors.rightMargin: root.gap
                anchors.verticalCenter: parent.verticalCenter; opacity: 0.72
                width: Math.min(implicitWidth, list.width*0.46)
                text: {
                  const d = entry.rowData
                  if (d.stamp) return String(d.name)
                  if (d.short) return trn.t("short").arg(root.formatSize(d.short))
                  if (d.existing) return trn.t("existing")
                  if (d.kind==="mounted") return trn.t("free").arg(root.formatSize(d.free))
                  if (d.kind==="mount") return root.formatSize(d.size)+" · "+trn.t("mount")
                  return trn.t(d.kind)
                }
              }
              MouseArea {
                id: hover; anchors.fill: parent; hoverEnabled: true
                enabled: !entry.rowData.short
                cursorShape: Qt.PointingHandCursor
                onClicked: root.selectRow(entry.rowData)
              }
            }
          }
          Action {
            visible: root.page==="add"; width: form.width; iconText: "󰌘"; text: trn.t("manual")
            onClicked: { address.clear(); user.clear(); root.show("networkLogin") }
          }
          Note { visible: root.page==="reconnect"; text: user.text + " · " + address.text }
          Field { id: address; visible: root.page==="networkLogin"; placeholderText: trn.t("address"); onAccepted:user.forceActiveFocus() }
          Field { id: user; visible: address.visible; placeholderText: trn.t("user"); onAccepted:pass.forceActiveFocus() }
          Ink { visible: ["create","unlock"].includes(root.page); width: form.width; text: root.target.name || ""; font.bold: true }
          Note { visible: ["create","unlock","check"].includes(root.page); text: visible ? trn.t(root.page+"Note") : "" }
          Note { visible: root.page==="changePassword"; text:trn.t("changeNote") }
          Field { id:oldPass; visible:root.page==="changePassword"; password:true; placeholderText:trn.t("oldPassword"); onAccepted:pass.forceActiveFocus() }
          Field {
            id: pass; visible: ["create","unlock","networkLogin","reconnect","password","changePassword"].includes(root.page)
            password:true; placeholderText: trn.t(["networkLogin","reconnect"].includes(root.page) ? "netPass":root.page==="changePassword" ? "newPassword":"pass")
            onAccepted: { if(repeatPass.visible) repeatPass.forceActiveFocus(); else root.submit() }
          }
          Field { id:repeatPass; visible: ["create","changePassword"].includes(root.page); password:true; placeholderText:trn.t("again"); onAccepted:root.submit() }
          Note { visible: root.page==="networkLogin"; text:trn.t("netNote") }
          Item {
            visible: ["create","unlock"].includes(root.page); width:form.width; height:root.line
            Ink { anchors.verticalCenter:parent.verticalCenter; text:trn.t("remember") }
            ToggleSwitch { anchors.verticalCenter:parent.verticalCenter; anchors.right:parent.right; checked:root.remember; onToggled:root.remember=!root.remember }
          }
          Column {
            visible: root.page==="schedule"; width:form.width; spacing:root.gap
            Dropdown {
              width:form.width; showLabel:false; value:root.kind
              options:["off","hourly","daily","weekly","monthly"].map(k=>({value:k,label:trn.t(k)}))
              onChanged:v=>root.selectKind(v, "")
            }
            Column {
              id:timed; width:form.width; spacing:root.gap; visible:["daily","weekly","monthly"].includes(root.kind)
              Dropdown {
                visible:root.kind==="weekly"; width:form.width; showLabel:false; value:root.day
                options:root.days.map((v,i)=>({value:v,label:trn.t("weekdays").split(",")[i]}))
                onChanged:v=>root.day=v
              }
              Field { id:month; visible:root.kind==="monthly"; placeholderText:trn.t("monthDay"); maximumLength:2 }
              Field { id:clock; placeholderText:trn.t("clock"); maximumLength:5; onAccepted:root.submit() }
            }
            Note { visible: root.kind!=="off"; text:trn.t("scheduleNote") }
          }
          Ink {
            visible:root.page === "restore"
            width: form.width
            text:root.dateLabel(root.picked) + "   " + (root.picked.name || "")
            font.bold:true
          }
          Column {
            visible: root.page === "restore"
            width: form.width
            spacing: root.gap
            Ink { text: trn.t("scopeTitle"); font.bold: true }
            Column {
              width: form.width
              spacing: Style.space(4)
              Repeater {
                model: ["scopeHome", "scopeData", "scopeRegion", "scopeApps"]
                delegate: Row {
                  required property string modelData
                  width: form.width
                  spacing: root.gap
                  Ink { id: bullet; text: "•"; opacity: 0.65 }
                  Note { width: form.width - bullet.width - root.gap; text: trn.t(modelData) }
                }
              }
            }
            Rule {}
            Note { text: trn.t("restoreNote") }
          }
          Column {
            visible: root.page === "applyRestore" && skippedList.count > 0
            width: form.width
            spacing: root.gap
            Ink { text: trn.t("manualApps"); font.bold: true }
            ListView {
              id: skippedList
              width: form.width
              height: Math.min(count, 7) * Style.space(26)
              clip: true
              model: root.prepared.skipped || []
              delegate: Ink {
                required property string modelData
                width: skippedList.width
                height: Style.space(26)
                text: "•  " + modelData
                verticalAlignment: Text.AlignVCenter
              }
            }
          }
          Note {
            visible: root.page === "failure" && root.failureTime > 0
            text: new Date(root.failureTime).toLocaleString(Qt.locale(Commons.I18n.formatLocale), "dd MMM yyyy · HH:mm")
          }
          Note { visible:root.page==="failure"; opacity:1; font.bold:true; text:trn.t("reason_" + root.failureReason) }
          Note { visible:root.page==="failure"; text:trn.t("help_" + root.failureReason) }
          Ink { visible: root.page==="report"; text:trn.t(root.report.status==="restored" ? "restoredDesktop" : root.report.status || "noReport"); font.bold:true }
          Note { visible: root.page==="report" && !!root.report.status
            text: trn.t(root.report.same_boot ? "sameBoot" : "changedBoot") + "\n" +
                  trn.t("skippedApps").arg((root.report.skipped || []).join(", ").slice(0,420) || "—") }
          Note { visible:root.page==="done"; text:root.resultText ? trn.t(root.resultText) : "" }
          Note { visible:root.page==="done" && root.outputPath!==""; text:root.outputPath }
        }
        Note { visible:!!root.errorKey; opacity:1; color:Commons.Color.urgent; text:root.errorKey ? trn.t(root.errorKey) : "" }
        Rule { visible: !root.restoring }
        Row {
          visible: !root.restoring
          spacing:root.gap
          Action {
            visible:!["done","settings","failure","report"].includes(root.page) || worker.running
            width:worker.running ? form.width : (form.width-root.gap)/2
            text:trn.t(worker.running ? "hide" : root.page==="applyRestore" ? "cancelStage" : ["networkLogin","restore","create","unlock"].includes(root.page) ? "back" : "close")
            onClicked:root.back()
          }
          Action {
            visible:!worker.running
            width:["settings","done","failure","report"].includes(root.page) ? form.width : (form.width-root.gap)/2
            enabled: root.page !== "history" || !!root.picked.snapshot
            opacity: enabled ? 1 : 0.42
            selected: enabled
            text:trn.t(({add:"refresh",history:"chooseRestore",restore:"prepareSystem",applyRestore:"switchHome",networkLogin:"connect",reconnect:"connect",password:"continue",schedule:"save",changePassword:"savePassword",settings:"close",failure:"close",report:"close",done:"close"})[root.page] || root.page)
            onClicked: {
              if (root.page==="add") root.request({action:"scan"})
              else root.submit()
            }
          }
        }
      }
    }
  }
}
