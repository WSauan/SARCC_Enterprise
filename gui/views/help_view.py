import os
import re

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPalette, QTextCharFormat, QTextCursor, QTextDocument
from PyQt6.QtWidgets import (
    QApplication,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from core.logger import get_logger
from core.resources import resource_path
from core.version import __version__
from gui.views.base_view import BaseView, read_text_file_safe

log = get_logger(__name__)

APP_VERSION = __version__


def strip_basic_html(html_text: str) -> str:
    """Converte tags básicas de formatação HTML (<br>, <b>, <i>) em texto limpo para área de transferência."""
    if not html_text:
        return ""
    text = html_text.replace("<br>", "\n").replace("<br/>", "\n").replace("<br />", "\n")
    return re.sub(r"</?[bi]>", "", text)


class HelpView(BaseView):
    def __init__(self, main_window_ref=None):
        super().__init__(main_window_ref)
        self._setup_ui()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(15)

        title = QLabel("Sobre & Documentação do Sistema")
        title.setStyleSheet("font-size: 24px; font-weight: bold; color: #4a90e2;")
        main_layout.addWidget(title)

        tabs = QTabWidget()
        tabs.addTab(self._build_about_tab(), "📖 Sobre & Firewall")
        tabs.addTab(self._build_changelog_tab(), "🆕 Novidades")
        main_layout.addWidget(tabs)

    def _build_about_tab(self) -> QWidget:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.setSpacing(20)

        group_about = QGroupBox("Autoria e Licenciamento")
        layout_about = QVBoxLayout(group_about)
        layout_about.setContentsMargins(15, 20, 15, 15)

        lbl_about = QLabel(
            f"<b>SARCC - System Administration & Remote Command Center v{APP_VERSION}</b><br><br>"
            "Plataforma centralizada para gestão de endpoints, execução de scripts, automação de tarefas "
            "e telemetria em tempo real via arquitetura Agentless (WinRM/WMI).<br><br>"
            "<b>Desenvolvido por:</b> Welber Sauan dos Santos Souza<br>"
            "<b>Suporte e Contato:</b> <i>Welber.sauan123@gmail.com</i><br><br>"
            "<i>Este software é de uso restrito da equipe de Tecnologia da Informação. "
            "A reprodução, distribuição ou modificação não autorizada sem o consentimento "
            "do desenvolvedor original é estritamente proibida.</i>"
        )
        lbl_about.setWordWrap(True)
        lbl_about.setStyleSheet("font-size: 14px; line-height: 1.5;")
        lbl_about.setTextFormat(Qt.TextFormat.RichText)
        layout_about.addWidget(lbl_about)
        layout.addWidget(group_about)

        group_fw = QGroupBox("Requisitos de Infraestrutura (Regras de Firewall e Roteamento)")
        layout_fw = QVBoxLayout(group_fw)
        layout_fw.setContentsMargins(15, 20, 15, 15)

        self.firewall_text = (
            "Para garantir o pleno funcionamento do parque de funcionalidades e da arquitetura de "
            "gerenciamento remoto do SARCC, os seguintes serviços e portas devem estar liberados "
            "nos firewalls de rede e do Windows (Inbound/Outbound):<br><br>"

            "<b>• WinRM (Gerenciamento Remoto, Scripts e WMI)</b><br>"
            "<b>Portas:</b> 5985 (HTTP) e 5986 (HTTPS) | <b>Protocolo:</b> TCP<br>"
            "<b>Uso:</b> Canal principal do SARCC. Utilizado para conectar às estações via PowerShell "
            "Remoting, disparar scripts de deploy, coletar telemetria e gerenciar serviços.<br>"
            "<i>Nota de Segurança: Todas as consultas WMI/CIM são encapsuladas e processadas localmente "
            "através deste túnel, dispensando a liberação de portas DCOM/RPC vulneráveis (TCP 135) na rede.</i><br><br>"

            "<b>• SMB (Acesso a Compartilhamentos de Rede)</b><br>"
            "<b>Porta:</b> 445 | <b>Protocolo:</b> TCP<br>"
            "<b>Uso:</b> Necessária para que os scripts executados nas máquinas alvo consigam mapear a "
            "pasta compartilhada da TI (\\\\hul-vp-imagem-cc\\netshared) para puxar os instaladores "
            "(.exe/.msi), arquivos de configuração e chaves de segurança.<br><br>"

            "<b>• UltraVNC Server (Visualização de Tela e Suporte Remoto)</b><br>"
            "<b>Porta:</b> 5900 | <b>Protocolo:</b> TCP<br>"
            "<b>Uso:</b> Utilizada diretamente pelo VNC Viewer do operador de TI para estabelecer a "
            "conexão gráfica de controle remoto com a máquina do usuário final (e 5800 para acesso via Java/Web).<br><br>"

            "<b>• Wake-on-LAN & ICMP (Descoberta e Ativação de Hosts)</b><br>"
            "<b>Portas:</b> 9 | <b>Protocolo:</b> UDP & ICMP<br>"
            "<b>Uso:</b> Envio de Magic Packets para ligar máquinas desligadas e pacotes de Ping "
            "para checagem de status de conectividade no dashboard.<br><br>"

            "<b>• Remote Desktop Protocol - RDP (Microsoft)</b><br>"
            "<b>Porta:</b> 3389 | <b>Protocolo:</b> TCP e UDP<br>"
            "<b>Uso:</b> Utilizado para conexões nativas de área de trabalho remota. Para acessar "
            "estações de outras VLANs, o tráfego precisa ser permitido entre as sub-redes e nas GPOs.<br><br>"

            "<b>• AnyDesk (Acesso Nuvem)</b><br>"
            "<b>Portas:</b> 443 (HTTPS) e 6568 | <b>Protocolo:</b> TCP (Outbound)<br>"
            "<b>Uso:</b> Arquitetura baseada em nuvem operando de forma outbound. As estações não "
            "precisam de portas de entrada abertas, mas o firewall da instituição precisa permitir "
            "a saída para os servidores de revezamento (rendezvous servers)."
        )

        lbl_fw = QLabel(self.firewall_text)
        lbl_fw.setWordWrap(True)
        lbl_fw.setStyleSheet("font-size: 14px; line-height: 1.6;")
        lbl_fw.setTextFormat(Qt.TextFormat.RichText)
        layout_fw.addWidget(lbl_fw)

        btn_copy = QPushButton("📋 Copiar Requisitos de Firewall para a Área de Transferência")
        btn_copy.setFixedHeight(32)
        btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_copy.setStyleSheet(
            "background-color: #2a7de1; color: white; padding: 0 15px; "
            "font-weight: bold; border-radius: 4px; margin-top: 10px;"
        )
        btn_copy.clicked.connect(self.copy_to_clipboard)
        layout_fw.addWidget(btn_copy)

        layout.addWidget(group_fw)
        layout.addStretch()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        scroll.setWidget(container)
        return scroll

    def _build_changelog_tab(self) -> QWidget:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 4)
        header.setSpacing(12)

        version_badge = QLabel(f"  v{APP_VERSION}  ")
        version_badge.setStyleSheet(
            "background-color: #1e8a5e; color: white; font-weight: bold; "
            "border-radius: 10px; padding: 4px 10px; font-size: 13px;"
        )
        header.addWidget(version_badge)

        lbl_titulo = QLabel("<b>O que há de novo nesta versão</b>")
        lbl_titulo.setStyleSheet("font-size: 14px;")
        header.addWidget(lbl_titulo)
        header.addStretch()

        btn_refresh = QPushButton("↻ Recarregar")
        btn_refresh.setFixedHeight(28)
        btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_refresh.setStyleSheet(
            "padding: 0 15px; background-color: #666; color: white; "
            "font-weight: bold; border-radius: 4px;"
        )
        btn_refresh.clicked.connect(self.reload_changelog)
        header.addWidget(btn_refresh)
        layout.addLayout(header)

        self.txt_changelog = QTextBrowser()
        self.txt_changelog.setOpenExternalLinks(True)
        self.txt_changelog.setFrameShape(QTextBrowser.Shape.NoFrame)
        layout.addWidget(self.txt_changelog)

        self.reload_changelog()
        return container

    def _get_changelog_theme_colors(self, is_dark: bool) -> dict[str, str]:
        accent = "#4a90e2"
        parent_widget = self.txt_changelog.parent()
        if isinstance(parent_widget, QWidget):
            body_bg = parent_widget.palette().color(QPalette.ColorRole.Window).name()
        else:
            body_bg = "#1e1e1e" if is_dark else "#ffffff"

        if is_dark:
            return {
                "body_bg": body_bg,
                "text_color": "#e0e0e0",
                "heading_color": accent,
                "link_color": accent,
                "code_bg": "#2a2a2a",
                "code_color": "#f1fa8c",
                "hr_color": "#444444",
            }
        return {
            "body_bg": body_bg,
            "text_color": "#202124",
            "heading_color": accent,
            "link_color": accent,
            "code_bg": "#f0f2f5",
            "code_color": "#c7254e",
            "hr_color": "#d1d5db",
        }

    def reload_changelog(self):
        """Lê o CHANGELOG.md, renderiza em Markdown e aplica cores conforme o tema atual."""
        path = resource_path("CHANGELOG.md")
        doc: QTextDocument | None = self.txt_changelog.document()
        viewport: QWidget | None = self.txt_changelog.viewport()

        if not os.path.exists(path):
            self.txt_changelog.setPlainText(
                f"⚠️ Arquivo CHANGELOG.md não encontrado em:\n{path}"
            )
            log.warning(f"CHANGELOG.md não encontrado em {path}")
            return

        try:
            conteudo = read_text_file_safe(path)
            is_dark = getattr(self.main_window, "is_dark_theme", True)
            c = self._get_changelog_theme_colors(is_dark)

            if doc is not None:
                doc.setDefaultStyleSheet(f"""
                    body {{ background-color: {c['body_bg']}; color: {c['text_color']}; font-size: 15px; }}
                    p, li {{ color: {c['text_color']}; }}
                    h1, h2, h3, h4 {{ color: {c['heading_color']}; font-weight: bold; }}
                    h1 {{ border-bottom: 1px solid {c['hr_color']}; padding-bottom: 4px; font-size: 24px; }}
                    h2 {{ font-size: 20px; }}
                    h3 {{ font-size: 17px; }}
                    code {{ background-color: {c['code_bg']}; color: {c['code_color']};
                            padding: 1px 5px; border-radius: 3px;
                            font-family: Consolas, monospace; }}
                    pre {{ background-color: {c['code_bg']}; color: {c['code_color']};
                           padding: 8px; border-radius: 4px; }}
                    hr {{ border: none; border-top: 1px solid {c['hr_color']}; }}
                    blockquote {{ color: #888; border-left: 3px solid {c['hr_color']};
                                  padding-left: 10px; margin-left: 0; }}
                """)

            self.txt_changelog.setStyleSheet(
                f"QTextBrowser {{ "
                f"  background-color: {c['body_bg']}; "
                f"  color: {c['text_color']}; "
                f"  border: 1px solid {c['hr_color']}; "
                f"  border-radius: 6px; "
                f"  padding: 12px; "
                f"}}"
            )
            if viewport is not None:
                viewport.setStyleSheet(f"background-color: {c['body_bg']};")
                viewport.setAutoFillBackground(True)

            self.txt_changelog.setMarkdown(conteudo)
            self._force_link_color(c["link_color"])

            log.info(
                f"Changelog carregado ({len(conteudo)} chars, "
                f"tema {'dark' if is_dark else 'light'})"
            )
        except Exception as e:
            self.txt_changelog.setPlainText(f"⚠️ Erro ao ler CHANGELOG.md:\n{e}")
            log.error(f"Falha ao ler CHANGELOG.md: {e}", exc_info=True)

    def _force_link_color(self, color_hex: str):
        doc: QTextDocument | None = self.txt_changelog.document()
        if doc is None:
            return
        color = QColor(color_hex)
        block = doc.begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                if frag.isValid() and frag.charFormat().isAnchor():
                    fmt = frag.charFormat()
                    new_fmt = QTextCharFormat(fmt)
                    new_fmt.setForeground(color)
                    new_fmt.setAnchor(fmt.isAnchor())
                    new_fmt.setAnchorHref(fmt.anchorHref())

                    cursor = QTextCursor(doc)
                    cursor.setPosition(frag.position())
                    cursor.setPosition(
                        frag.position() + frag.length(),
                        QTextCursor.MoveMode.KeepAnchor,
                    )
                    cursor.setCharFormat(new_fmt)
                it += 1
            block = block.next()

    def copy_to_clipboard(self):
        clean_text = strip_basic_html(self.firewall_text)
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(clean_text)
        QMessageBox.information(
            self, "Copiado",
            "A documentação técnica foi copiada para a área de transferência."
        )

    def showEvent(self, event):
        super().showEvent(event)
        if hasattr(self, "txt_changelog"):
            self.reload_changelog()
