import base64 as b64
import json
import os
import queue
import threading
import uuid
from typing import Any

from PyQt6.QtCore import QObject, pyqtSignal

from core.config import get_max_threads
from core.database import DatabaseManager
from core.logger import get_logger
from core.ps_loader import extract_script_timeout
from core.remote_connection import RemoteConnectionManager

log = get_logger(__name__)


class WorkerSignals(QObject):
    started = pyqtSignal(str)  # type: ignore[call-arg]
    finished = pyqtSignal(str, str, dict)  # type: ignore[call-arg]
    error = pyqtSignal(str, str)  # type: ignore[call-arg]


def _encode_b64(value: str) -> str:
    return b64.b64encode((value or "").encode("utf-8")).decode("ascii").replace("\n", "")


def _inject_placeholders(script_content: str, credentials: dict | None, script_b64: str | None) -> str:
    rendered = script_content
    if credentials and isinstance(credentials, dict):
        replacements = {
            "[[ADMIN_USER]]": _encode_b64(credentials.get("user", "")),
            "[[ADMIN_PASS]]": _encode_b64(credentials.get("pass", "")),
            "[[VNC_PASS]]": _encode_b64(credentials.get("vnc_pass", "")),
        }
        for token, encoded in replacements.items():
            rendered = rendered.replace(token, encoded)

    if script_b64:
        rendered = rendered.replace("{{script_b64}}", script_b64)

    return rendered


def _format_details(detalhes: Any) -> str:
    if isinstance(detalhes, list):
        return "\n".join(str(x) for x in detalhes if str(x).strip())
    if isinstance(detalhes, str) and detalhes.strip():
        return detalhes.strip()
    return ""


class TaskWorker(threading.Thread):
    GENERIC_PARSE_MSG = "A execução ocorreu, mas não foi possível ler o pacote de dados formatados."

    def __init__(self, task_queue: queue.Queue, db_manager: DatabaseManager, active_tasks: dict[str, dict[str, Any]]):
        super().__init__()
        self.task_queue = task_queue
        self.db = db_manager
        self.active_tasks = active_tasks
        self.daemon = True

    @classmethod
    def _extract_error_message(cls, json_data: dict, raw_data: str) -> str:
        if isinstance(json_data, dict):
            msg = json_data.get("Mensagem")
            det_str = _format_details(json_data.get("Detalhes"))

            if msg and msg != cls.GENERIC_PARSE_MSG:
                return f"{msg}\n{det_str}" if det_str else str(msg)
            if det_str:
                return det_str

        if raw_data and raw_data.strip():
            return raw_data.strip()

        return "Falha na execução do script."

    def _process_single_task(self, task: tuple) -> None:
        (
            task_id,
            target_pc,
            script_name,
            script_content,
            module_name,
            credentials,
            script_b64,
            signals,
            timeout_seconds,
        ) = task

        conn = RemoteConnectionManager()
        executor = os.environ.get("USERNAME", "Desconhecido")
        prepared_script = _inject_placeholders(script_content, credentials, script_b64)

        signals.started.emit(target_pc)
        self.active_tasks[task_id] = {"cancelled": False, "process": None}

        def on_process_started(proc, tid=task_id):
            if tid in self.active_tasks:
                self.active_tasks[tid]["process"] = proc

        try:
            timeout_final = extract_script_timeout(prepared_script, default_timeout=timeout_seconds)
            res = conn.execute_script(
                target_pc,
                prepared_script,
                timeout_seconds=timeout_final,
                on_process_started=on_process_started,
            )

            if self.active_tasks.get(task_id, {}).get("cancelled"):
                self.db.save_execution(
                    target_pc, script_name, "Cancelado", "Cancelado pelo usuário.",
                    technician=executor, module=module_name,
                )
                signals.error.emit(target_pc, "Execução cancelada.")
                return

            status = res.get("status", "Pendente")
            json_data = res.get("json_data", {})
            if not isinstance(json_data, dict):
                json_data = {}
            raw_data = res.get("log_saida", "")

            if status == "Sucesso" and "StatusFinal" in json_data:
                status = str(json_data["StatusFinal"])

            self.db.save_execution(
                target_pc, script_name, status, raw_data, technician=executor, module=module_name
            )

            if status.upper() in ["SUCESSO", "ALERTA", "ALERTA/ERRO"]:
                signals.finished.emit(target_pc, status, json_data)
            else:
                signals.error.emit(target_pc, self._extract_error_message(json_data, raw_data))

        except Exception as e:
            log.error(f"Worker falhou em '{script_name}' → {target_pc}: {e}", exc_info=True)
            error_json = json.dumps({"Erro": str(e), "StatusFinal": "ERRO FATAL"})
            self.db.save_execution(
                target_pc, script_name, "ERRO FATAL", error_json, technician=executor, module=module_name
            )
            signals.error.emit(target_pc, str(e))
        finally:
            self.active_tasks.pop(task_id, None)
            self.task_queue.task_done()

    def run(self):
        while True:
            task = self.task_queue.get()
            if task is None:
                self.task_queue.task_done()
                break
            self._process_single_task(task)


class TaskQueueManager:
    def __init__(self, max_threads: int | None = None, db_manager: DatabaseManager | None = None):
        self.task_queue: queue.Queue = queue.Queue()
        self.db = db_manager or DatabaseManager()
        self.active_tasks: dict[str, dict[str, Any]] = {}
        threads_count = max_threads if (max_threads and max_threads >= 1) else get_max_threads(default=10)
        self.workers: list[TaskWorker] = []
        for _ in range(threads_count):
            worker = TaskWorker(self.task_queue, self.db, self.active_tasks)
            worker.start()
            self.workers.append(worker)

    def add_task(
        self,
        target_pc,
        script_name,
        script_content,
        module_name="Execução Remota",
        credentials=None,
        script_b64=None,
        on_start=None,
        on_finish=None,
        on_error=None,
        timeout_seconds: int = 300,
    ):
        signals = WorkerSignals()
        if on_start:
            signals.started.connect(on_start)
        if on_finish:
            signals.finished.connect(on_finish)
        if on_error:
            signals.error.connect(on_error)

        task_id = str(uuid.uuid4())
        self.task_queue.put(
            (
                task_id,
                target_pc,
                script_name,
                script_content,
                module_name,
                credentials,
                script_b64,
                signals,
                timeout_seconds,
            )
        )
        return task_id

    def cancel_task(self, task_id: str):
        """Sinaliza para o worker que a tarefa deve ser cancelada."""
        task_info = self.active_tasks.get(task_id)
        if task_info is not None:
            task_info["cancelled"] = True
            proc = task_info.get("process")
            if proc and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=1.5)
                except OSError:
                    try:
                        if proc.poll() is None:
                            proc.kill()
                    except OSError as e:
                        log.warning(f"Falha ao encerrar processo da tarefa {task_id}: {e}")
            return True
        return False

    def shutdown(self, timeout: float = 2.0):
        log.info(f"TaskQueueManager: encerrando {len(self.workers)} worker(s)...")
        for _ in self.workers:
            self.task_queue.put(None)
        for w in self.workers:
            w.join(timeout=timeout)
        log.info("TaskQueueManager: workers encerrados.")
