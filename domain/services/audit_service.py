import json
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from gui.views.software_view import fix_mojibake
from infrastructure.repositories.execution_repository import ExecutionRepository

EXECUTION_TIME_PATTERN = re.compile(r"\[[^\]]*Tempo de Execução:\s*([0-9.]+)\s*segundos\]")


def format_duration(seconds: float) -> str:
    """Formata uma duração em segundos para leitura humana (ex: 12.3s, 2m 5s, 1h 1m 5s)."""
    if seconds < 0:
        return "-"
    if seconds < 60:
        return f"{seconds:.1f}s"
    if seconds < 3600:
        return f"{int(seconds // 60)}m {seconds % 60:.0f}s"
    return f"{int(seconds // 3600)}h {int((seconds % 3600) // 60)}m {((seconds % 3600) % 60):.0f}s"


def _try_parse_json_dict(text: str) -> dict | None:
    try:
        parsed = json.loads(text)
    except Exception:
        return None
    return parsed if isinstance(parsed, dict) else None


def extract_json_from_result(raw_text: str) -> dict | None:
    """Extrai o dicionário JSON de um log de execução mesmo quando há linhas de texto/avisos antes do JSON."""
    if not raw_text:
        return None
    clean_res = EXECUTION_TIME_PATTERN.sub("", str(raw_text)).strip()
    if not clean_res:
        return None

    direct_dict = _try_parse_json_dict(clean_res)
    if direct_dict is not None:
        return direct_dict

    for line in reversed(clean_res.splitlines()):
        line_str = line.strip()
        if line_str.startswith("{") and line_str.endswith("}"):
            line_dict = _try_parse_json_dict(line_str)
            if line_dict is not None:
                return line_dict
    return None


class AuditService:
    """Serviço de domínio para processamento de logs de auditoria e geração de relatórios GLPI."""

    def __init__(self, repository: Optional[ExecutionRepository] = None):
        self.repo = repository or ExecutionRepository()

    @staticmethod
    def _extract_json_timestamps(parsed_json: dict, inicio_str: str, fim_str: str,
                                 duracao_str: str, raw_seconds: float) -> tuple[str, str, str, float]:
        if "Inicio" in parsed_json:
            inicio_str = str(parsed_json["Inicio"])
        if "Fim" in parsed_json:
            fim_str = str(parsed_json["Fim"])
        if "Inicio" in parsed_json and "Fim" in parsed_json:
            try:
                fmt = "%Y-%m-%d %H:%M:%S"
                t_in = datetime.strptime(str(parsed_json["Inicio"]), fmt)
                t_out = datetime.strptime(str(parsed_json["Fim"]), fmt)
                raw_seconds = (t_out - t_in).total_seconds()
                duracao_str = format_duration(raw_seconds)
            except Exception:
                pass
        return inicio_str, fim_str, duracao_str, raw_seconds

    @classmethod
    def parse_execution_metrics(cls, start_time_raw: str, result_data: str) -> Dict[str, Any]:
        """Extrai horário inicial, final, duração formatada, segundos brutos e JSON de um log."""
        inicio_str = str(start_time_raw or "")[:19] if start_time_raw else "-"
        fim_str = "-"
        duracao_str = "-"
        raw_seconds = -1.0
        parsed_json = None

        if result_data:
            raw_str = str(result_data)
            tempo_match = EXECUTION_TIME_PATTERN.search(raw_str)
            if tempo_match:
                raw_seconds = float(tempo_match.group(1))
                duracao_str = format_duration(raw_seconds)

            parsed_json = extract_json_from_result(raw_str)
            if parsed_json:
                inicio_str, fim_str, duracao_str, raw_seconds = cls._extract_json_timestamps(
                    parsed_json, inicio_str, fim_str, duracao_str, raw_seconds
                )

        return {
            "inicio": inicio_str,
            "fim": fim_str,
            "duracao": duracao_str,
            "seconds": raw_seconds,
            "json": parsed_json,
        }

    @staticmethod
    def _format_details_section(js: dict | None, res_data: Any) -> str:
        if not js:
            return f">> RAW OUTPUT:\n{fix_mojibake(str(res_data))}" if res_data else ""

        parts = []
        msg = js.get("Mensagem", "")
        if msg:
            parts.append(f">> MENSAGEM DO SISTEMA:\n{fix_mojibake(str(msg))}\n")

        if "Detalhes" in js:
            detalhes_raw = js["Detalhes"]
            if isinstance(detalhes_raw, list):
                linhas = "\n".join(f"  {fix_mojibake(str(linha))}" for linha in detalhes_raw)
                parts.append(f">> DETALHES TÉCNICOS:\n{linhas}\n")
            else:
                parts.append(f">> DETALHES TÉCNICOS:\n  {fix_mojibake(str(detalhes_raw))}\n")

        return "\n".join(parts)

    def generate_audit_report(self, execution_ids: List[int]) -> str:
        """Gera o texto completo do Relatório Oficial de Auditoria para anexar ao GLPI."""
        agora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        lines = [
            "=" * 80,
            "                 SARCC - RELATÓRIO OFICIAL DE AUDITORIA E EXECUÇÃO",
            "=" * 80,
            f"Data de Geração do Relatório : {agora}",
            f"Total de Registros Exportados: {len(execution_ids)}",
            "=" * 80,
            "",
        ]

        for idx, log_id in enumerate(execution_ids, 1):
            row = self.repo.get_by_id(log_id)
            if not row:
                continue

            data_bruta, pc, script, status, res_data, tech, mod = row
            metrics = self.parse_execution_metrics(data_bruta, res_data)
            fim_str = metrics["fim"] if metrics["fim"] != "-" else "N/A"
            duracao_str = metrics["duracao"] if metrics["duracao"] != "-" else "N/A"
            detalhes = self._format_details_section(metrics["json"], res_data)

            bloco = (
                f"[ REGISTRO #{idx} - ID BD: {log_id} ] ".ljust(80, "-") + "\n"
                f"COMPUTADOR ALVO  : {pc}\n"
                f"TÉCNICO EXECUTOR : {tech}\n"
                f"MÓDULO DE ORIGEM : {mod}\n"
                f"SCRIPT / AÇÃO    : {script}\n"
                f"STATUS FINAL     : {status}\n"
                f"INÍCIO DA AÇÃO   : {metrics['inicio']}\n"
                f"TÉRMINO DA AÇÃO  : {fim_str}\n"
                f"TEMPO DE EXECUÇÃO: {duracao_str}\n\n"
                f"{detalhes}\n"
                + ("-" * 80) + "\n"
            )
            lines.append(bloco)

        return "\n".join(lines)
