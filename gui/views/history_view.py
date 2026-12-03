import json
import os
from datetime import datetime, timedelta
from functools import total_ordering

from PyQt6.QtCore import QDate, QDateTime, Qt, QTime
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDateTimeEdit,
    QDialog,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.enums import ExecutionStatus
from core.logger import get_logger
from core.text_utils import fix_mojibake
from domain.services.audit_service import AuditService, extract_json_from_result, format_duration
from gui.views.base_view import sanitize_filename
from gui.widgets.ui_components import ActionButton, SecondaryButton
from infrastructure.repositories.execution_repository import ExecutionRepository

MODE_EXACT_DATE = "Data exata"
MODE_DATETIME_RANGE = "Intervalo de data/hora (De / Até)"
STYLE_DATE_INPUT = "padding: 0 6px;"
LBL_AVISO = "Aviso"
LBL_SUCESSO = "Sucesso"


def _item_sort_key(item: QTreeWidgetItem, column: int) -> tuple[int, float, str]:
    tree = item.treeWidget()
    active_col = tree.sortColumn() if tree is not None else column
    if active_col in (0, 10):
        active_col = 3

    if active_col == 2:
        try:
            return (0, float(int(item.text(active_col))), "")
        except ValueError:
            return (1, 0.0, item.text(active_col))

    if active_col == 5:
        val = item.data(5, Qt.ItemDataRole.UserRole)
        num = float(val) if val is not None else -1.0
        return (0, num, "")

    return (1, 0.0, item.text(active_col))


@total_ordering
class LogTreeWidgetItem(QTreeWidgetItem):
    def __eq__(self, other):
        if not isinstance(other, QTreeWidgetItem):
            return NotImplemented
        return _item_sort_key(self, 3) == _item_sort_key(other, 3)

    def __lt__(self, other):
        if not isinstance(other, QTreeWidgetItem):
            return NotImplemented
        return _item_sort_key(self, 3) < _item_sort_key(other, 3)


