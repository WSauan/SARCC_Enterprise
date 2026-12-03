import ipaddress
import json
import os
import re
import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QFont, QTextCursor
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QSizePolicy,
    QSystemTrayIcon,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
)

from core.config import CATEGORY_TIMEOUTS, get_notification_mode, set_notification_mode
from core.credential_store import CredentialStore
from core.remote_connection import RemoteConnectionManager
from core.task_queue import TaskQueueManager
from core.text_utils import fix_mojibake
from domain.services.script_service import ScriptService
from gui.dialogs.dialogs import CredentialDialog
from gui.views.base_view import BaseView, read_text_file_safe
from gui.widgets.ui_components import ActionButton, SecondaryButton, StandardTable
from infrastructure.repositories.script_repository import ScriptRepository

_qt_signal: Any = pyqtSignal

STYLE_INPUT_PAD_10 = "padding: 0 10px;"
STYLE_BTN_DISCOVER_ACTIVE = (
    "background-color: #4a90e2; color: white; padding: 0 14px; font-weight: bold; border-radius: 4px;"
)
STYLE_BTN_DISCOVER_CANCEL = (
    "background-color: #d9534f; color: white; padding: 0 14px; font-weight: bold; border-radius: 4px;"
)
LBL_AVISO = "Aviso"
LBL_ACAO_REMOTA = "Ação Remota"
LBL_CONCLUIDO = "Concluído"
DEFAULT_SUBNET_CIDR = ".".join(["192", "168", "0", "0"]) + "/24"


def parse_targets_string(raw_text: str) -> list[str]:
    if not raw_text:
        return []
    cleaned = raw_text.lstrip("\ufeff")
    tokens = re.split(r"[\n,;]+", cleaned)
    valid = []
    for t in tokens:
        host = t.strip().upper()
        if host:
            valid.append(host)
    return list(dict.fromkeys(valid))


def expand_subnet_range(spec: str) -> list[str]:
    raw = (spec or "").strip()
    if not raw:
        return []
    if "/" in raw:
        net = ipaddress.ip_network(raw, strict=False)
        return [str(ip) for ip in list(net.hosts())[:254]]
    m = re.match(r"^(\d{1,3}(?:\.\d{1,3}){3})\s*-\s*(\d{1,3})$", raw)
    if m:
        base_ip = ipaddress.ip_address(m.group(1))
        end_octet = int(m.group(2))
        parts = str(base_ip).split(".")
        start_octet = int(parts[3])
        if 0 <= start_octet <= 254 and 0 <= end_octet <= 254 and start_octet <= end_octet:
            return [f"{parts[0]}.{parts[1]}.{parts[2]}.{i}" for i in range(start_octet, end_octet + 1)][:254]
    return []


def _resolve_hostname_for_ip(ip_str: str) -> str:
    try:
        fqdn = socket.gethostbyaddr(ip_str)[0]
        short_name = fqdn.split(".")[0].strip().upper()
        if short_name and short_name != ip_str:
            return short_name
    except Exception:
        pass
    return ip_str.strip().upper()


def _ip_in_subnet(ip_str: str, subnet_spec: str) -> bool:
    raw = (subnet_spec or "").strip()
    if not raw or not ip_str:
        return True
    try:
        ip_obj = ipaddress.ip_address(ip_str.strip())
    except ValueError:
        return False
    if "/" in raw:
        try:
            net = ipaddress.ip_network(raw, strict=False)
            return ip_obj in net
        except ValueError:
            return False
    range_ips = expand_subnet_range(raw)
    return str(ip_obj) in set(range_ips)


def _resolve_host_ip(rec: dict) -> tuple[str, str]:
    name = rec["name"]
    ip = rec.get("ip", "")
    if ip:
        return name, ip
    try:
        return name, socket.gethostbyname(name)
    except Exception:
        return name, ""


