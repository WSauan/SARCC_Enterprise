import subprocess
from unittest.mock import MagicMock

from core.remote_connection import RemoteConnectionManager


def test_execute_script_uses_custom_timeout(mocker):
    """Garante que o timeout customizado é repassado para o subprocess."""
    conn = RemoteConnectionManager()

    # Simula o processo travando (TimeoutExpired) na chamada
    mock_proc = MagicMock()
    mock_proc.communicate.side_effect = subprocess.TimeoutExpired(
        cmd="powershell.exe", timeout=3600
    )

    # Força o probe_host a indicar que só o WinRM está aberto, evitando o fallback para WMI
    mocker.patch.object(
        conn,
        "probe_host",
        return_value={
            "reachable": True,
            "winrm_open": True,
            "smb_open": False,
            "ping_ok": True,
        },
    )
    mocker.patch("core.remote_connection.subprocess.Popen", return_value=mock_proc)

    res = conn.execute_script("HUL-WK-TESTE", "DISM /Online", timeout_seconds=3600)

    # Verifica se o timeout foi aplicado na chamada
    # O communicate é chamado ao menos uma vez com timeout=3600 (e pode repetir no fallback/limpeza)
    assert mock_proc.communicate.call_count >= 1
    first_call_args = mock_proc.communicate.call_args_list[0]
    assert first_call_args.kwargs.get("timeout") == 3600
    assert "3600 seconds" in res["log_saida"]
