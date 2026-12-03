from datetime import datetime

from core.text_utils import fix_mojibake

SCM_PROVIDER = "Service Control Manager"

LOG_FILTER_PROFILES: dict[str, dict] = {
    "Todos (Padrão)": {
        "description": "Consulta padrão pelo nível/ID selecionado no log escolhido.",
        "log_names": ["System", "Application"],
        "ids": [],
        "providers": [],
    },
    "Domínio, GPO & Login Lento": {
        "description": "Travamentos em 'Carregando configurações do usuário', GPO, NETLOGON e sessões de boot/logon.",
        "log_names": ["System", "Application"],
        "ids": [1055, 1085, 1129, 1500, 1501, 1502, 1508, 1511, 1515, 5719, 5805, 6005, 6006, 6009],
        "providers": [
            "Microsoft-Windows-GroupPolicy",
            "Microsoft-Windows-User Profiles Service",
            "NETLOGON",
            "Winlogon",
        ],
    },
    "Sessões, RDP/VNC & Desconexões": {
        "description": "Logon/logoff, bloqueio/desbloqueio e desconexões de sessão local ou remota.",
        "log_names": ["System", "Security"],
        "ids": [21, 24, 25, 4624, 4634, 4647, 4800, 4801, 6005, 6006],
        "providers": [
            "Microsoft-Windows-TerminalServices-LocalSessionManager",
            "Microsoft-Windows-Security-Auditing",
            "Winlogon",
        ],
    },
    "Serviços Críticos & Agentes": {
        "description": "Falhas de inicialização, timeouts e quedas de serviços ou agentes (Zabbix, GLPI, Spooler, etc.).",
        "log_names": ["System"],
        "ids": [7000, 7009, 7011, 7022, 7023, 7024, 7031, 7034, 7036],
        "providers": [SCM_PROVIDER],
    },
    "Disco, NTFS & S.M.A.R.T.": {
        "description": "Erros de disco, resets de controladora SATA/NVMe e falhas de sistema de arquivos NTFS.",
        "log_names": ["System"],
        "ids": [7, 11, 51, 52, 55, 98, 129, 130, 153],
        "providers": ["disk", "ntfs", "storahci", "stornvme"],
    },
    "BSOD, Travamentos & Energia": {
        "description": "Quedas de energia, desligamentos inesperados, bugchecks/BSOD e quedas de serviços.",
        "log_names": ["System"],
        "ids": [41, 1001, 6008, 7031, 7034],
        "providers": [
            "Microsoft-Windows-Kernel-Power",
            "Microsoft-Windows-WER-SystemErrorReporting",
            "EventLog",
            SCM_PROVIDER,
        ],
    },
    "Rede & DNS": {
        "description": "Falhas de resolução DNS, eventos TCP/IP e interrupções de adaptadores de rede.",
        "log_names": ["System"],
        "ids": [27, 32, 1014, 4199, 4201, 4202],
        "providers": ["Microsoft-Windows-DNS-Client", "Tcpip"],
    },
    "Spooler & Impressoras": {
        "description": "Falhas de fila/impressão, erros do PrintService e interrupções do Spooler.",
        "log_names": ["System"],
        "ids": [307, 372, 808, 7031],
        "providers": ["PrintService", SCM_PROVIDER],
    },
    "Falhas de Aplicações & MSI": {
        "description": "Crashes e travamentos de aplicações, exceções .NET e falhas de instalação/remoção MSI.",
        "log_names": ["Application"],
        "ids": [1000, 1002, 1026, 10005, 11708],
        "providers": ["Application Error", "Application Hang", ".NET Runtime", "MsiInstaller"],
    },
}


def get_profile_event_ids_csv(profile_name: str | None) -> str:
    """Retorna os Event IDs do perfil separados por vírgula (ou string vazia se não houver filtro)."""
    if not profile_name:
        return ""
    profile = LOG_FILTER_PROFILES.get(profile_name)
    if not profile:
        return ""
    ids = profile.get("ids") or []
    return ",".join(str(int(eid)) for eid in ids)


def summarize_events(events: list[dict]) -> dict:
    """Resume ocorrências por severidade e identifica o Event ID mais frequente."""
    ev_list = [e for e in (events or []) if isinstance(e, dict)]
    critical = 0
    error = 0
    warning = 0
    other = 0
    id_counts: dict[str, int] = {}

    for ev in ev_list:
        lvl = fix_mojibake(str(ev.get("Nivel", ""))).strip().lower()
        if "critical" in lvl or "crítico" in lvl or "critico" in lvl:
            critical += 1
        elif "error" in lvl or "erro" in lvl:
            error += 1
        elif "warning" in lvl or "aviso" in lvl:
            warning += 1
        else:
            other += 1

        ev_id = str(ev.get("ID", "")).strip()
        if ev_id:
            id_counts[ev_id] = id_counts.get(ev_id, 0) + 1

    top_id = "N/A"
    if id_counts:
        best_id, best_count = max(id_counts.items(), key=lambda item: item[1])
        top_id = f"ID {best_id} ({best_count}x)"

    return {
        "total": len(ev_list),
        "critical": critical,
        "error": error,
        "warning": warning,
        "other": other,
        "top_id": top_id,
    }


def build_diagnostic_summary_text(
    target_pc: str,
    profile_name: str,
    log_name: str,
    period_label: str,
    events: list[dict],
) -> str:
    """Monta um resumo objetivo pronto para colar em chamados ou mensagens de suporte."""
    stats = summarize_events(events)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        f"[SARCC Diagnóstico] Host: {fix_mojibake(target_pc or 'N/A')} | {now_str}",
        f"Perfil: {fix_mojibake(profile_name or 'Todos (Padrão)')} | Log: {fix_mojibake(log_name or 'System')} | Período: {fix_mojibake(period_label or 'Qualquer período')}",
        (
            f"Resumo: {stats['total']} evento(s) "
            f"(Críticos: {stats['critical']}, Erros: {stats['error']}, "
            f"Avisos: {stats['warning']}, Outros: {stats['other']}) | Destaque: {stats['top_id']}"
        ),
    ]

    sample_events = [e for e in (events or []) if isinstance(e, dict)][:8]
    if sample_events:
        lines.append("Principais ocorrências:")
        for ev in sample_events:
            dt = fix_mojibake(str(ev.get("Data", "N/A")))
            eid = fix_mojibake(str(ev.get("ID", "N/A")))
            lvl = fix_mojibake(str(ev.get("Nivel", "N/A")))
            src = fix_mojibake(str(ev.get("Fonte", "N/A")))
            msg = " ".join(fix_mojibake(str(ev.get("Mensagem", ""))).split())
            if len(msg) > 160:
                msg = msg[:157] + "..."
            lines.append(f"- [{dt}] ID {eid} ({lvl} | {src}): {msg}")

    return "\n".join(lines)