class HostDiscoveryWorker(QThread):
    finished = _qt_signal(list, dict, str)

    def __init__(self, mode: str, query: str = "", subnet_filter: str = ""):
        super().__init__()
        self.mode = mode
        self.query = query
        self.subnet_filter = subnet_filter
        self.is_cancelled = False

    @staticmethod
    def _parse_ad_records(raw_out: str) -> list[dict]:
        if not raw_out:
            return []
        parsed = json.loads(raw_out)
        items = parsed if isinstance(parsed, list) else [parsed]
        records: list[dict] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            name = str(item.get("Name") or "").strip().upper()
            ip = str(item.get("IPv4Address") or "").strip()
            if name:
                records.append({"name": name, "ip": ip})
        return records

    def _query_ad_computers(self, name_filter: str) -> list[dict]:
        filtro = (name_filter or "*").replace("'", "").strip()
        ps_cmd = (
            "try { "
            "  if (Get-Command Get-ADComputer -ErrorAction SilentlyContinue) { "
            f"    Get-ADComputer -Filter \"Name -like '{filtro}'\" -Properties IPv4Address | "
            "      Select-Object Name, IPv4Address | ConvertTo-Json -Compress "
            "  } else { "
            f"    & dsquery computer -name \"{filtro}\" -limit 200 2>$null | "
            "      ForEach-Object { [PSCustomObject]@{ Name = (($_ -split ',')[0] -replace '^\"CN=',''); IPv4Address = '' } } | "
            "      ConvertTo-Json -Compress "
            "  } "
            "} catch { '[]' }"
        )
        try:
            proc = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
                capture_output=True, text=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW
            )
            if self.is_cancelled:
                return []
            return self._parse_ad_records((proc.stdout or "").strip())
        except Exception:
            return []

    def _probe_single_ip(self, conn: RemoteConnectionManager, ip_str: str) -> tuple[str, str] | None:
        if self.is_cancelled:
            return None
        probe = conn.probe_host(ip_str, port_timeout=0.35)
        if self.is_cancelled:
            return None
        if probe["reachable"] or probe["ping_ok"]:
            return _resolve_hostname_for_ip(ip_str), ip_str
        return None

    def _discover_subnet_hosts(self, conn: RemoteConnectionManager) -> tuple[list[str], dict[str, str], str]:
        ips = expand_subnet_range(self.query)
        if not ips:
            return [], {}, "Informe uma sub-rede válida (ex: 10.8.128.0/24 ou 10.8.128.1-30)."

        host_to_ip: dict[str, str] = {}
        ordered_targets: list[str] = []
        workers = min(24, max(4, len(ips)))

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(self._probe_single_ip, conn, ip_str) for ip_str in ips]
            for fut in futures:
                if self.is_cancelled:
                    return [], {}, ""
                res = fut.result()
                if res is None:
                    continue
                h_name, h_ip = res
                host_to_ip[h_name] = h_ip
                if h_name not in ordered_targets:
                    ordered_targets.append(h_name)

        return ordered_targets, host_to_ip, ""

    def _check_ad_record_in_subnet(self, rec: dict) -> tuple[str, str] | None:
        if self.is_cancelled:
            return None
        name, ip = _resolve_host_ip(rec)
        if ip and _ip_in_subnet(ip, self.subnet_filter):
            return name, ip
        return None

    def _discover_ad_in_subnet(self, ad_records: list[dict]) -> tuple[list[str], dict[str, str], str]:
        if not self.subnet_filter.strip():
            return [], {}, "Informe a sub-rede para filtrar os computadores do AD."

        host_to_ip: dict[str, str] = {}
        ordered_targets: list[str] = []
        workers = min(16, max(2, len(ad_records)))

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(self._check_ad_record_in_subnet, rec) for rec in ad_records]
            for fut in futures:
                if self.is_cancelled:
                    return [], {}, ""
                res = fut.result()
                if res is None:
                    continue
                h_name, h_ip = res
                host_to_ip[h_name] = h_ip
                if h_name not in ordered_targets:
                    ordered_targets.append(h_name)

        return ordered_targets, host_to_ip, ""

    def _collect_all_ad_hosts(self, ad_records: list[dict]) -> tuple[list[str], dict[str, str], str]:
        host_to_ip: dict[str, str] = {}
        ordered_targets: list[str] = []
        for rec in ad_records:
            if self.is_cancelled:
                return [], {}, ""
            h_name = rec["name"]
            if rec.get("ip"):
                host_to_ip[h_name] = rec["ip"]
            if h_name not in ordered_targets:
                ordered_targets.append(h_name)
        return ordered_targets, host_to_ip, ""

    def run(self):
        conn = RemoteConnectionManager()
        if self.mode == "subnet":
            targets, ip_map, err = self._discover_subnet_hosts(conn)
            if not self.is_cancelled:
                self.finished.emit(targets, ip_map, err)
            return

        ad_records = self._query_ad_computers(self.query or "*")
        if self.is_cancelled:
            return

        if self.mode == "ad_subnet":
            targets, ip_map, err = self._discover_ad_in_subnet(ad_records)
        else:
            targets, ip_map, err = self._collect_all_ad_hosts(ad_records)

        if not self.is_cancelled:
            self.finished.emit(targets, ip_map, err)


