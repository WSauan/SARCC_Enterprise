from typing import Optional

from core.database import DatabaseManager


class SettingsRepository:
    """Repositório para gerenciar as configurações globais do SARCC."""

    def __init__(self, db_manager: Optional[DatabaseManager] = None):
        self.db = db_manager or DatabaseManager()

    def get(self, key: str, default: Optional[str] = None) -> Optional[str]:
        return self.db.get_setting(key, default)

    def set(self, key: str, value: str) -> None:
        self.db.save_setting(key, value)

    def get_all(self) -> dict:
        """Retorna todas as configurações como dicionário."""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT key, value FROM settings")
            return {row[0]: row[1] for row in cursor.fetchall()}
