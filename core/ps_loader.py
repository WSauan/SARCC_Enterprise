import hashlib
import json
import re

from core.config import (
    get_glpi_url,
    get_ps_scripts_dir,
    get_server_root,
    get_share_root,
    get_zabbix_ip,
)
from core.logger import get_logger

log = get_logger(__name__)


class PsTemplateError(Exception):
    pass


def _format_ps_value(value: object, inside_single_quotes: bool = False) -> str:
    if isinstance(value, bool):
        return "$true" if value else "$false"
    text = "" if value is None else str(value)
    if inside_single_quotes:
        return text.replace("'", "''")
    return text


def load_ps_template(category: str, template_name: str, **kwargs) -> str:
    base_dir = get_ps_scripts_dir()
    script_path = base_dir / category / f"{template_name}.ps1"

    if not script_path.exists():
        error_msg = f"Ficheiro não encontrado: {script_path}"
        log.error(error_msg)
        raise PsTemplateError(error_msg)

    manifest_path = base_dir / "manifest.json"
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            rel_key = script_path.relative_to(base_dir).as_posix()

            expected_hash = manifest.get(rel_key)
            if not expected_hash:
                log.warning(f"Script '{rel_key}' não encontrado no manifesto. Pulando validação.")
            else:
                actual_hash = hashlib.sha256(script_path.read_bytes()).hexdigest()
                if actual_hash != expected_hash:
                    error_msg = (
                        f"Falha de integridade: O hash do script {rel_key} "
                        "não corresponde ao manifesto. Possível adulteração."
                    )
                    log.critical(error_msg)
                    raise PsTemplateError(error_msg)
        except json.JSONDecodeError:
            log.error("Erro ao ler manifest.json. Verifique a sintaxe do arquivo.")
            raise PsTemplateError("Manifesto de integridade corrompido.")

    try:
        with open(script_path, "r", encoding="utf-8-sig") as f:
            content = f.read().lstrip("\ufeff")

        global_vars = {
            "share_root": get_share_root(),
            "server_root": get_server_root(),
            "zabbix_ip": get_zabbix_ip(),
            "glpi_url": get_glpi_url(),
        }
        all_vars = {**global_vars, **kwargs}

        for key, value in all_vars.items():
            placeholder = f"{{{{{key}}}}}"
            quoted_placeholder = f"'{placeholder}'"
            if quoted_placeholder in content:
                safe_inner = _format_ps_value(value, inside_single_quotes=True)
                content = content.replace(quoted_placeholder, f"'{safe_inner}'")
            content = content.replace(placeholder, _format_ps_value(value, inside_single_quotes=False))
        return content
    except PsTemplateError:
        raise
    except Exception as e:
        log.error(f"Falha ao processar o template {script_path}: {e}", exc_info=True)
        raise PsTemplateError(f"Falha ao ler o ficheiro: {e}")


def extract_script_timeout(script_content: str, default_timeout: int = 300) -> int:
    """Lê a diretiva # @timeout: <segundos> no topo do script."""
    match = re.search(r"^#\s*@timeout:\s*(\d+)", script_content, re.MULTILINE)
    if match:
        return int(match.group(1))
    return default_timeout
