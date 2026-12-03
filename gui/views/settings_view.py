from PyQt6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
)

from core.config import DEFAULT_ZABBIX_SERVER_IP
from core.credential_store import CredentialStore
from gui.views.base_view import BaseView
from gui.widgets.ui_components import ActionButton
from infrastructure.repositories.settings_repository import SettingsRepository


class SettingsView(BaseView):
    def __init__(self, main_window_ref=None):
        super().__init__(main_window_ref)
        self.repo = SettingsRepository()
        self._setup_ui()
        self.load_settings()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        title = QLabel("Configurações do Sistema")
        title.setStyleSheet("font-size: 24px; font-weight: bold; color: #4a90e2;")
        layout.addWidget(title)

        # Grupo de Rede
        group_net = QGroupBox("🌐 Infraestrutura de Rede")
        form_net = QFormLayout(group_net)
        form_net.setContentsMargins(15, 20, 15, 15)

        self.inp_share = QLineEdit()
        self.inp_share.setPlaceholderText(r"\\servidor\compartilhamento")
        form_net.addRow("Caminho do Share (SMB):", self.inp_share)

        self.inp_server = QLineEdit()
        self.inp_server.setPlaceholderText(r"\\servidor")
        form_net.addRow("Servidor Raiz (C$):", self.inp_server)

        self.inp_zabbix = QLineEdit()
        self.inp_zabbix.setPlaceholderText("Ex: 192.168.0.100")
        form_net.addRow("IP do Servidor Zabbix:", self.inp_zabbix)

        self.inp_glpi = QLineEdit()
        self.inp_glpi.setPlaceholderText("https://.../front/inventory.php")
        form_net.addRow("URL da API do GLPI:", self.inp_glpi)

        layout.addWidget(group_net)

        # Grupo de Comportamento
        group_behavior = QGroupBox("🔔 Comportamento e Notificações")
        form_behavior = QFormLayout(group_behavior)
        form_behavior.setContentsMargins(15, 20, 15, 15)

        self.cmb_notify = QComboBox()
        self.cmb_notify.addItems(["A cada script", "Apenas no fim do lote", "Apenas em falhas"])
        form_behavior.addRow("Modo de Notificação Padrão:", self.cmb_notify)

        layout.addWidget(group_behavior)

        # Grupo de Segurança
        group_sec = QGroupBox("🔒 Segurança (GLPI OAuth)")
        sec_layout = QVBoxLayout(group_sec)
        sec_layout.setContentsMargins(15, 20, 15, 15)
        sec_layout.setSpacing(10)

        sec_info = QLabel("As credenciais OAuth do GLPI são salvas de forma segura via DPAPI.")
        sec_info.setStyleSheet("color: #888; font-style: italic;")
        sec_layout.addWidget(sec_info)

        self.lbl_oauth_status = QLabel("Status: Não configurado")
        self.lbl_oauth_status.setStyleSheet("font-weight: bold; color: #f44336;")
        sec_layout.addWidget(self.lbl_oauth_status)

        btn_layout = QHBoxLayout()
        self.btn_config_glpi = ActionButton("⚙️ Configurar OAuth GLPI", variant="primary")
        self.btn_config_glpi.clicked.connect(self._open_glpi_config)
        btn_layout.addWidget(self.btn_config_glpi)
        btn_layout.addStretch()
        sec_layout.addLayout(btn_layout)

        layout.addWidget(group_sec)

        # Botão Salvar
        layout.addStretch()
        self.btn_save = ActionButton("💾 Salvar Configurações", variant="success")
        self.btn_save.clicked.connect(self.save_settings)
        layout.addWidget(self.btn_save)

    def load_settings(self):
        # Rede
        self.inp_share.setText(self.repo.get("share_root", r"\\hul-vp-imagem-cc\netshared") or "")
        self.inp_server.setText(self.repo.get("server_root", r"\\hul-vp-imagem-cc") or "")
        self.inp_zabbix.setText(self.repo.get("zabbix_ip", DEFAULT_ZABBIX_SERVER_IP) or "")
        self.inp_glpi.setText(self.repo.get("glpi_url", "https://chamados.hul-ufs.ebserh/front/inventory.php") or "")

        # Comportamento
        notify_val = self.repo.get("notification_mode", "script") or "script"
        idx = {"script": 0, "lote": 1, "falha": 2}.get(notify_val, 0)
        self.cmb_notify.setCurrentIndex(idx)

        # DPAPI
        if CredentialStore.load_glpi_oauth():
            self.lbl_oauth_status.setText("Status: Configurado (DPAPI)")
            self.lbl_oauth_status.setStyleSheet("font-weight: bold; color: #4CAF50;")
        else:
            self.lbl_oauth_status.setText("Status: Não configurado")
            self.lbl_oauth_status.setStyleSheet("font-weight: bold; color: #f44336;")

    def save_settings(self):
        try:
            # Salva no SQLite
            self.repo.set("share_root", self.inp_share.text().strip())
            self.repo.set("server_root", self.inp_server.text().strip())
            self.repo.set("zabbix_ip", self.inp_zabbix.text().strip())
            self.repo.set("glpi_url", self.inp_glpi.text().strip())

            notify_map = {0: "script", 1: "lote", 2: "falha"}
            self.repo.set("notification_mode", notify_map.get(self.cmb_notify.currentIndex(), "script"))

            QMessageBox.information(self, "Sucesso", "Configurações salvas com sucesso!\nAlgumas alterações podem exigir reinício do aplicativo.")
            self.load_settings()  # Recarrega para atualizar a UI
        except Exception as e:
            QMessageBox.critical(self, "Erro", f"Falha ao salvar configurações:\n{e}")

    def _open_glpi_config(self):
        from gui.dialogs.dialogs import GlpiConfigDialog
        dlg = GlpiConfigDialog(parent=self)
        if dlg.exec():
            self.load_settings()