class BatchPingWorker(QThread):
    finished = _qt_signal(list, list)

    def __init__(self, targets: list[str]):
        super().__init__()
        self.targets = targets

    def run(self):
        conn = RemoteConnectionManager()

        def _check(host: str) -> tuple[str, bool]:
            probe = conn.probe_host(host, port_timeout=0.7)
            if probe["reachable"] or probe["ping_ok"]:
                return host, True
            return host, conn.ping_host(host, timeout_ms=500)

        online = []
        offline = []
        workers = min(16, max(2, len(self.targets)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for host, is_up in pool.map(_check, self.targets):
                if is_up:
                    online.append(host)
                else:
                    offline.append(host)

        self.finished.emit(online, offline)


class AgentPresenceWorker(QThread):
    finished = _qt_signal(list, list, str, bool)

    AGENT_PROBES = {
        "Zabbix Agent 2": (
            "if (Get-Service -Name 'Zabbix Agent 2' -ErrorAction SilentlyContinue) { 'INSTALLED' } "
            "elseif (Test-Path 'C:\\Program Files\\Zabbix Agent 2\\zabbix_agent2.exe') { 'INSTALLED' } "
            "elseif (Test-Path 'C:\\Program Files (x86)\\Zabbix Agent 2\\zabbix_agent2.exe') { 'INSTALLED' } "
            "else { 'MISSING' }"
        ),
        "GLPI Agent": (
            "if (Get-Service -Name 'glpi-agent' -ErrorAction SilentlyContinue) { 'INSTALLED' } "
            "elseif (Test-Path 'C:\\Program Files\\GLPI-Agent\\glpi-agent.bat') { 'INSTALLED' } "
            "elseif (Test-Path 'C:\\Program Files (x86)\\GLPI-Agent\\glpi-agent.bat') { 'INSTALLED' } "
            "else { 'MISSING' }"
        ),
        "UltraVNC Server": (
            "if (Get-Service -Name 'uvnc_service' -ErrorAction SilentlyContinue) { 'INSTALLED' } "
            "elseif (Test-Path 'C:\\Program Files\\uvnc bvba\\UltraVNC\\winvnc.exe') { 'INSTALLED' } "
            "elseif (Test-Path 'C:\\Program Files (x86)\\uvnc bvba\\UltraVNC\\winvnc.exe') { 'INSTALLED' } "
            "else { 'MISSING' }"
        ),
        "DesktopInfo": (
            "if (Test-Path 'C:\\Program Files\\DesktopInfo\\DesktopInfoHUL.exe') { 'INSTALLED' } "
            "elseif (Test-Path 'C:\\DesktopInfo\\DesktopInfo64.exe') { 'INSTALLED' } "
            "elseif (Test-Path 'C:\\DesktopInfo\\DesktopInfo.exe') { 'INSTALLED' } "
            "else { 'MISSING' }"
        ),
    }

    def __init__(self, targets: list[str], agent_name: str, keep_missing: bool = True):
        super().__init__()
        self.targets = targets
        self.agent_name = agent_name
        self.keep_missing = keep_missing

    def _has_agent(self, conn: RemoteConnectionManager, host: str) -> bool:
        probe_cmd = self.AGENT_PROBES.get(self.agent_name)
        if not probe_cmd:
            return False
        res = conn.execute_script(host, probe_cmd, timeout_seconds=25)
        out = str(res.get("log_saida") or "").upper()
        return "INSTALLED" in out

    def run(self):
        conn = RemoteConnectionManager()
        kept: list[str] = []
        skipped: list[str] = []

        def _evaluate(host: str) -> tuple[str, bool]:
            installed = self._has_agent(conn, host)
            should_keep = (not installed) if self.keep_missing else installed
            return host, should_keep

        workers = min(12, max(2, len(self.targets)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for host, should_keep in pool.map(_evaluate, self.targets):
                if should_keep:
                    kept.append(host)
                else:
                    skipped.append(host)

        self.finished.emit(kept, skipped, self.agent_name, self.keep_missing)


class ExecutionView(BaseView):
    def _get_credentials(self):
        cached = getattr(self.main_window, "get_cached_credentials", None)
        if cached:
            creds = cached()
            if creds:
                return creds
        saved = CredentialStore.load()
        if saved:
            setter = getattr(self.main_window, "set_cached_credentials", None)
            if setter:
                setter(saved["user"], saved["pass"])
            return saved
        dominio = os.environ.get("USERDOMAIN", "")
        usuario = os.environ.get("USERNAME", "")
        user_str = f"{dominio}\\{usuario}"
        dlg = CredentialDialog(user_display=user_str, has_saved=False, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        senha = dlg.password
        if not senha:
            return None
        if dlg.remember:
            CredentialStore.save(user_str, senha)
        setter = getattr(self.main_window, "set_cached_credentials", None)
        if setter:
            setter(user_str, senha)
        return {"user": user_str, "pass": senha, "vnc_pass": senha}

    def __init__(self, main_window_ref=None):
        super().__init__(main_window_ref)
        self.queue_manager = getattr(main_window_ref, "queue_manager", None) or TaskQueueManager(max_threads=10)
        self.script_repo = ScriptRepository()
        self.script_service = ScriptService(self.script_repo)
        self.discovered_host_ips: dict[str, str] = {}
        self.is_discovering = False
        self._lote_total = 0
        self._lote_concluidos = 0
        self._lote_sucessos = 0
        self._lote_falhas = 0
        self._last_finished_script = None
        self._last_finished_target = None
        self._last_finished_status = None
        self._setup_ui()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(15)

        title = QLabel("Central de Comando Remoto (Lote de Scripts)")
        title.setStyleSheet("font-size: 24px; font-weight: bold; color: #4a90e2;")
        main_layout.addWidget(title)

        target_group = QGroupBox("Computadores Alvo")
        target_layout = QHBoxLayout(target_group)
        target_layout.setContentsMargins(15, 20, 15, 15)

        self.target_input = QLineEdit()
        self.target_input.setFixedHeight(32)
        self.target_input.setPlaceholderText("Ex: HUL-WK-... ou 10.8.128....")
        self.target_input.setStyleSheet(STYLE_INPUT_PAD_10)
        self.target_input.textChanged.connect(self._force_uppercase)

        self.btn_discover_targets = ActionButton("🔎 Descobrir Alvos", variant="primary")
        self.btn_discover_targets.setToolTip("Varre faixa de sub-rede, consulta AD ou combina AD + Sub-rede (priorizando o nome do host)")
        self.btn_discover_targets.clicked.connect(self.discover_targets)

        self.btn_filter_online = ActionButton("📡 Filtrar Online (Ping)", variant="success")
        self.btn_filter_online.setToolTip("Testa os alvos em paralelo e mantém apenas os que respondem na rede")
        self.btn_filter_online.clicked.connect(self.filter_online_targets)

        self.btn_filter_agent = ActionButton("🛡️ Filtrar por Agente", variant="warning")
        self.btn_filter_agent.setToolTip("Verifica remotamente se o agente está instalado para manter ou excluir hosts")
        self.btn_filter_agent.clicked.connect(self.filter_targets_by_agent)

        self.btn_import_targets = ActionButton("📂 Importar Lista (.txt)", variant="info")
        self.btn_import_targets.clicked.connect(self.import_targets_from_file)

        self.btn_clear_targets = ActionButton("🗑️ Limpar Alvos", variant="danger")
        self.btn_clear_targets.clicked.connect(self.target_input.clear)

        target_layout.addWidget(QLabel("Computador Alvo:"))
        target_layout.addWidget(self.target_input, stretch=1)
        target_layout.addWidget(self.btn_discover_targets)
        target_layout.addWidget(self.btn_filter_online)
        target_layout.addWidget(self.btn_filter_agent)
        target_layout.addWidget(self.btn_import_targets)
        target_layout.addWidget(self.btn_clear_targets)

        target_group.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        main_layout.addWidget(target_group)

        script_group = QGroupBox("Execução de Scripts (Biblioteca)")
        script_vlayout = QVBoxLayout(script_group)
        script_vlayout.setContentsMargins(15, 20, 15, 15)
        script_vlayout.setSpacing(10)

        row1 = QHBoxLayout()
        row1.setSpacing(10)

        self.inp_filter_scripts = QLineEdit()
        self.inp_filter_scripts.setFixedHeight(32)
        self.inp_filter_scripts.setPlaceholderText("🔍 Filtrar scripts por nome...")
        self.inp_filter_scripts.setStyleSheet(STYLE_INPUT_PAD_10)
        self.inp_filter_scripts.textChanged.connect(lambda text: self._filtrar_scripts(self.inp_filter_scripts.text()))
        row1.addWidget(self.inp_filter_scripts, stretch=1)

        self.btn_select_all_scripts = SecondaryButton("☑ Marcar Visíveis")
        self.btn_select_all_scripts.clicked.connect(lambda: self._toggle_all_scripts(True))
        row1.addWidget(self.btn_select_all_scripts)

        self.btn_clear_scripts = SecondaryButton("☐ Desmarcar Todos")
        self.btn_clear_scripts.clicked.connect(lambda: self._toggle_all_scripts(False))
        row1.addWidget(self.btn_clear_scripts)

        self.btn_reload = SecondaryButton("↻ Recarregar")
        self.btn_reload.clicked.connect(self.carregar_scripts_do_banco)
        row1.addWidget(self.btn_reload)

        script_vlayout.addLayout(row1)

        self.list_scripts = QListWidget()
        self.list_scripts.setMinimumHeight(140)
        self.list_scripts.setMaximumHeight(220)
        self.list_scripts.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.list_scripts.setStyleSheet(
            "QListWidget { font-size: 13px; padding: 4px; border: 1px solid #444; border-radius: 4px; } "
            "QListWidget::item { padding: 4px 6px; } "
            "QListWidget::item:hover { background-color: rgba(74, 144, 226, 0.1); }"
        )
        self.list_scripts.itemChanged.connect(self._atualizar_contador_scripts)
        script_vlayout.addWidget(self.list_scripts)

        row3 = QHBoxLayout()
        row3.setSpacing(10)

        self.lbl_scripts_count = QLabel("0 script(s) selecionado(s)")
        self.lbl_scripts_count.setStyleSheet("color: #888; font-style: italic; font-size: 12px;")
        row3.addWidget(self.lbl_scripts_count)
        row3.addStretch()

        self.btn_execute = ActionButton("▶ Executar Selecionados", variant="primary")
        self.btn_execute.setMinimumWidth(220)
        self.btn_execute.clicked.connect(self.start_script_execution)
        row3.addWidget(self.btn_execute)

        script_vlayout.addLayout(row3)
        main_layout.addWidget(script_group)

        bottom_layout = QHBoxLayout()
        bottom_layout.setSpacing(15)

        table_group = QGroupBox("Acompanhamento do Lote de Execuções")
        table_layout = QVBoxLayout(table_group)
        table_layout.setContentsMargins(15, 20, 15, 15)

        header_lote = QHBoxLayout()
        header_lote.addStretch()

        header_lote.addWidget(QLabel("Notificações:"))
        self.cmb_notify_mode = QComboBox()
        self.cmb_notify_mode.setFixedHeight(32)
        self.cmb_notify_mode.addItems(["A cada script", "Apenas no fim do lote", "Apenas em falhas"])
        self.cmb_notify_mode.setStyleSheet(STYLE_INPUT_PAD_10)
        self.cmb_notify_mode.currentTextChanged.connect(self._change_notification_mode)
        header_lote.addWidget(self.cmb_notify_mode)

        self.btn_remove_selected = ActionButton("🗑️ Remover Selecionados", variant="danger")
        self.btn_remove_selected.clicked.connect(self.remove_selected_rows)
        header_lote.addWidget(self.btn_remove_selected)

        self.btn_clear_table = SecondaryButton("🧹 Limpar Concluídos")
        self.btn_clear_table.clicked.connect(self.clear_finished_rows)
        header_lote.addWidget(self.btn_clear_table)

        table_layout.addLayout(header_lote)

        self.table = StandardTable(0, 7)
        self.table.setHorizontalHeaderLabels(["Computador Alvo", "Operação", "Início", "Fim", "Status Atual", "Resumo da Execução", "Ações"])
        header = self.table.horizontalHeader()
        if header is not None:
            header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
            header.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
            header.setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setColumnWidth(0, 140)
        self.table.setColumnWidth(1, 150)
        self.table.setColumnWidth(2, 70)
        self.table.setColumnWidth(3, 70)
        self.table.setColumnWidth(4, 110)
        self.table.setColumnWidth(6, 100)
        self.table.setWordWrap(True)
        self.table.itemSelectionChanged.connect(self.refresh_console)
        table_layout.addWidget(self.table)

        bottom_layout.addWidget(table_group, stretch=60)

        console_group = QGroupBox("Console de Saída Detalhada")
        console_layout = QVBoxLayout(console_group)
        console_layout.setContentsMargins(15, 20, 15, 15)

        self.txt_console = QTextEdit()
        self.txt_console.setReadOnly(True)
        self.txt_console.setFont(QFont("Consolas", 10))
        self.txt_console.setStyleSheet("padding: 8px; border: 1px solid #444; border-radius: 4px; line-height: 1.2;")
        console_layout.addWidget(self.txt_console)

        btn_clear_console = ActionButton("🗑 Limpar Console Desta Seleção", variant="danger")
        btn_clear_console.clicked.connect(self.clear_console_data)
        console_layout.addWidget(btn_clear_console, alignment=Qt.AlignmentFlag.AlignRight)

        bottom_layout.addWidget(console_group, stretch=40)
        main_layout.addLayout(bottom_layout, stretch=1)

    @staticmethod
    def _change_notification_mode(text: str):
        mapping = {
            "A cada script": "script",
            "Apenas no fim do lote": "lote",
            "Apenas em falhas": "falha",
        }
        mode = mapping.get(text)
        if mode:
            set_notification_mode(mode)

    def _reset_discover_button(self):
        self.is_discovering = False
        try:
            QApplication.restoreOverrideCursor()
        except Exception:
            pass
        self.btn_discover_targets.setEnabled(True)
        self.btn_discover_targets.setText("🔎 Descobrir Alvos")
        self.btn_discover_targets.setStyleSheet(STYLE_BTN_DISCOVER_ACTIVE)

    def _prompt_discovery_params(self, choice: str) -> tuple[str, str, str] | None:
        if choice.startswith("1."):
            param, ok_p = QInputDialog.getText(
                self, "Filtro Active Directory",
                "Informe o padrão de nome do computador (ex: HUL-WK-* ou *):",
                QLineEdit.EchoMode.Normal, "HUL-WK-*"
            )
            return ("ad", param.strip(), "") if (ok_p and param.strip()) else None

        if choice.startswith("2."):
            param, ok_p = QInputDialog.getText(
                self, "Faixa de Sub-rede",
                f"Informe CIDR (ex: {DEFAULT_SUBNET_CIDR}) ou faixa final:",
                QLineEdit.EchoMode.Normal, DEFAULT_SUBNET_CIDR
            )
            return ("subnet", param.strip(), "") if (ok_p and param.strip()) else None

        param, ok_p = QInputDialog.getText(
            self, "Filtro Active Directory",
            "Informe o padrão de nome no AD (ex: HUL-WK-* ou *):",
            QLineEdit.EchoMode.Normal, "*"
        )
        if not ok_p or not param.strip():
            return None

        sub_val, ok_s = QInputDialog.getText(
            self, "Sub-rede Alvo",
            f"Informe a sub-rede (ex: {DEFAULT_SUBNET_CIDR}):",
            QLineEdit.EchoMode.Normal, DEFAULT_SUBNET_CIDR
        )
        if not ok_s:
            return None
        return ("ad_subnet", param.strip(), sub_val.strip())

    def discover_targets(self):
        """Inicia ou cancela a descoberta por sub-rede, AD ou AD + Sub-rede."""
        if getattr(self, "is_discovering", False):
            worker = getattr(self, "_discovery_worker", None)
            if worker and worker.isRunning():
                worker.is_cancelled = True
            self._reset_discover_button()
            return

        opcoes = [
            "1. Consultar Active Directory (padrão ex: HUL-WK-* ou *)",
            "2. Varredura de Sub-rede (resolve nome do host quando possível)",
            "3. AD + Sub-rede (computadores do AD na sub-rede informada)"
        ]
        escolha, ok = QInputDialog.getItem(
            self, "Descobrir Computadores Alvo",
            "Selecione a origem de descoberta (prioriza o nome do host):",
            opcoes, 0, False
        )
        if not ok or not escolha:
            return

        params = self._prompt_discovery_params(escolha)
        if params is None:
            return
        mode, query, subnet_filter = params

        self.is_discovering = True
        self.btn_discover_targets.setEnabled(True)
        self.btn_discover_targets.setText("⛔ Cancelar Descoberta")
        self.btn_discover_targets.setStyleSheet(STYLE_BTN_DISCOVER_CANCEL)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)

        self._discovery_worker = HostDiscoveryWorker(
            mode=mode, query=query, subnet_filter=subnet_filter
        )
        self._discovery_worker.finished.connect(self._on_discovery_finished)
        self._discovery_worker.start()

    def _on_discovery_finished(self, found: list[str], host_ip_map: dict, err_msg: str):
        worker = getattr(self, "_discovery_worker", None)
        if worker and getattr(worker, "is_cancelled", False):
            self._reset_discover_button()
            return

        self._reset_discover_button()

        if err_msg:
            QMessageBox.warning(self, LBL_AVISO, err_msg)
            return

        if not found:
            QMessageBox.information(self, "Descoberta de Alvos", "Nenhum computador encontrado para o critério informado.")
            return

        if isinstance(host_ip_map, dict):
            self.discovered_host_ips.update(host_ip_map)

        existing = parse_targets_string(self.target_input.text())
        merged = list(dict.fromkeys(existing + found))
        self.target_input.setText(", ".join(merged))
        QMessageBox.information(
            self, "Descoberta Concluída",
            f"{len(found)} host(s) adicionado(s) por nome (total: {len(merged)})."
        )

    def filter_online_targets(self):
        """Testa os alvos em paralelo e mantém no campo apenas os que respondem na rede."""
        targets = self.get_targets()
        if not targets:
            return

        self.btn_filter_online.setEnabled(False)
        self.btn_filter_online.setText("⏳ Testando...")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)

        self._ping_worker = BatchPingWorker(targets)
        self._ping_worker.finished.connect(self._on_batch_ping_finished)
        self._ping_worker.start()

    def _on_batch_ping_finished(self, online: list[str], offline: list[str]):
        QApplication.restoreOverrideCursor()
        self.btn_filter_online.setEnabled(True)
        self.btn_filter_online.setText("📡 Filtrar Online (Ping)")

        self.target_input.setText(", ".join(online))

        if offline:
            preview_on = ", ".join(online[:6]) if online else "Nenhum"
            suffix_on = f" ... (+{len(online) - 6})" if len(online) > 6 else ""
            preview_off = ", ".join(offline[:6])
            suffix_off = f" ... (+{len(offline) - 6})" if len(offline) > 6 else ""
            copy_off = QMessageBox.question(
                self,
                "Filtro de Conectividade Concluído",
                f"Online ({len(online)}): {preview_on}{suffix_on}\n"
                f"Offline / Sem resposta ({len(offline)}): {preview_off}{suffix_off}\n\n"
                "A lista de alvos foi mantida apenas com os hosts online.\n"
                "Deseja copiar a lista de hosts offline para a área de transferência?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if copy_off == QMessageBox.StandardButton.Yes:
                clipboard = QApplication.clipboard()
                if clipboard is not None:
                    clipboard.setText("\n".join(offline))
        else:
            QMessageBox.information(
                self,
                "Filtro de Conectividade Concluído",
                f"Todos os {len(online)} alvo(s) estão acessíveis na rede."
            )

    def filter_targets_by_agent(self):
        """Filtra a lista de alvos verificando remotamente a presença de um agente."""
        targets = self.get_targets()
        if not targets:
            return

        agentes = ["Zabbix Agent 2", "GLPI Agent", "UltraVNC Server", "DesktopInfo"]
        agente, ok_a = QInputDialog.getItem(
            self, "Filtrar por Agente",
            "Selecione o agente ou ferramenta para verificar nos alvos:",
            agentes, 0, False
        )
        if not ok_a or not agente:
            return

        criterios = [
            "Manter apenas SEM o agente (ideal para deploy)",
            "Manter apenas COM o agente instalado",
        ]
        criterio, ok_c = QInputDialog.getItem(
            self, "Critério do Filtro",
            f"Como filtrar os hosts para '{agente}'?",
            criterios, 0, False
        )
        if not ok_c or not criterio:
            return

        keep_missing = criterio.startswith("Manter apenas SEM")
        self.btn_filter_agent.setEnabled(False)
        self.btn_filter_agent.setText("⏳ Verificando...")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)

        self._agent_filter_worker = AgentPresenceWorker(
            targets=targets, agent_name=agente, keep_missing=keep_missing
        )
        self._agent_filter_worker.finished.connect(self._on_agent_filter_finished)
        self._agent_filter_worker.start()

    def _on_agent_filter_finished(self, kept: list[str], skipped: list[str], agente: str, keep_missing: bool):
        QApplication.restoreOverrideCursor()
        self.btn_filter_agent.setEnabled(True)
        self.btn_filter_agent.setText("🛡️ Filtrar por Agente")

        self.target_input.setText(", ".join(kept))
        modo_txt = "sem" if keep_missing else "com"
        QMessageBox.information(
            self,
            "Filtro por Agente Concluído",
            f"Agente: {agente}\n"
            f"Mantidos ({modo_txt} agente): {len(kept)}\n"
            f"Filtrados/removidos: {len(skipped)}",
        )

    def import_targets_from_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Importar Lista de Computadores", "",
            "Text Files (*.txt);;CSV Files (*.csv)"
        )
        if not file_path:
            return
        try:
            content = read_text_file_safe(file_path)
            new_targets = parse_targets_string(content)
            if not new_targets:
                QMessageBox.warning(self, LBL_AVISO, "Nenhum alvo válido encontrado no arquivo selecionado.")
                return

            existing = parse_targets_string(self.target_input.text())
            unique_targets = list(dict.fromkeys(existing + new_targets))
            self.target_input.setText(", ".join(unique_targets))
            QMessageBox.information(
                self, "Sucesso",
                f"{len(unique_targets)} computador(es) carregado(s) na fila com sucesso!"
            )
        except Exception as e:
            QMessageBox.critical(self, "Erro na Importação", f"Falha ao processar o arquivo:\n{e}")

    def format_html(self, text, color="#cccccc"):
        clean = fix_mojibake(str(text))
        safe_text = clean.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>")
        return f"<span style='color: {color}; font-family: Consolas;'>{safe_text}</span><br>"

    def _selected_or_all_rows(self) -> set[int]:
        selected_items = self.table.selectedItems()
        if selected_items:
            return {item.row() for item in selected_items}
        return set(range(self.table.rowCount()))

    def refresh_console(self):
        self.txt_console.clear()
        rows_to_show = self._selected_or_all_rows()
        chunks: list[str] = []
        for row in sorted(rows_to_show):
            item = self.table.item(row, 0)
            if item is not None:
                row_html = item.data(Qt.ItemDataRole.UserRole)
                if row_html:
                    chunks.append(str(row_html))

        self.txt_console.insertHtml("".join(chunks))
        self.txt_console.moveCursor(QTextCursor.MoveOperation.End)

    def clear_console_data(self):
        for r in self._selected_or_all_rows():
            item = self.table.item(r, 0)
            if item is not None:
                item.setData(Qt.ItemDataRole.UserRole, "")
        self.refresh_console()

    def remove_selected_rows(self):
        rows = sorted({item.row() for item in self.table.selectedItems()}, reverse=True)
        for r in rows:
            self.table.removeRow(r)
        self.table.clearSelection()
        self.refresh_console()

    def clear_finished_rows(self):
        rows_to_remove = []
        for r in range(self.table.rowCount()):
            status_item = self.table.item(r, 4)
            status_text = status_item.text().lower() if status_item else ""
            if "executando" not in status_text and "pendente" not in status_text:
                rows_to_remove.append(r)

        for r in sorted(rows_to_remove, reverse=True):
            self.table.removeRow(r)
        self.table.clearSelection()
        self.refresh_console()

    def showEvent(self, event):
        super().showEvent(event)
        self.carregar_scripts_do_banco()
        self.target_input.setFocus()

    def carregar_scripts_do_banco(self):
        """Popula a lista de scripts com checkboxes preservando seleções anteriores."""
        marcados_antes = self._get_selected_script_names()

        self.list_scripts.blockSignals(True)
        self.list_scripts.clear()

        scripts = self.script_repo.list_all()
        if not scripts:
            item = QListWidgetItem("⚠️ Nenhum script na biblioteca.")
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.list_scripts.addItem(item)
            self.list_scripts.blockSignals(False)
            self._atualizar_contador_scripts()
            return

        for s in scripts:
            script_id, nome, descricao, categoria, conteudo = s
            item = QListWidgetItem(f"{nome}")
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            checked_state = Qt.CheckState.Checked if nome in marcados_antes else Qt.CheckState.Unchecked
            item.setCheckState(checked_state)
            item.setData(Qt.ItemDataRole.UserRole, {
                "id": script_id,
                "nome": nome,
                "descricao": descricao,
                "categoria": categoria,
                "conteudo": conteudo,
            })
            tooltip = f"[{categoria or 'Sem categoria'}]"
            if descricao:
                tooltip += f"\n{descricao}"
            item.setToolTip(tooltip)
            self.list_scripts.addItem(item)

        self.list_scripts.blockSignals(False)
        self._atualizar_contador_scripts()
        if self.inp_filter_scripts.text().strip():
            self._filtrar_scripts(self.inp_filter_scripts.text())

    def get_targets(self) -> list[str]:
        targets = parse_targets_string(self.target_input.text())
        if not targets:
            QMessageBox.warning(
                self, LBL_AVISO,
                "Por favor, insira pelo menos um IP ou Hostname na caixa ou faça a importação de uma lista (.txt)."
            )
            return []
        return targets

    def _collect_checked_scripts(self) -> list[dict]:
        selected = []
        for i in range(self.list_scripts.count()):
            item = self.list_scripts.item(i)
            if item is not None and item.checkState() == Qt.CheckState.Checked:
                data = item.data(Qt.ItemDataRole.UserRole)
                if data:
                    selected.append(data)
        return selected

    def start_script_execution(self):
        """Dispara todos os scripts marcados para todos os alvos listados."""
        targets = self.get_targets()
        if not targets:
            return

        scripts_selecionados = self._collect_checked_scripts()
        if not scripts_selecionados:
            QMessageBox.warning(
                self, LBL_AVISO,
                "Selecione pelo menos um script na lista (marque a checkbox)."
            )
            return

        credentials = None
        if self.script_service.any_requires_credentials(scripts_selecionados):
            credentials = self._get_credentials()
            if credentials is None:
                return

        total_tarefas = len(scripts_selecionados) * len(targets)
        nomes = "\n".join(f"  • {s['nome']}" for s in scripts_selecionados[:5])
        if len(scripts_selecionados) > 5:
            nomes += f"\n  ... e mais {len(scripts_selecionados) - 5}"

        alvos_preview = ", ".join(targets[:5])
        alvos_extra = f" ... (+{len(targets) - 5})" if len(targets) > 5 else ""

        reply = QMessageBox.question(
            self, "Confirmar Lote",
            f"Enfileirar {len(scripts_selecionados)} script(s) para {len(targets)} alvo(s)?\n"
            f"Total: {total_tarefas} tarefa(s).\n\n"
            f"Scripts:\n{nomes}\n\n"
            f"Alvos: {alvos_preview}{alvos_extra}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        self._lote_total = total_tarefas
        self._lote_concluidos = 0
        self._lote_sucessos = 0
        self._lote_falhas = 0

        for script in scripts_selecionados:
            categoria_do_script = script.get("categoria", "Outros")
            timeout_categoria = CATEGORY_TIMEOUTS.get(categoria_do_script, 300)
            self.disparar_fila(
                targets,
                script["nome"],
                script["conteudo"],
                credentials=credentials,
                timeout_seconds=timeout_categoria
            )

    def _get_selected_script_names(self) -> set:
        nomes = set()
        for i in range(self.list_scripts.count()):
            item = self.list_scripts.item(i)
            if item is not None and item.checkState() == Qt.CheckState.Checked:
                data = item.data(Qt.ItemDataRole.UserRole)
                if data:
                    nomes.add(data["nome"])
        return nomes

    def _atualizar_contador_scripts(self, *args):
        total = self.list_scripts.count()
        marcados = 0
        for i in range(total):
            item = self.list_scripts.item(i)
            if item is not None and item.checkState() == Qt.CheckState.Checked:
                marcados += 1

        if total == 0:
            self.lbl_scripts_count.setText("0 script(s) selecionado(s)")
        else:
            self.lbl_scripts_count.setText(f"{marcados} de {total} script(s) selecionado(s)")

    def _toggle_all_scripts(self, marcar: bool):
        state = Qt.CheckState.Checked if marcar else Qt.CheckState.Unchecked
        self.list_scripts.blockSignals(True)
        for i in range(self.list_scripts.count()):
            item = self.list_scripts.item(i)
            if item is not None and not item.isHidden() and (item.flags() & Qt.ItemFlag.ItemIsEnabled):
                item.setCheckState(state)
        self.list_scripts.blockSignals(False)
        self._atualizar_contador_scripts()

    def _filtrar_scripts(self, text: str):
        termo = text.strip().lower()
        for i in range(self.list_scripts.count()):
            item = self.list_scripts.item(i)
            if item is None:
                continue
            data = item.data(Qt.ItemDataRole.UserRole)
            if not data:
                continue
            alvo = f"{data['nome']} {data.get('descricao', '')} {data.get('categoria', '')}".lower()
            item.setHidden(termo not in alvo)

    def disparar_fila(self, targets, nome_tarefa, script_content, credentials=None, timeout_seconds=300):
        self.table.setSortingEnabled(False)

        for target in targets:
            row_position = self.table.rowCount()
            self.table.insertRow(row_position)

            item_target = QTableWidgetItem(target)
            item_action = QTableWidgetItem(nome_tarefa)
            item_inicio = QTableWidgetItem("-")
            item_fim = QTableWidgetItem("-")
            item_status = QTableWidgetItem("Pendente (Na fila)")
            item_resume = QTableWidgetItem("Aguardando...")

            for item in [item_target, item_action, item_inicio, item_fim, item_status, item_resume]:
                item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

            log_inicial = self.format_html(f"[{nome_tarefa}] -> Despachando lote para alvo: {target}...\n", "#4a90e2")
            item_target.setData(Qt.ItemDataRole.UserRole, log_inicial)

            self.table.setItem(row_position, 0, item_target)
            self.table.setItem(row_position, 1, item_action)
            self.table.setItem(row_position, 2, item_inicio)
            self.table.setItem(row_position, 3, item_fim)
            self.table.setItem(row_position, 4, item_status)
            self.table.setItem(row_position, 5, item_resume)

            task_id = self.queue_manager.add_task(
                target_pc=target,
                script_name=nome_tarefa,
                script_content=script_content,
                module_name="[Execução] Lote",
                credentials=credentials,
                timeout_seconds=timeout_seconds,
                on_start=lambda t, st=item_status, rs=item_resume, ini=item_inicio: self.update_status_start(t, st, rs, ini),
                on_finish=lambda t, s, d, tgt=item_target, st=item_status, rs=item_resume, fi=item_fim: self.update_status_finish(t, s, d, tgt, st, rs, fi),
                on_error=lambda t, e, tgt=item_target, st=item_status, rs=item_resume, fi=item_fim: self.update_status_error(t, e, tgt, st, rs, fi)
            )

            item_target.setData(Qt.ItemDataRole.UserRole + 1, task_id)

            btn_cancel = ActionButton("⛔ Cancelar", variant="danger")
            btn_cancel.setFixedHeight(24)
            btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_cancel.clicked.connect(lambda checked, tid=task_id: self.cancel_task(tid))
            self.table.setCellWidget(row_position, 6, btn_cancel)

        self.table.setSortingEnabled(True)
        self.refresh_console()

    def cancel_task(self, task_id):
        """Sinaliza para o TaskQueueManager que a tarefa deve ser cancelada."""
        reply = QMessageBox.question(
            self, "Cancelar Tarefa",
            "Deseja realmente cancelar esta execução?\n\n"
            "O processo remoto poderá ser abortado no alvo.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            if self.queue_manager.cancel_task(task_id):
                QMessageBox.information(self, "Cancelado", "A tarefa foi sinalizada para cancelamento.")
            else:
                QMessageBox.warning(self, LBL_AVISO, "Tarefa não encontrada ou já finalizada.")

    def update_status_start(self, target_pc, item_status, item_resume, item_inicio):
        try:
            self.table.setSortingEnabled(False)
            item_status.setText("Executando...")
            item_resume.setText("Processando...")
            item_inicio.setText(datetime.now().strftime("%H:%M:%S"))
            self.table.setSortingEnabled(True)
        except RuntimeError:
            pass

    def _emit_batch_summary_if_done(self, tray) -> None:
        if self._lote_total > 0 and self._lote_concluidos >= self._lote_total:
            if self._lote_total > 1:
                msg = f"{self._lote_sucessos} Sucesso(s) e {self._lote_falhas} Falha(s)."
                icon = QSystemTrayIcon.MessageIcon.Warning if self._lote_falhas > 0 else QSystemTrayIcon.MessageIcon.Information
                tray.showMessage("SARCC - Lote Finalizado", msg, icon, 10000)

            self._lote_total = 0
            self._lote_concluidos = 0
            self._lote_sucessos = 0
            self._lote_falhas = 0
            self._last_finished_script = None
            self._last_finished_target = None
            self._last_finished_status = None

    def _verificar_fim_do_lote(self):
        """Notifica a conclusão baseado na preferência do usuário."""
        tray = getattr(self.main_window, "tray_icon", None)
        if not tray:
            return

        mode = get_notification_mode()
        script_name = getattr(self, "_last_finished_script", "Script")
        target = getattr(self, "_last_finished_target", "Alvo")
        status = getattr(self, "_last_finished_status", LBL_CONCLUIDO)
        sucesso = "SUCESSO" in status.upper()

        should_notify = (mode == "script") or (mode == "falha" and not sucesso)
        if should_notify:
            duration = 10000 if self._lote_total == 1 else 5000
            is_single = self._lote_total == 1
            outcome_label = LBL_CONCLUIDO if sucesso else "Falhou"
            title = f"SARCC - {script_name} {outcome_label}" if is_single else f"SARCC - {script_name}"
            body = f"Alvo: {target}\nStatus: {status}" if is_single else f"Alvo: {target} | {status}"
            icon = QSystemTrayIcon.MessageIcon.Information if sucesso else QSystemTrayIcon.MessageIcon.Warning
            tray.showMessage(title, body, icon, duration)

        self._emit_batch_summary_if_done(tray)

    def _build_finish_summary(self, json_data: dict) -> str:
        resumo = json_data.get("Mensagem", "Operação concluída.")
        if "Detalhes" in json_data and json_data["Detalhes"]:
            if isinstance(json_data["Detalhes"], list):
                linhas = [fix_mojibake(str(x).strip()) for x in json_data["Detalhes"] if str(x).strip()]
                if linhas:
                    resumo = " | ".join(linhas)[:150] + "..."
            else:
                resumo = fix_mojibake(str(json_data["Detalhes"]))[:150] + "..."
        return fix_mojibake(str(resumo).strip())

    def _build_finish_console_report(self, target_pc, status: str, json_data: dict) -> str:
        script_name = json_data.get("Script", LBL_ACAO_REMOTA)
        linhas_console = [
            "=" * 80,
            f" [ SARCC ] RELATÓRIO DE EXECUÇÃO - ALVO: {target_pc} ",
            "=" * 80,
            f" SCRIPT/AÇÃO   : {script_name}",
            f" STATUS FINAL  : {json_data.get('StatusFinal', status.upper())}",
        ]
        if "Inicio" in json_data:
            linhas_console.append(f" INÍCIO        : {json_data['Inicio']}")
        if "Fim" in json_data:
            linhas_console.append(f" TÉRMINO       : {json_data['Fim']}")
        linhas_console.append("-" * 80)

        if "Mensagem" in json_data and json_data["Mensagem"]:
            linhas_console.extend([f" RESUMO: {json_data['Mensagem']}", "-" * 80])

        if "Detalhes" in json_data and json_data["Detalhes"]:
            if isinstance(json_data["Detalhes"], list):
                linhas_console.extend(f"  {d}" for d in json_data["Detalhes"])
            else:
                linhas_console.append(f"  {json_data['Detalhes']}")

        linhas_console.append("=" * 80 + "\n")
        return "\n".join(linhas_console)

    def update_status_finish(self, target_pc, status, json_data, item_target, item_status, item_resume, item_fim):
        json_data = json_data if isinstance(json_data, dict) else {}
        status_str = str(status or LBL_CONCLUIDO)
        sucesso = "SUCESSO" in status_str.upper() or json_data.get("StatusFinal") == "SUCESSO"

        try:
            self.table.setSortingEnabled(False)
            item_status.setText(status_str)
            item_fim.setText(datetime.now().strftime("%H:%M:%S"))

            if sucesso:
                item_status.setForeground(Qt.GlobalColor.green)
            elif any(tok in status_str.upper() for tok in ("ERRO", "FALHA", "ALERTA")):
                item_status.setForeground(Qt.GlobalColor.red)
            else:
                item_status.setForeground(Qt.GlobalColor.darkYellow)

            item_resume.setText(self._build_finish_summary(json_data))
            row = item_status.row()
            if row >= 0:
                self.table.resizeRowToContents(row)
            self.table.setSortingEnabled(True)
        except RuntimeError:
            return

        relatorio_str = self._build_finish_console_report(target_pc, status_str, json_data)
        html_to_add = self.format_html(relatorio_str, "#4CAF50" if sucesso else "#f0ad4e")

        try:
            current_html = item_target.data(Qt.ItemDataRole.UserRole) or ""
            item_target.setData(Qt.ItemDataRole.UserRole, current_html + html_to_add)
            self.refresh_console()
        except RuntimeError:
            pass

        self._lote_concluidos += 1
        if sucesso:
            self._lote_sucessos += 1
        else:
            self._lote_falhas += 1

        self._last_finished_script = json_data.get("Script", LBL_ACAO_REMOTA)
        self._last_finished_target = target_pc
        self._last_finished_status = json_data.get("StatusFinal", status_str.upper())
        self._verificar_fim_do_lote()

    def update_status_error(self, target_pc, error_msg, item_target, item_status, item_resume, item_fim):
        try:
            self.table.setSortingEnabled(False)
            item_status.setText("Erro Fatal")
            item_status.setForeground(Qt.GlobalColor.red)
            item_fim.setText(datetime.now().strftime("%H:%M:%S"))
            item_resume.setText("Falha Crítica. Verifique o console abaixo.")
            row = item_status.row()
            if row >= 0:
                self.table.resizeRowToContents(row)
            self.table.setSortingEnabled(True)
        except RuntimeError:
            return

        linhas_erro = [
            "=" * 80,
            f" [ SARCC ] ERRO CRÍTICO / FALHA DE CONEXÃO - ALVO: {target_pc}",
            "=" * 80,
            str(error_msg).strip(),
            "=" * 80 + "\n"
        ]
        html_to_add = self.format_html("\n".join(linhas_erro), "#d9534f")

        try:
            current_html = item_target.data(Qt.ItemDataRole.UserRole) or ""
            item_target.setData(Qt.ItemDataRole.UserRole, current_html + html_to_add)
            self.refresh_console()
        except RuntimeError:
            pass

        self._lote_concluidos += 1
        self._lote_falhas += 1

        self._last_finished_script = "Erro Crítico"
        self._last_finished_target = target_pc
        self._last_finished_status = "ERRO FATAL"
        self._verificar_fim_do_lote()