class JsonDetailDialog(QDialog):
    def __init__(self, json_string, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Detalhes da Execução (JSON)")
        self.resize(720, 500)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        text_edit = QTextEdit()
        text_edit.setReadOnly(True)
        text_edit.setStyleSheet(
            "font-family: Consolas, monospace; font-size: 13px; "
            "background-color: #1e1e1e; color: #d4d4d4; padding: 10px; "
            "border-radius: 4px; border: 1px solid #444;"
        )

        parsed_json = extract_json_from_result(json_string)
        if parsed_json is not None:
            formatted_json = json.dumps(parsed_json, indent=4, ensure_ascii=False)
            text_edit.setPlainText(fix_mojibake(formatted_json))
        else:
            text_edit.setPlainText(fix_mojibake(str(json_string or "")))

        layout.addWidget(text_edit)

        btn_close = ActionButton("Fechar", variant="primary")
        btn_close.clicked.connect(self.close)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        btn_layout.addWidget(btn_close)
        btn_layout.addStretch()

        layout.addLayout(btn_layout)


class HistoryView(QWidget):
    def __init__(self, main_window_ref=None):
        super().__init__()
        self.main_window = main_window_ref
        self.repo = ExecutionRepository()
        self.audit_service = AuditService(self.repo)
        self.view_mode = "ativos"
        self.sort_col = 3
        self.sort_order = Qt.SortOrder.DescendingOrder
        self._last_clicked_row = -1
        self._setup_ui()

    def _configure_popup_calendar(self, widget: QDateEdit | QDateTimeEdit) -> None:
        cal = widget.calendarWidget()
        if cal is not None:
            cal.setMinimumWidth(320)
            cal.setMinimumHeight(240)

    def _build_filter_group(self) -> QGroupBox:
        filter_group = QGroupBox("Filtros de Pesquisa")
        control_bar = QHBoxLayout(filter_group)
        control_bar.setContentsMargins(15, 20, 15, 15)
        control_bar.setSpacing(10)

        self.chk_date_filter = QCheckBox("Data:")
        self.chk_date_filter.setFixedHeight(32)
        self.chk_date_filter.setStyleSheet("font-weight: bold; color: #4a90e2;")
        self.chk_date_filter.stateChanged.connect(self.apply_filters)
        self.chk_date_filter.toggled.connect(self._on_date_filter_toggled)
        control_bar.addWidget(self.chk_date_filter)

        self.cmb_date_mode = QComboBox()
        self.cmb_date_mode.setFixedHeight(32)
        self.cmb_date_mode.addItems([
            MODE_EXACT_DATE,
            MODE_DATETIME_RANGE,
            "Últimas 2 horas",
            "Últimas 12 horas",
            "Últimas 24 horas",
            "Últimos 7 dias",
            "Últimos 30 dias"
        ])
        self.cmb_date_mode.setEnabled(False)
        self.cmb_date_mode.currentTextChanged.connect(self._on_date_mode_changed)
        control_bar.addWidget(self.cmb_date_mode)

        self.dt_filter = QDateEdit(QDate.currentDate())
        self.dt_filter.setFixedHeight(32)
        self.dt_filter.setCalendarPopup(True)
        self.dt_filter.setDisplayFormat("dd/MM/yyyy")
        self.dt_filter.setStyleSheet(STYLE_DATE_INPUT)
        self.dt_filter.setEnabled(False)
        self._configure_popup_calendar(self.dt_filter)
        self.dt_filter.dateChanged.connect(self.apply_filters)
        control_bar.addWidget(self.dt_filter)

        self.lbl_from = QLabel("De:")
        self.lbl_from.setVisible(False)
        control_bar.addWidget(self.lbl_from)

        self.dt_filter_start = QDateTimeEdit(QDateTime(QDate.currentDate(), QTime(0, 0)))
        self.dt_filter_start.setFixedHeight(32)
        self.dt_filter_start.setCalendarPopup(True)
        self.dt_filter_start.setDisplayFormat("dd/MM/yyyy HH:mm")
        self.dt_filter_start.setStyleSheet(STYLE_DATE_INPUT)
        self.dt_filter_start.setEnabled(False)
        self.dt_filter_start.setVisible(False)
        self._configure_popup_calendar(self.dt_filter_start)
        self.dt_filter_start.dateTimeChanged.connect(self.apply_filters)
        control_bar.addWidget(self.dt_filter_start)

        self.lbl_to = QLabel("Até:")
        self.lbl_to.setVisible(False)
        control_bar.addWidget(self.lbl_to)

        self.dt_filter_end = QDateTimeEdit(QDateTime(QDate.currentDate(), QTime(23, 59)))
        self.dt_filter_end.setFixedHeight(32)
        self.dt_filter_end.setCalendarPopup(True)
        self.dt_filter_end.setDisplayFormat("dd/MM/yyyy HH:mm")
        self.dt_filter_end.setStyleSheet(STYLE_DATE_INPUT)
        self.dt_filter_end.setEnabled(False)
        self.dt_filter_end.setVisible(False)
        self._configure_popup_calendar(self.dt_filter_end)
        self.dt_filter_end.dateTimeChanged.connect(self.apply_filters)
        control_bar.addWidget(self.dt_filter_end)

        control_bar.addSpacing(10)

        self.cmb_filter_status = QComboBox()
        self.cmb_filter_status.setFixedHeight(32)
        self.cmb_filter_status.addItems([
            "Todos os Status",
            ExecutionStatus.SUCCESS.value,
            ExecutionStatus.ERROR.value,
            ExecutionStatus.WARNING.value,
            ExecutionStatus.PENDING.value
        ])
        self.cmb_filter_status.setStyleSheet("padding: 0 10px; font-weight: bold;")
        self.cmb_filter_status.currentTextChanged.connect(self.apply_filters)
        control_bar.addWidget(self.cmb_filter_status)

        self.inp_search = QLineEdit()
        self.inp_search.setFixedHeight(32)
        self.inp_search.setPlaceholderText("🔍 Buscar livre em texto...")
        self.inp_search.setStyleSheet("padding: 0 10px; font-size: 13px;")
        self.inp_search.textChanged.connect(self.apply_filters)
        control_bar.addWidget(self.inp_search, stretch=1)

        return filter_group

    def _build_tree_widget(self) -> QTreeWidget:
        tree = QTreeWidget()
        tree.setHeaderLabels([
            "[✓]", "Alvo (Computador)", "ID", "Início", "Fim", "Tempo",
            "Módulo", "Ação / Script", "Técnico", "Status", "Ações"
        ])
        tree.setAlternatingRowColors(True)
        tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        tree.setSortingEnabled(True)
        tree.setRootIsDecorated(False)

        widths = [38, 180, 50, 140, 140, 80, 120, 180, 100, 100]
        header = tree.header()
        if header is not None:
            header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
            for idx, width in enumerate(widths):
                header.resizeSection(idx, width)
            header.setStretchLastSection(True)
            header.sectionClicked.connect(self.on_header_clicked)

        tree.itemDoubleClicked.connect(self.on_item_double_clicked)
        tree.itemClicked.connect(self.on_item_clicked)
        return tree

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        header_layout = QHBoxLayout()
        self.lbl_title = QLabel("Histórico e Auditoria por Máquina")
        self.lbl_title.setStyleSheet("font-size: 24px; font-weight: bold; color: #4a90e2;")
        header_layout.addWidget(self.lbl_title)
        header_layout.addStretch()

        self.btn_export = ActionButton("📄 Exportar Relatório", variant="success")
        self.btn_export.clicked.connect(self.exportar_txt)
        header_layout.addWidget(self.btn_export)

        self.btn_batch_res = ActionButton("↩ Restaurar", variant="primary")
        self.btn_batch_res.clicked.connect(self.batch_restore)
        self.btn_batch_res.setVisible(False)
        header_layout.addWidget(self.btn_batch_res)

        self.btn_batch_del = ActionButton("🗑️ Excluir Selecionados", variant="danger")
        self.btn_batch_del.clicked.connect(self.batch_delete)
        header_layout.addWidget(self.btn_batch_del)

        self.btn_empty_trash = ActionButton("💥 Esvaziar Lixeira", variant="danger")
        self.btn_empty_trash.clicked.connect(self.empty_trash)
        self.btn_empty_trash.setVisible(False)
        header_layout.addWidget(self.btn_empty_trash)

        self.btn_toggle_view = ActionButton("🗑️ Ver Lixeira", variant="warning")
        self.btn_toggle_view.clicked.connect(self.toggle_view)
        header_layout.addWidget(self.btn_toggle_view)

        self.btn_refresh = SecondaryButton("↻ Atualizar")
        self.btn_refresh.clicked.connect(self.load_logs)
        header_layout.addWidget(self.btn_refresh)

        layout.addLayout(header_layout)
        layout.addWidget(self._build_filter_group())

        selection_bar = QHBoxLayout()
        selection_bar.setContentsMargins(6, 0, 0, 0)
        self.chk_select_all = QCheckBox("Selecionar Todos (Visíveis)")
        self.chk_select_all.setFixedHeight(24)
        self.chk_select_all.setStyleSheet("font-weight: bold; color: #4a90e2;")
        self.chk_select_all.stateChanged.connect(self.toggle_select_all)
        selection_bar.addWidget(self.chk_select_all)

        selection_bar.addStretch()

        selection_bar.addWidget(QLabel("Exibir:"))
        self.cmb_limit = QComboBox()
        self.cmb_limit.setFixedHeight(24)
        self.cmb_limit.addItems(["10", "20", "50", "100", "Todos"])
        self.cmb_limit.setCurrentText("50")
        self.cmb_limit.setStyleSheet("padding: 0 5px;")
        self.cmb_limit.currentTextChanged.connect(self.load_logs)
        selection_bar.addWidget(self.cmb_limit)

        layout.addLayout(selection_bar)

        self.tree = self._build_tree_widget()
        layout.addWidget(self.tree)

    def on_item_clicked(self, item, column):
        """Lógica para Shift+Click no Checkbox"""
        if item is None:
            return
        current_row = self.tree.indexOfTopLevelItem(item)
        modifiers = QApplication.keyboardModifiers()

        if modifiers == Qt.KeyboardModifier.ShiftModifier and self._last_clicked_row != -1:
            start_row = min(self._last_clicked_row, current_row)
            end_row = max(self._last_clicked_row, current_row)

            start_item = self.tree.topLevelItem(self._last_clicked_row)
            state_to_apply = start_item.checkState(0) if start_item is not None else Qt.CheckState.Checked

            for r in range(start_row, end_row + 1):
                row_item = self.tree.topLevelItem(r)
                if row_item is not None and not row_item.isHidden():
                    row_item.setCheckState(0, state_to_apply)
        else:
            current_state = item.checkState(0)
            new_state = Qt.CheckState.Unchecked if current_state == Qt.CheckState.Checked else Qt.CheckState.Checked
            item.setCheckState(0, new_state)

        self._last_clicked_row = current_row

    def _on_date_filter_toggled(self, enabled: bool):
        self.cmb_date_mode.setEnabled(enabled)
        self._on_date_mode_changed(self.cmb_date_mode.currentText())

    def _on_date_mode_changed(self, mode: str):
        enabled = self.chk_date_filter.isChecked()
        is_exact = (not enabled) or (mode == MODE_EXACT_DATE)
        is_range = enabled and (mode == MODE_DATETIME_RANGE)

        self.dt_filter.setVisible(is_exact)
        self.dt_filter.setEnabled(enabled and mode == MODE_EXACT_DATE)

        self.lbl_from.setVisible(is_range)
        self.dt_filter_start.setVisible(is_range)
        self.dt_filter_start.setEnabled(is_range)

        self.lbl_to.setVisible(is_range)
        self.dt_filter_end.setVisible(is_range)
        self.dt_filter_end.setEnabled(is_range)
        self.apply_filters()

    @staticmethod
    def _parse_log_datetime(raw_text: str):
        txt = (raw_text or "").strip()
        if not txt or txt == "-":
            return None
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M"):
            try:
                return datetime.strptime(txt[:19], fmt)
            except ValueError:
                continue
        return None

    @staticmethod
    def _format_duration(seconds: float) -> str:
        return format_duration(seconds)

    def _apply_sort_indicator(self) -> None:
        self.tree.sortItems(self.sort_col, self.sort_order)
        header = self.tree.header()
        if header is not None:
            header.setSortIndicator(self.sort_col, self.sort_order)

    def on_header_clicked(self, logical_index):
        if logical_index in (0, 10):
            self._apply_sort_indicator()
            return

        if self.sort_col == logical_index:
            self.sort_order = (
                Qt.SortOrder.DescendingOrder
                if self.sort_order == Qt.SortOrder.AscendingOrder
                else Qt.SortOrder.AscendingOrder
            )
        else:
            self.sort_col = logical_index
            self.sort_order = Qt.SortOrder.AscendingOrder
        self._apply_sort_indicator()

    def on_item_double_clicked(self, item, column):
        if item is not None and column != 0:
            json_data = item.data(10, Qt.ItemDataRole.UserRole)
            if json_data:
                self.show_details(json_data)

    def _matches_date_criteria(
        self,
        item: QTreeWidgetItem,
        mode: str,
        filter_date_str: str,
        dt_start: datetime,
        dt_end: datetime,
        now: datetime,
    ) -> bool:
        log_dt = self._parse_log_datetime(item.text(3))
        if mode == MODE_EXACT_DATE:
            return item.text(3).startswith(filter_date_str)
        if mode == MODE_DATETIME_RANGE:
            return bool(log_dt and dt_start <= log_dt <= dt_end)

        window_map = {
            "Últimas 2 horas": timedelta(hours=2),
            "Últimas 12 horas": timedelta(hours=12),
            "Últimas 24 horas": timedelta(hours=24),
            "Últimos 7 dias": timedelta(days=7),
            "Últimos 30 dias": timedelta(days=30),
        }
        delta = window_map.get(mode)
        if delta is None:
            return True
        return bool(log_dt and log_dt >= (now - delta))

    def _row_matches_filters(
        self,
        item: QTreeWidgetItem,
        search_text: str,
        status_filter: str,
        use_date: bool,
        mode: str,
        filter_date_str: str,
        dt_start: datetime,
        dt_end: datetime,
        now: datetime,
    ) -> bool:
        if status_filter != "Todos os Status" and item.text(9) != status_filter:
            return False

        if search_text:
            row_text = f"{item.text(1)} {item.text(6)} {item.text(7)} {item.text(8)}".lower()
            if search_text not in row_text:
                return False

        if use_date:
            return self._matches_date_criteria(item, mode, filter_date_str, dt_start, dt_end, now)

        return True

    def apply_filters(self):
        search_text = self.inp_search.text().lower().strip()
        status_filter = self.cmb_filter_status.currentText()
        use_date = self.chk_date_filter.isChecked()
        mode = self.cmb_date_mode.currentText()
        filter_date_str = self.dt_filter.date().toString("yyyy-MM-dd")
        dt_start = self.dt_filter_start.dateTime().toPyDateTime().replace(second=0, microsecond=0)
        dt_end = self.dt_filter_end.dateTime().toPyDateTime().replace(second=59, microsecond=999999)
        now = datetime.now()

        for i in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(i)
            if item is None:
                continue
            matched = self._row_matches_filters(
                item, search_text, status_filter, use_date, mode,
                filter_date_str, dt_start, dt_end, now
            )
            item.setHidden(not matched)

    def toggle_view(self):
        if self.view_mode == "ativos":
            self.view_mode = "lixeira"
            self.lbl_title.setText("Lixeira (Logs Excluídos)")
            self.btn_toggle_view.setText("↩ Voltar ao Histórico")
            self.btn_batch_del.setText("❌ Excluir Definitivamente")
            self.btn_batch_res.setVisible(True)
            self.btn_empty_trash.setVisible(True)
        else:
            self.view_mode = "ativos"
            self.lbl_title.setText("Histórico e Auditoria por Máquina")
            self.btn_toggle_view.setText("🗑️ Ver Lixeira")
            self.btn_batch_del.setText("🗑 Excluir Selecionados")
            self.btn_batch_res.setVisible(False)
            self.btn_empty_trash.setVisible(False)
        self.chk_select_all.setChecked(False)
        self.inp_search.clear()
        self.chk_date_filter.setChecked(False)
        self.load_logs()

    def toggle_select_all(self, state):
        is_checked = (state == Qt.CheckState.Checked.value)
        target_state = Qt.CheckState.Checked if is_checked else Qt.CheckState.Unchecked
        for i in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(i)
            if item is not None and not item.isHidden():
                item.setCheckState(0, target_state)

    def get_selected_ids(self):
        selected_ids = []
        for i in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(i)
            if item is not None and not item.isHidden() and item.checkState(0) == Qt.CheckState.Checked:
                selected_ids.append(int(item.text(2)))
        return selected_ids

    def batch_delete(self):
        ids = self.get_selected_ids()
        if not ids:
            QMessageBox.warning(self, LBL_AVISO, "Marque o checkbox de pelo menos um log visível.")
            return

        if self.view_mode == "ativos":
            self.repo.soft_delete_many(ids)
        else:
            reply = QMessageBox.question(
                self, "Excluir Definitivamente",
                f"Deseja excluir permanentemente os {len(ids)} logs selecionados?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if reply == QMessageBox.StandardButton.Yes:
                self.repo.hard_delete_many(ids)

        self.chk_select_all.setChecked(False)
        self.load_logs()

    def batch_restore(self):
        ids = self.get_selected_ids()
        if not ids:
            return
        self.repo.restore_many(ids)
        self.chk_select_all.setChecked(False)
        self.load_logs()

    def empty_trash(self):
        reply = QMessageBox.question(
            self, "Esvaziar Lixeira",
            "Apagar TODOS os logs da lixeira definitivamente?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.repo.empty_trash()
            self.load_logs()

    def _build_log_tree_item(self, row: tuple) -> LogTreeWidgetItem:
        log_id, start_time, target_pc, script_name, status, result_data = row[:6]
        pc = target_pc if target_pc else "Desconhecido"
        technician = row[6] if len(row) > 6 and row[6] else "N/A"
        module = row[7] if len(row) > 7 and row[7] else "Geral"

        metrics = self.audit_service.parse_execution_metrics(start_time, result_data)
        status_clean = ExecutionStatus.normalize(status)

        child_item = LogTreeWidgetItem(self.tree, [
            "", f"🖥️ {pc}", str(log_id), metrics["inicio"], metrics["fim"], metrics["duracao"],
            str(module), str(script_name), str(technician), status_clean, ""
        ])

        color_map = {
            ExecutionStatus.SUCCESS.value: Qt.GlobalColor.green,
            ExecutionStatus.ERROR.value: Qt.GlobalColor.red,
            ExecutionStatus.WARNING.value: Qt.GlobalColor.darkYellow,
        }
        fg_color = color_map.get(status_clean)
        if fg_color is not None:
            child_item.setForeground(9, fg_color)

        child_item.setCheckState(0, Qt.CheckState.Unchecked)
        child_item.setData(5, Qt.ItemDataRole.UserRole, metrics["seconds"])
        child_item.setData(10, Qt.ItemDataRole.UserRole, result_data)

        action_widget = QWidget()
        action_layout = QHBoxLayout(action_widget)
        action_layout.setContentsMargins(2, 2, 2, 2)
        btn_view = ActionButton("📄 JSON", variant="primary")
        btn_view.setFixedHeight(24)
        btn_view.clicked.connect(lambda checked, js_str=result_data: self.show_details(js_str))
        action_layout.addWidget(btn_view)
        action_layout.addStretch()
        self.tree.setItemWidget(child_item, 10, action_widget)
        return child_item

    def load_logs(self):
        self.tree.setSortingEnabled(False)
        self.tree.clear()
        self._last_clicked_row = -1

        limit_str = self.cmb_limit.currentText()
        limit = 10000 if limit_str == "Todos" else int(limit_str)
        rows = self.repo.list_executions(deleted=(self.view_mode == "lixeira"), limit=limit)

        for row in rows:
            self._build_log_tree_item(row)

        self.tree.setSortingEnabled(True)
        self._apply_sort_indicator()
        self.apply_filters()

    def _export_single_report(self, log_id: int) -> None:
        conteudo_final = self.audit_service.generate_audit_report([log_id])
        row = self.repo.get_by_id(log_id)
        if row:
            data_bruta, pc, script = row[0], row[1], row[2]
            raw_name = f"{pc}_{str(data_bruta)[:19]}_{script}".replace(" ", "_")
            default_filename = f"{sanitize_filename(raw_name)}.txt"
        else:
            default_filename = "Relatorio_SARCC.txt"

        file_path, _ = QFileDialog.getSaveFileName(self, "Salvar Relatório", default_filename, "Text Files (*.txt)")
        if file_path:
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(conteudo_final)
            QMessageBox.information(self, LBL_SUCESSO, "Relatório de Auditoria salvo!")

    def _export_batch_report(self, ids: list[int]) -> None:
        conteudo_final = self.audit_service.generate_audit_report(ids)
        agora_safe = datetime.now().strftime("%Y%m%d_%H%M")
        default_filename = f"Lote_{len(ids)}_Registros_{agora_safe}.txt"

        file_path, _ = QFileDialog.getSaveFileName(self, "Salvar Relatório em Lote", default_filename, "Text Files (*.txt)")
        if file_path:
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(conteudo_final)
            QMessageBox.information(self, LBL_SUCESSO, "Relatório em Lote salvo!")

    def exportar_txt(self):
        ids = self.get_selected_ids()
        if not ids:
            QMessageBox.warning(self, LBL_AVISO, "Marque o checkbox de pelo menos uma linha para exportar.")
            return

        if len(ids) == 1:
            self._export_single_report(ids[0])
            return

        dialog = QMessageBox(self)
        dialog.setWindowTitle("Formato de Exportação")
        dialog.setText(f"Você selecionou {len(ids)} registros.\nComo deseja exportar os relatórios?")
        dialog.setIcon(QMessageBox.Icon.Question)

        dialog.addButton("Lote (Único)", QMessageBox.ButtonRole.AcceptRole)
        btn_separado = dialog.addButton("Separados", QMessageBox.ButtonRole.ActionRole)
        btn_cancel = dialog.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)

        dialog.exec()
        clicked = dialog.clickedButton()

        if clicked == btn_cancel or clicked is None:
            return
        if clicked == btn_separado:
            self._exportar_separado(ids)
        else:
            self._export_batch_report(ids)

    def _exportar_separado(self, ids):
        """Exporta cada log selecionado em um arquivo .txt individual."""
        pasta_destino = QFileDialog.getExistingDirectory(self, "Selecione a Pasta de Destino para os Relatórios Separados")
        if not pasta_destino:
            return

        exportados = 0
        falhas = 0

        for log_id in ids:
            try:
                row = self.repo.get_by_id(log_id)
                if not row:
                    continue

                conteudo = self.audit_service.generate_audit_report([log_id])
                data_bruta, pc, script = row[0], row[1], row[2]
                raw_name = f"{pc}_{str(data_bruta)[:19]}_{script}".replace(" ", "_")
                filename = f"{sanitize_filename(raw_name)}.txt"
                file_path = os.path.join(pasta_destino, filename)

                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(conteudo)
                exportados += 1
            except Exception as e:
                get_logger(__name__).error(f"Falha ao exportar log {log_id}: {e}", exc_info=True)
                falhas += 1

        if falhas > 0:
            QMessageBox.warning(
                self, "Exportação Concluída com Avisos",
                f"{exportados} relatório(s) exportado(s) com sucesso.\n{falhas} relatório(s) falharam."
            )
        else:
            QMessageBox.information(
                self, LBL_SUCESSO,
                f"{exportados} relatório(s) individual(is) exportado(s) para:\n{pasta_destino}"
            )

    def show_details(self, json_string):
        dialog = JsonDetailDialog(json_string, self)
        dialog.exec()

    def showEvent(self, event):
        super().showEvent(event)
        self.inp_search.setFocus()
        self.load_logs()
