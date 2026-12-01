from unittest.mock import MagicMock, patch

from gui.views.execution_view import AgentPresenceWorker


def test_agent_presence_worker_keep_missing():
    worker = AgentPresenceWorker(["PC-01", "PC-02"], "Zabbix Agent 2", keep_missing=True)
    results = []
    worker.finished.connect(lambda kept, skipped, agent, km: results.append((kept, skipped, agent, km)))

    fake_conn = MagicMock()
    fake_conn.execute_script.side_effect = [
        {"log_saida": "INSTALLED"},
        {"log_saida": "MISSING"},
    ]

    with patch("gui.views.execution_view.RemoteConnectionManager", return_value=fake_conn):
        worker.run()

    assert results == [(["PC-02"], ["PC-01"], "Zabbix Agent 2", True)]


def test_agent_presence_worker_keep_installed():
    worker = AgentPresenceWorker(["PC-01", "PC-02"], "GLPI Agent", keep_missing=False)
    results = []
    worker.finished.connect(lambda kept, skipped, agent, km: results.append((kept, skipped, agent, km)))

    fake_conn = MagicMock()
    fake_conn.execute_script.side_effect = [
        {"log_saida": "INSTALLED"},
        {"log_saida": "MISSING"},
    ]

    with patch("gui.views.execution_view.RemoteConnectionManager", return_value=fake_conn):
        worker.run()

    assert results == [(["PC-01"], ["PC-02"], "GLPI Agent", False)]
