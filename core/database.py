import os
import sqlite3
import threading
import time
from datetime import datetime, timedelta


class DatabaseManager:
    def __init__(self, db_path: str | os.PathLike | None = None):
        """
        Args:
            db_path: caminho do arquivo SQLite. Se None, usa o padrão
                    (definido por core.config.get_db_path()).
                    Aceita str ou Path.
        """
        if db_path is None:
            from core.config import get_db_path
            resolved_path: str | os.PathLike = get_db_path()
        else:
            resolved_path = db_path

        self.db_path = str(resolved_path)

        # Garante que o diretório-pai existe (evita makedirs("") quando
        # db_path é um nome simples tipo "sarcc.db").
        parent = os.path.dirname(self.db_path)
        if parent:
            os.makedirs(parent, exist_ok=True)

        self._initialize_db()
        self._auto_cleanup()

    def get_connection(self):
        # Padrão Thread-Local: uma conexão por thread
        if not hasattr(self, "_local"):
            self._local = threading.local()

        if not hasattr(self._local, "conn"):
            conn = sqlite3.connect(self.db_path, timeout=20.0, check_same_thread=False)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("PRAGMA synchronous=NORMAL")
            self._local.conn = conn

        return self._local.conn

    def _initialize_db(self):
        with self.get_connection() as conn:
            cursor = conn.cursor()

            # Cria a tabela base
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS executions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    start_time TEXT,
                    target_pc TEXT,
                    script_name TEXT,
                    status TEXT,
                    result_data TEXT,
                    excluido INTEGER DEFAULT 0
                )
            ''')

            # --- AUTO-MIGRAÇÃO (Adicionando Auditoria de Técnico e Módulo) ---
            cursor.execute("PRAGMA table_info(executions)")
            colunas_exe = [col[1] for col in cursor.fetchall()]

            if 'technician' not in colunas_exe:
                cursor.execute("ALTER TABLE executions ADD COLUMN technician TEXT DEFAULT 'N/A'")
            if 'module' not in colunas_exe:
                cursor.execute("ALTER TABLE executions ADD COLUMN module TEXT DEFAULT 'Execução Remota'")
            # -----------------------------------------------------------------

            cursor.execute("PRAGMA table_info(scripts)")
            colunas_scripts = [col[1] for col in cursor.fetchall()]
            if 'caminho' in colunas_scripts:
                cursor.execute("DROP TABLE scripts")

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS scripts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT UNIQUE,
                    descricao TEXT,
                    categoria TEXT,
                    conteudo TEXT
                )
            ''')
            conn.commit()

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )
            ''')

    def _auto_cleanup(self, days_to_keep=90):
        cutoff_date = (datetime.now() - timedelta(days=days_to_keep)).strftime('%Y-%m-%d %H:%M:%S')
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM executions WHERE start_time < ?", (cutoff_date,))
                conn.commit()
        except Exception as e:
            from core.logger import get_logger
            get_logger(__name__).warning(f"Falha na limpeza automática de execuções antigas: {e}")

    def get_all_scripts(self):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, nome, descricao, categoria, conteudo FROM scripts ORDER BY nome ASC")
            return cursor.fetchall()

    def save_script(self, nome, descricao, categoria, conteudo):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO scripts (nome, descricao, categoria, conteudo)
                VALUES (?, ?, ?, ?)
            ''', (nome, descricao, categoria, conteudo))
            conn.commit()

    def update_script(self, script_id, nome, descricao, categoria, conteudo):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE scripts
                SET nome = ?, descricao = ?, categoria = ?, conteudo = ?
                WHERE id = ?
            ''', (nome, descricao, categoria, conteudo, script_id))
            conn.commit()

    def delete_script(self, script_id):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM scripts WHERE id = ?", (script_id,))
            conn.commit()

    def _execute_with_retry(self, operation, max_attempts: int = 4, base_delay: float = 0.15):
        for attempt in range(1, max_attempts + 1):
            try:
                return operation()
            except sqlite3.OperationalError as exc:
                msg = str(exc).lower()
                is_locked = "locked" in msg or "busy" in msg
                if not is_locked or attempt >= max_attempts:
                    raise
                time.sleep(base_delay * attempt)

    # Atualizado para receber tecnico e modulo
    def save_execution(self, target_pc, script_name, status, result_data, technician="N/A", module="Automático"):
        start_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        def _insert():
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    INSERT INTO executions (start_time, target_pc, script_name, status, result_data, technician, module)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                ''', (start_time, target_pc, script_name, status, result_data, technician, module))
                conn.commit()

        self._execute_with_retry(_insert)

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        """Retorna o valor de uma configuração salva no banco."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM settings WHERE key = ?", (key,))
            row = cursor.fetchone()
            return row[0] if row else default

    def save_setting(self, key: str, value: str) -> None:
        """Salva ou atualiza uma configuração no banco (Upsert)."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
            ''', (key, value))
            conn.commit()
