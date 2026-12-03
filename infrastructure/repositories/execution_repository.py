from typing import List, Optional, Tuple

from core.database import DatabaseManager
from core.remote_connection import resolve_target_hostname

FILTER_DAYS_CLAUSE = " AND start_time >= date('now', ?)"
FILTER_TARGET_CLAUSE = " AND target_pc LIKE ?"


class ExecutionRepository:
    """Repositório de persistência SQLite para auditoria e histórico de execuções."""

    def __init__(self, db_manager: Optional[DatabaseManager] = None):
        self.db = db_manager or DatabaseManager()

    def record_execution(
        self,
        target_pc: str,
        script_name: str,
        status: str,
        result_data: str,
        technician: str = "N/A",
        module: str = "Automático",
    ) -> None:
        normalized_target = resolve_target_hostname(target_pc) or str(target_pc or "").strip()
        self.db.save_execution(
            target_pc=normalized_target,
            script_name=script_name,
            status=status,
            result_data=result_data,
            technician=technician,
            module=module,
        )

    def list_executions(self, deleted: bool = False, limit: int = 1000) -> List[Tuple]:
        """Lista os registros de execução ativos (deleted=False) ou na lixeira (deleted=True)."""
        flag = 1 if deleted else 0
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, start_time, target_pc, script_name, status, result_data, technician, module
                FROM executions
                WHERE excluido = ?
                ORDER BY start_time DESC
                LIMIT ?
                """,
                (flag, int(limit)),
            )
            return cursor.fetchall()

    def get_by_id(self, execution_id: int) -> Optional[Tuple]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT start_time, target_pc, script_name, status, result_data, technician, module
                FROM executions
                WHERE id = ?
                """,
                (execution_id,),
            )
            return cursor.fetchone()

    def soft_delete_many(self, ids: List[int]) -> int:
        """Move os registros informados para a lixeira (excluido = 1)."""
        if not ids:
            return 0
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.executemany(
                "UPDATE executions SET excluido = 1 WHERE id = ?",
                [(int(i),) for i in ids],
            )
            conn.commit()
            return cursor.rowcount

    def restore_many(self, ids: List[int]) -> int:
        """Restaura registros da lixeira para o histórico ativo (excluido = 0)."""
        if not ids:
            return 0
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.executemany(
                "UPDATE executions SET excluido = 0 WHERE id = ?",
                [(int(i),) for i in ids],
            )
            conn.commit()
            return cursor.rowcount

    def hard_delete_many(self, ids: List[int]) -> int:
        """Exclui permanentemente os registros selecionados do banco SQLite."""
        if not ids:
            return 0
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.executemany(
                "DELETE FROM executions WHERE id = ?",
                [(int(i),) for i in ids],
            )
            conn.commit()
            return cursor.rowcount

    def empty_trash(self) -> int:
        """Remove definitivamente todos os registros que estão na lixeira (excluido = 1)."""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM executions WHERE excluido = 1")
            conn.commit()
            return cursor.rowcount

    def _build_filtered_where(self, days: int, target_filter: str) -> tuple[str, list]:
        clause = " WHERE excluido = 0"
        params: list = []
        if days > 0:
            clause += FILTER_DAYS_CLAUSE
            params.append(f"-{days} days")
        if target_filter:
            clause += FILTER_TARGET_CLAUSE
            params.append(f"%{target_filter}%")
        return clause, params

    def get_bi_metrics(self, days: int = 0, target_filter: str = "") -> dict:
        where_sql, params = self._build_filtered_where(days, target_filter)
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(f"SELECT status, COUNT(*) FROM executions{where_sql} GROUP BY status", params)

            rows = cursor.fetchall()
            metrics = {"SUCESSO": 0, "ALERTA": 0, "FALHA": 0}
            for status, count in rows:
                s = str(status).upper()
                if "SUCESSO" in s:
                    metrics["SUCESSO"] += count
                elif "ALERTA" in s:
                    metrics["ALERTA"] += count
                else:
                    metrics["FALHA"] += count
            return metrics

    def get_top_scripts(self, days: int = 0, target_filter: str = "", limit: int = 5) -> List[Tuple[str, int]]:
        where_sql, params = self._build_filtered_where(days, target_filter)
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                f"SELECT script_name, COUNT(*) as qtd FROM executions{where_sql} GROUP BY script_name ORDER BY qtd DESC LIMIT ?",
                [*params, limit],
            )
            return cursor.fetchall()

    def get_unique_machines_count(self, days: int = 0, target_filter: str = "") -> int:
        where_sql, params = self._build_filtered_where(days, target_filter)
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(f"SELECT COUNT(DISTINCT target_pc) FROM executions{where_sql}", params)
            return cursor.fetchone()[0]

    def get_unique_targets(self) -> List[str]:
        """Retorna a lista de todos os computadores distintos que já tiveram logs."""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT DISTINCT target_pc FROM executions WHERE target_pc IS NOT NULL AND target_pc != '' ORDER BY target_pc ASC")
            return [row[0] for row in cursor.fetchall()]
