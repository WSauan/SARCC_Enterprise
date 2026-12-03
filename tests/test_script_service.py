from core.database import DatabaseManager
from domain.services.script_service import ScriptService
from infrastructure.repositories.script_repository import ScriptRepository


def test_script_service_detects_credential_placeholders():
    """Verifica detecção de placeholders de credenciais em scripts."""
    assert ScriptService.requires_credentials("Get-Date") is False
    assert ScriptService.requires_credentials("$u = '[[ADMIN_USER]]'") is True
    assert ScriptService.any_requires_credentials([
        {"nome": "S1", "conteudo": "Get-Process"},
        {"nome": "S2", "conteudo": "$p = '[[VNC_PASS]]'"},
    ]) is True


def test_script_service_import_and_export_batch(tmp_path):
    """Testa importação em lote (criação + atualização) e exportação para diretório."""
    db = DatabaseManager(db_path=tmp_path / "svc_scripts.db")
    repo = ScriptRepository(db_manager=db)
    service = ScriptService(repository=repo)

    src_dir = tmp_path / "import_src"
    src_dir.mkdir()
    f1 = src_dir / "Inventario_Rapido.ps1"
    f1.write_text("Get-ComputerInfo", encoding="utf-8")

    created, updated = service.import_files([f1])
    assert (created, updated) == (1, 0)

    # Reimportar o mesmo arquivo deve atualizar em vez de falhar
    f1.write_text("Get-ComputerInfo | Select-Object CsName", encoding="utf-8")
    created2, updated2 = service.import_files([f1])
    assert (created2, updated2) == (0, 1)

    export_dir = tmp_path / "export_out"
    count = service.export_to_directory(repo.list_as_dicts(), export_dir)
    assert count == 1
    assert (export_dir / "Inventario_Rapido.ps1").exists()


def test_script_service_move_scripts_to_category(tmp_path):
    """Valida movimentação de múltiplos scripts para outra categoria sem alterar conteúdo."""
    db = DatabaseManager(db_path=tmp_path / "move_scripts.db")
    repo = ScriptRepository(db_manager=db)
    service = ScriptService(repository=repo)

    repo.create("Script_A", "Desc A", "Outros", "Get-Date")
    repo.create("Script_B", "Desc B", "Outros", "Get-Host")
    repo.create("Script_C", "Desc C", "Rede", "Test-Connection 127.0.0.1")

    all_scripts = repo.list_as_dicts()
    moved = service.move_scripts_to_category(all_scripts, "Rede")
    assert moved == 2

    updated_map = {s["nome"]: s for s in repo.list_as_dicts()}
    assert updated_map["Script_A"]["categoria"] == "Rede"
    assert updated_map["Script_A"]["conteudo"] == "Get-Date"
    assert updated_map["Script_B"]["categoria"] == "Rede"
    assert updated_map["Script_C"]["categoria"] == "Rede"
