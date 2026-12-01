import base64
from pathlib import Path

from PyQt6.QtCore import QDate, Qt, QTime
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTableWidgetItem,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from core.config import get_data_dir, get_ps_scripts_dir
from core.ps_loader import PsTemplateError, load_ps_template
from core.task_queue import TaskQueueManager
from core.text_utils import fix_mojibake
from gui.views.base_view import BaseView, read_text_file_safe
from gui.widgets.ui_components import ActionButton, SecondaryButton, StandardTable
from infrastructure.repositories.script_repository import ScriptRepository


class SchedulerView(BaseView):
    def __init__(self, main_window_ref=None, script_repo: ScriptRepository = None):
        super().__init__(main_window_ref)
        self.queue_manager = getattr(main_window_ref, "queue_manager", None) or TaskQueueManager(max_threads=5)
        self.script_repo = script_repo or ScriptRepository()
        self._editing_task_name: str | None = None
        self._setup_ui()
        self.load_local_scripts()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(15)

        title = QLabel("Agendador de Tarefas Remotas (Automação)")
        title.setStyleSheet("font-size: 24px; font-weight: bold; color: #4a90e2;")
        main_layout.addWidget(title)

        group_schedule = QGroupBox("Novo Agendamento Automático")
        layout_schedule = QVBoxLayout(group_schedule)
        layout_schedule.setContentsMargins(15, 20, 15, 15)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Computador Alvo:"))
        self.inp_target = QLineEdit()
        self.inp_target.setFixedHeight(32)
        self.inp_target.setPlaceholderText("Ex: HUL-WK-... ou 192.168....")
        self.inp_target.textChanged.connect(self._force_uppercase)
        row1.addWidget(self.inp_target, stretch=2)

        row1.addSpacing(15)

        row1.addWidget(QLabel("Script a Executar:"))
        self.cmb_scripts = QComboBox()
        self.cmb_scripts.setFixedHeight(32)
        row1.addWidget(self.cmb_scripts, stretch=3)

        btn_reload = SecondaryButton("↻ Recarregar Biblioteca")
        btn_reload.clicked.connect(self.load_local_scripts)
        row1.addWidget(btn_reload)
        layout_schedule.addLayout(row1)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Quando iniciar?"))

        self.cmb_trigger = QComboBox()
        self.cmb_trigger.setFixedHeight(32)
        self.cmb_trigger.addItems([
            "Uma vez (Data/Hora específica)",
            "Intervalo de datas (De / Até)",
            "Diariamente",
            "Semanalmente",
            "Ao Iniciar o Computador (Boot)",
            "Ao Fazer Logon"
        ])
        self.cmb_trigger.currentIndexChanged.connect(self._toggle_trigger_options)
        row2.addWidget(self.cmb_trigger)

        self.lbl_date = QLabel(" Data:")
        row2.addWidget(self.lbl_date)
        self.date_picker = QDateEdit()
        self.date_picker.setFixedHeight(32)
        self.date_picker.setDisplayFormat("dd/MM/yyyy")
        self.date_picker.setDate(QDate.currentDate())
        self.date_picker.setCalendarPopup(True)
        row2.addWidget(self.date_picker)

        self.lbl_date_end = QLabel(" Até:")
        row2.addWidget(self.lbl_date_end)
        self.date_picker_end = QDateEdit()
        self.date_picker_end.setFixedHeight(32)
        self.date_picker_end.setDisplayFormat("dd/MM/yyyy")
        self.date_picker_end.setDate(QDate.currentDate())
        self.date_picker_end.setCalendarPopup(True)
        row2.addWidget(self.date_picker_end)

        self.lbl_time = QLabel(" Horário:")
        row2.addWidget(self.lbl_time)
        self.time_picker = QTimeEdit()
        self.time_picker.setFixedHeight(32)
        self.time_picker.setDisplayFormat("HH:mm")
        self.time_picker.setTime(QTime.currentTime())
        row2.addWidget(self.time_picker)

        self.widget_days = QWidget()
        layout_days = QHBoxLayout(self.widget_days)
        layout_days.setContentsMargins(10, 0, 0, 0)
        self.chk_days = {}
        for day_name, day_val in [
            ("Seg", "Monday"), ("Ter", "Tuesday"), ("Qua", "Wednesday"),
            ("Qui", "Thursday"), ("Sex", "Friday"), ("Sáb", "Saturday"), ("Dom", "Sunday")
        ]:
            chk = QCheckBox(day_name)
            self.chk_days[day_val] = chk
            layout_days.addWidget(chk)
        row2.addWidget(self.widget_days)

        row2.addStretch()

        self.btn_schedule = ActionButton("⏱ Agendar Tarefa no Alvo", variant="success")
        self.btn_schedule.clicked.connect(self.schedule_task)
        row2.addWidget(self.btn_schedule)

        layout_schedule.addLayout(row2)
        main_layout.addWidget(group_schedule)

        group_manage = QGroupBox("Gestão de Tarefas Remotas Ativas")
        layout_manage = QVBoxLayout(group_manage)
        layout_manage.setContentsMargins(15, 20, 15, 15)

        btn_layout = QHBoxLayout()
        self.btn_fetch = ActionButton("📋 Buscar Tarefas do Alvo", variant="primary")
        self.btn_fetch.clicked.connect(self.fetch_tasks)
        btn_layout.addWidget(self.btn_fetch)

        self.btn_edit = ActionButton("✏️ Editar Tarefa", variant="warning")
        self.btn_edit.clicked.connect(self.edit_selected_task)
        btn_layout.addWidget(self.btn_edit)

        self.btn_remove = ActionButton("🗑 Remover Tarefa Selecionada", variant="danger")
        self.btn_remove.clicked.connect(self.remove_task)
        btn_layout.addWidget(self.btn_remove)

        self.lbl_editing = QLabel("")
        self.lbl_editing.setStyleSheet("color: #f0ad4e; font-style: italic;")
        btn_layout.addWidget(self.lbl_editing)

        self.btn_cancel_edit = SecondaryButton("✖ Cancelar Edição")
        self.btn_cancel_edit.clicked.connect(self._clear_editing_state)
        self.btn_cancel_edit.hide()
        btn_layout.addWidget(self.btn_cancel_edit)

        btn_layout.addStretch()
        layout_manage.addLayout(btn_layout)

        # DESIGN SYSTEM: StandardTable
        self.table = StandardTable(0, 7)
        self.table.setHorizontalHeaderLabels([
            "Nome da Tarefa", "Situação", "Status (Windows)", "Gatilho",
            "Última Execução", "Próxima Execução", "Ações"
        ])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
        layout_manage.addWidget(self.table)

        main_layout.addWidget(group_manage, stretch=1)
        self._toggle_trigger_options()

    def load_local_scripts(self):
        self.cmb_scripts.clear()
        found_names = set()

        try:
            for s in self.script_repo.list_as_dicts():
                nome = s.get("nome", "").strip()
                conteudo = s.get("conteudo", "")
                if nome and conteudo:
                    self.cmb_scripts.addItem(
                        nome,
                        {"source": "db", "name": nome, "content": conteudo}
                    )
                    found_names.add(nome.lower())
        except Exception:
            pass

        paths_to_check = [
            get_data_dir() / "scripts",
            get_ps_scripts_dir() / "user_scripts"
        ]

        for path in paths_to_check:
            if not path.exists():
                try:
                    path.mkdir(parents=True, exist_ok=True)
                except Exception:
                    pass

            if path.exists():
                for file in sorted(path.glob("*.ps1")):
                    if file.stem.lower() not in found_names:
                        self.cmb_scripts.addItem(
                            file.stem,
                            {"source": "file", "name": file.stem, "path": str(file)}
                        )
                        found_names.add(file.stem.lower())

        if self.cmb_scripts.count() == 0:
            self.cmb_scripts.addItem("<Nenhum script na biblioteca>", None)

    def _toggle_trigger_options(self):
        trigger = self.cmb_trigger.currentText()

        self.lbl_time.hide()
        self.time_picker.hide()
        self.lbl_date.hide()
        self.date_picker.hide()
        self.lbl_date_end.hide()
        self.date_picker_end.hide()
        self.widget_days.hide()

        if trigger == "Uma vez (Data/Hora específica)":
            self.lbl_date.setText(" Data:")
            self.lbl_date.show()
            self.date_picker.show()
            self.lbl_time.show()
            self.time_picker.show()
        elif trigger == "Intervalo de datas (De / Até)":
            self.lbl_date.setText(" De:")
            self.lbl_date.show()
            self.date_picker.show()
            self.lbl_date_end.show()
            self.date_picker_end.show()
            self.lbl_time.show()
            self.time_picker.show()
        elif trigger == "Diariamente":
            self.lbl_time.show()
            self.time_picker.show()
        elif trigger == "Semanalmente":
            self.lbl_time.show()
            self.time_picker.show()
            self.widget_days.show()

    def showEvent(self, event):
        super().showEvent(event)
        self.inp_target.setFocus()
        self.load_local_scripts()

    def _resolve_selected_script(self) -> tuple[str | None, str | None]:
        item_data = self.cmb_scripts.currentData()
        if not item_data:
            return None, None

        if isinstance(item_data, dict):
            name = item_data.get("name") or self.cmb_scripts.currentText()
            if item_data.get("source") == "db":
                return name, item_data.get("content")
            path = item_data.get("path")
            if path and Path(path).exists():
                return name, read_text_file_safe(path)
            return None, None

        if isinstance(item_data, str) and Path(item_data).exists():
            return self.cmb_scripts.currentText(), read_text_file_safe(item_data)

        return None, None

    def schedule_task(self):
        target = self.inp_target.text().strip()
        if not target:
            return QMessageBox.warning(self, "Aviso", "Informe o computador alvo.")

        try:
            script_name, script_content = self._resolve_selected_script()
        except Exception as e:
            return QMessageBox.critical(self, "Erro", f"Falha ao ler o script selecionado:\n{e}")

        if not script_name or not script_content:
            return QMessageBox.warning(self, "Aviso", "Não existem scripts válidos selecionados.")

        b64_payload = base64.b64encode(script_content.encode("utf-8")).decode("ascii").replace("\n", "")

        ui_trigger = self.cmb_trigger.currentText()
        trigger_type = "Daily"
        trigger_days = ""

        if "Boot" in ui_trigger:
            trigger_type = "Boot"
        elif "Logon" in ui_trigger:
            trigger_type = "Logon"
        elif "Intervalo de datas" in ui_trigger:
            trigger_type = "Daily"
        elif "Uma vez" in ui_trigger:
            trigger_type = "Once"
        elif "Diariamente" in ui_trigger:
            trigger_type = "Daily"
        elif "Semanalmente" in ui_trigger:
            trigger_type = "Weekly"
            selected_days = [val for val, chk in self.chk_days.items() if chk.isChecked()]
            if not selected_days:
                return QMessageBox.warning(self, "Aviso", "Selecione pelo menos um dia da semana.")
            trigger_days = ",".join(selected_days)

        trigger_time = self.time_picker.time().toString("HH:mm")
        trigger_iso = f"{self.date_picker.date().toString('yyyy-MM-dd')}T{self.time_picker.time().toString('HH:mm:00')}"

        final_task_name = self._editing_task_name or script_name
        is_editing = bool(self._editing_task_name)

        try:
            ps_script = load_ps_template(
                "scheduler", "schedule_task",
                task_name=final_task_name,
                trigger_type=trigger_type,
                trigger_time=trigger_time,
                trigger_iso=trigger_iso,
                trigger_days=trigger_days
            )
        except PsTemplateError as e:
            return QMessageBox.critical(self, "Erro", f"Falha no template:\n{e}")

        self.btn_schedule.setEnabled(False)
        self.btn_schedule.setText("Salvando..." if is_editing else "Agendando...")

        acao_label = "Atualizar agendamento" if is_editing else "Agendar"
        msg_conclusao = "Tarefa atualizada com sucesso." if is_editing else "Agendamento concluído."

        self.queue_manager.add_task(
            target_pc=target,
            script_name=f"{acao_label}: {final_task_name}",
            script_content=ps_script,
            module_name="[Scheduler] Agendamento",
            script_b64=b64_payload,
            on_finish=lambda t, s, d: self._on_task_done(msg_conclusao, d),
            on_error=lambda t, e: self._on_task_error(e)
        )

    def fetch_tasks(self):
        target = self.inp_target.text().strip()
        if not target:
            return QMessageBox.warning(self, "Aviso", "Informe o computador alvo.")

        try:
            ps_script = load_ps_template("scheduler", "fetch_tasks")
        except PsTemplateError as e:
            return QMessageBox.critical(self, "Erro", f"Falha no template:\n{e}")

        self.btn_fetch.setEnabled(False)
        self.btn_fetch.setText("Buscando...")
        self.table.setRowCount(0)

        self.queue_manager.add_task(
            target_pc=target,
            script_name="Listar Tarefas Agendadas",
            script_content=ps_script,
            module_name="[Scheduler] Listagem",
            on_finish=lambda t, s, d: self._on_fetch_success(d),
            on_error=lambda t, e: self._on_task_error(e)
        )

    def remove_task(self):
        target = self.inp_target.text().strip()
        selected_rows = sorted(list(set(idx.row() for idx in self.table.selectedIndexes())))

        if not target or not selected_rows:
            return QMessageBox.warning(
                self, "Aviso",
                "Selecione pelo menos uma tarefa na lista (use Ctrl ou Shift para várias)."
            )

        task_names = [self.table.item(r, 0).text() for r in selected_rows if self.table.item(r, 0)]
        tasks_str = "\n".join(f"- {t}" for t in task_names)

        reply = QMessageBox.question(
            self, "Confirmação Múltipla",
            f"Remover {len(task_names)} tarefa(s) do alvo?\n\n{tasks_str}"
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        try:
            ps_script = load_ps_template("scheduler", "remove_task", task_names=",".join(task_names))
        except PsTemplateError as e:
            return QMessageBox.critical(self, "Erro", f"Falha no template:\n{e}")

        self.btn_remove.setEnabled(False)
        self.queue_manager.add_task(
            target_pc=target,
            script_name=f"Remover {len(task_names)} Tarefa(s)",
            script_content=ps_script,
            module_name="[Scheduler] Remoção",
            on_finish=lambda t, s, d: self._on_remove_success(d),
            on_error=lambda t, e: self._on_task_error(e)
        )

    def toggle_task(self, task_name: str, action: str):
        target = self.inp_target.text().strip()
        if not target:
            return QMessageBox.warning(self, "Aviso", "Informe o computador alvo.")

        try:
            ps_script = load_ps_template(
                "scheduler", "toggle_task",
                task_name=task_name,
                action=action
            )
        except PsTemplateError as e:
            return QMessageBox.critical(self, "Erro", f"Falha no template:\n{e}")

        self.btn_fetch.setEnabled(False)
        self.btn_fetch.setText("Processando...")

        self.queue_manager.add_task(
            target_pc=target,
            script_name=f"Tarefa: {action} ({task_name})",
            script_content=ps_script,
            module_name="[Scheduler] Controle",
            on_finish=lambda t, s, d: self._on_toggle_finished(d),
            on_error=lambda t, e: self._on_task_error(e)
        )

    def _on_toggle_finished(self, data):
        data = data if isinstance(data, dict) else {}
        msg = data.get("Mensagem", "Operação concluída.")
        QMessageBox.information(self, "Sucesso", fix_mojibake(str(msg)))
        self.fetch_tasks()

    def _on_remove_success(self, data):
        data = data if isinstance(data, dict) else {}
        self.btn_remove.setEnabled(True)
        QMessageBox.information(self, "Sucesso", fix_mojibake(str(data.get("Mensagem", "Tarefas removidas."))))
        self.fetch_tasks()

    def _on_fetch_success(self, data):
        data = data if isinstance(data, dict) else {}
        self.btn_fetch.setEnabled(True)
        self.btn_fetch.setText("📋 Buscar Tarefas do Alvo")

        tasks = data.get("Tasks", [])
        if not isinstance(tasks, list):
            tasks = [tasks] if tasks else []

        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)

        for t in tasks:
            if not isinstance(t, dict):
                continue
            r = self.table.rowCount()
            self.table.insertRow(r)

            task_name = fix_mojibake(str(t.get("TaskName", "")))
            self.table.setItem(r, 0, QTableWidgetItem(task_name))

            status_str = fix_mojibake(str(t.get("Status", "")))
            situacao = "Pausada" if "Disabled" in status_str else "Ativa"
            item_situacao = QTableWidgetItem(situacao)
            item_situacao.setForeground(Qt.GlobalColor.red if situacao == "Pausada" else Qt.GlobalColor.green)
            self.table.setItem(r, 1, item_situacao)

            item_status = QTableWidgetItem(status_str)
            item_status.setForeground(
                Qt.GlobalColor.green if status_str.lower() in ("ready", "pronto", "running", "em execução")
                else Qt.GlobalColor.darkYellow
            )
            self.table.setItem(r, 2, item_status)

            self.table.setItem(r, 3, QTableWidgetItem(fix_mojibake(str(t.get("Trigger", "Desconhecido")))))
            self.table.setItem(r, 4, QTableWidgetItem(fix_mojibake(str(t.get("LastRun", "N/A")))))
            self.table.setItem(r, 5, QTableWidgetItem(fix_mojibake(str(t.get("NextRun", "N/A")))))

            action_widget = QWidget()
            action_layout = QHBoxLayout(action_widget)
            action_layout.setContentsMargins(2, 2, 2, 2)
            action_layout.setSpacing(5)

            if situacao == "Ativa":
                btn_pause = ActionButton("⏸ Pausar", variant="warning")
                btn_pause.setFixedHeight(24)
                btn_pause.clicked.connect(lambda checked, tn=task_name: self.toggle_task(tn, "Pause"))
                action_layout.addWidget(btn_pause)
            else:
                btn_resume = ActionButton("▶ Retomar", variant="success")
                btn_resume.setFixedHeight(24)
                btn_resume.clicked.connect(lambda checked, tn=task_name: self.toggle_task(tn, "Resume"))
                action_layout.addWidget(btn_resume)

            action_layout.addStretch()
            self.table.setCellWidget(r, 6, action_widget)

        self.table.setSortingEnabled(True)

    def _clear_editing_state(self):
        self._editing_task_name = None
        self.lbl_editing.setText("")
        self.btn_cancel_edit.hide()

    def _apply_trigger_from_text(self, trigger_text: str):
        low = (trigger_text or "").lower()
        if "boot" in low or "inicial" in low:
            idx = self.cmb_trigger.findText("Ao Iniciar o Computador (Boot)")
        elif "logon" in low:
            idx = self.cmb_trigger.findText("Ao Fazer Logon")
        elif "weekly" in low or "semanal" in low:
            idx = self.cmb_trigger.findText("Semanalmente")
        elif "once" in low or "uma vez" in low:
            idx = self.cmb_trigger.findText("Uma vez (Data/Hora específica)")
        else:
            idx = self.cmb_trigger.findText("Diariamente")

        if idx >= 0:
            self.cmb_trigger.setCurrentIndex(idx)
        self._toggle_trigger_options()

    def edit_selected_task(self):
        selected_rows = sorted(list(set(idx.row() for idx in self.table.selectedIndexes())))
        if len(selected_rows) != 1:
            return QMessageBox.warning(
                self, "Aviso",
                "Selecione exatamente uma tarefa na tabela para editar."
            )

        row = selected_rows[0]
        name_item = self.table.item(row, 0)
        trigger_item = self.table.item(row, 3)
        if not name_item:
            return QMessageBox.warning(self, "Aviso", "Não foi possível ler o nome da tarefa selecionada.")

        task_name = name_item.text().strip()
        trigger_text = trigger_item.text().strip() if trigger_item else ""

        script_idx = self.cmb_scripts.findText(task_name, Qt.MatchFlag.MatchFixedString)
        if script_idx >= 0:
            self.cmb_scripts.setCurrentIndex(script_idx)

        self._apply_trigger_from_text(trigger_text)
        self._editing_task_name = task_name
        self.lbl_editing.setText(f"Editando: {task_name}")
        self.btn_cancel_edit.show()
        self.inp_target.setFocus()

    def _on_task_done(self, msg, data):
        data = data if isinstance(data, dict) else {}
        self._clear_editing_state()
        self.btn_schedule.setEnabled(True)
        self.btn_schedule.setText("⏱ Agendar Tarefa no Alvo")
        QMessageBox.information(self, "Concluído", fix_mojibake(str(data.get("Mensagem", msg))))
        self.fetch_tasks()

    def _on_task_error(self, err_msg):
        self.btn_schedule.setEnabled(True)
        self.btn_schedule.setText("⏱ Agendar Tarefa no Alvo")
        self.btn_fetch.setEnabled(True)
        self.btn_fetch.setText("📋 Buscar Tarefas do Alvo")
        self.btn_remove.setEnabled(True)
        QMessageBox.critical(self, "Erro Remoto", fix_mojibake(str(err_msg)))
