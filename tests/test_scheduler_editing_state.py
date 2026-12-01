from PyQt6.QtWidgets import QApplication

from gui.views.scheduler_view import SchedulerView


def _get_qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_scheduler_trigger_mapping_and_clear_editing_state():
    _get_qapp()
    view = SchedulerView()

    view._editing_task_name = "Deploy_Zabbix"
    view.lbl_editing.setText("Editando: Deploy_Zabbix")
    view.btn_cancel_edit.show()

    view._apply_trigger_from_text("Weekly on Monday, Wednesday")
    assert view.cmb_trigger.currentText() == "Semanalmente"

    view._apply_trigger_from_text("At startup (Boot)")
    assert view.cmb_trigger.currentText() == "Ao Iniciar o Computador (Boot)"

    view._apply_trigger_from_text("At logon")
    assert view.cmb_trigger.currentText() == "Ao Fazer Logon"

    view._clear_editing_state()
    assert view._editing_task_name is None
    assert view.lbl_editing.text() == ""
    assert view.btn_cancel_edit.isHidden()
