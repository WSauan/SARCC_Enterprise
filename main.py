import ctypes
import os
import sys

import qdarktheme
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon

from core.config import ensure_dirs
from core.resources import resource_path
from core.version import __version__


def _set_windows_app_id():
    """Garante que o ícone personalizado do SARCC apareça na barra de tarefas do Windows."""
    if sys.platform == "win32":
        try:
            app_id = f"EBSERH.SARCC.Enterprise.{__version__}"
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        except Exception:
            pass


def _install_exception_hook(log):
    """Regista qualquer exceção não tratada no sarcc.log para auditoria de falhas."""
    old_hook = sys.excepthook

    def _custom_hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            old_hook(exc_type, exc_value, exc_tb)
            return
        log.critical("Exceção não tratada na interface gráfica:", exc_info=(exc_type, exc_value, exc_tb))
        old_hook(exc_type, exc_value, exc_tb)

    sys.excepthook = _custom_hook


def main():
    ensure_dirs()
    _set_windows_app_id()

    from core.logger import get_logger
    from gui.app_window import MainWindow

    log = get_logger(__name__)
    _install_exception_hook(log)

    app = QApplication(sys.argv)

    icon_path = resource_path("logo.ico")
    icon_obj = QIcon(icon_path) if os.path.exists(icon_path) else QIcon()
    if os.path.exists(icon_path):
        app.setWindowIcon(icon_obj)
        log.info(f"Ícone carregado: {icon_path}")
    else:
        log.warning(f"Ícone não encontrado em {icon_path} — usando padrão do Qt")

    log.info("=" * 60)
    log.info(f"SARCC Enterprise v{__version__} — Iniciando aplicação")
    log.info("=" * 60)

    app.setStyleSheet(qdarktheme.load_stylesheet("dark"))

    window = MainWindow()

    # --- NOVO: Criação do System Tray Icon Global ---
    tray_icon = QSystemTrayIcon(icon_obj, app)
    tray_icon.setToolTip("SARCC Enterprise")

    # Quando o usuário clicar na notificação, restaura o app
    def on_tray_message_clicked():
        window.showNormal()
        window.activateWindow()
        window.raise_()

    tray_icon.messageClicked.connect(on_tray_message_clicked)
    tray_icon.show()

    # Passa a referência do tray_icon para a janela principal
    window.tray_icon = tray_icon  # type: ignore[attr-defined]
    window.show()

    exit_code = app.exec()
    log.info(f"SARCC Enterprise v{__version__} — Encerrando aplicação")
    log.info("=" * 60)
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
