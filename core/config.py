import os
import sys
from pathlib import Path

APP_NAME = "SARCC"
APP_ORGANIZATION = "SARCC"
DEFAULT_ZABBIX_SERVER_IP = "10.8.245.12"  # NOSONAR


def is_dev_mode() -> bool:
    return not getattr(sys, "frozen", False)


def get_data_dir() -> Path:
    env_override = os.environ.get("SARCC_DATA_DIR")
    if env_override:
        return Path(env_override).expanduser().resolve()
    if not is_dev_mode():
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / APP_NAME
        return Path.home() / APP_NAME
    project_root = Path(__file__).resolve().parent.parent
    return project_root / "data"


def get_logs_dir() -> Path:
    return get_data_dir() / "logs"


def get_db_path() -> Path:
    return get_data_dir() / "sarcc.db"


def get_credentials_path() -> Path:
    return get_data_dir() / "credentials.dat"


def get_ps_scripts_dir() -> Path:
    """Localiza o diretório de scripts PowerShell."""
    if not is_dev_mode():
        external_scripts = Path(sys.executable).resolve().parent / "core" / "scripts"
        if external_scripts.is_dir():
            return external_scripts
    from core.resources import resource_path
    return Path(resource_path(os.path.join("core", "scripts")))


def ensure_dirs() -> None:
    get_data_dir().mkdir(parents=True, exist_ok=True)
    get_logs_dir().mkdir(parents=True, exist_ok=True)


def get_max_threads(default: int = 12) -> int:
    raw = os.environ.get("SARCC_MAX_THREADS", "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
        return value if value >= 1 else default
    except ValueError:
        return default


# --- Configurações Dinâmicas (Lidas do SQLite com Fallback para Env) ---

def get_share_root() -> str:
    from infrastructure.repositories.settings_repository import SettingsRepository
    val = SettingsRepository().get("share_root")
    return val if val is not None else os.environ.get("SARCC_SHARE", r"\\hul-vp-imagem-cc\netshared")


def get_server_root() -> str:
    from infrastructure.repositories.settings_repository import SettingsRepository
    val = SettingsRepository().get("server_root")
    return val if val is not None else os.environ.get("SARCC_SERVER_ROOT", r"\\hul-vp-imagem-cc")


def get_zabbix_ip() -> str:
    from infrastructure.repositories.settings_repository import SettingsRepository
    val = SettingsRepository().get("zabbix_ip")
    return val if val is not None else os.environ.get("SARCC_ZABBIX_IP", DEFAULT_ZABBIX_SERVER_IP)


def get_glpi_url() -> str:
    from infrastructure.repositories.settings_repository import SettingsRepository
    val = SettingsRepository().get("glpi_url")
    return val if val is not None else os.environ.get("SARCC_GLPI_URL", "https://chamados.hul-ufs.ebserh/front/inventory.php")


def get_glpi_oauth() -> dict:
    """Retorna credenciais OAuth (prioriza env, depois DPAPI)."""
    return {
        "id": os.environ.get("SARCC_GLPI_OAUTH_ID", ""),
        "secret": os.environ.get("SARCC_GLPI_OAUTH_SECRET", ""),
    }


CATEGORY_TIMEOUTS = {
    "Manutenção": 7200,
    "Limpeza": 7200,
    "Sistema": 3600,
    "Rede": 600,
    "Instalação": 3600,
    "Outros": 300,
}


def get_notification_mode() -> str:
    from infrastructure.repositories.settings_repository import SettingsRepository
    val = SettingsRepository().get("notification_mode")
    return val if val is not None else "script"


def set_notification_mode(mode: str) -> None:
    from infrastructure.repositories.settings_repository import SettingsRepository
    SettingsRepository().set("notification_mode", mode)
