from pathlib import Path
from typing import Any

from PyQt6.QtCore import QRegularExpression, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
    QFont,
    QKeySequence,
    QShortcut,
    QSyntaxHighlighter,
    QTextCharFormat,
)
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from core.config import CATEGORY_TIMEOUTS
from core.logger import get_logger
from domain.services.script_service import ScriptService
from gui.views.base_view import BaseView, sanitize_filename
from gui.widgets.code_editor import CodeEditorWidget
from infrastructure.repositories.script_repository import ScriptRepository

log = get_logger(__name__)

BTN_BASE_STYLE = "padding: 0 10px; font-weight: bold; border-radius: 4px;"
MSG_WARNING = "Aviso"
CATEGORY_ROLE = Qt.ItemDataRole.UserRole + 1


class ScriptTreeWidget(QTreeWidget):
    """Árvore de scripts com suporte a arrastar e soltar (multi-seleção) entre categorias."""

    scriptsDropped = pyqtSignal(list, str, arguments=["scripts", "target_category"])

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)

    def _selected_script_dicts(self) -> list[dict[str, Any]]:
        scripts: list[dict[str, Any]] = []
        for item in self.selectedItems():
            data = item.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(data, dict):
                scripts.append(data)
        return scripts

    @staticmethod
    def _resolve_target_category(target_item: QTreeWidgetItem | None) -> str | None:
        if target_item is None:
            return None
        cat_name = target_item.data(0, CATEGORY_ROLE)
        if isinstance(cat_name, str) and cat_name.strip():
            return cat_name.strip()
        parent = target_item.parent()
        if parent is not None:
            parent_cat = parent.data(0, CATEGORY_ROLE)
            if isinstance(parent_cat, str) and parent_cat.strip():
                return parent_cat.strip()
        return None

    def dragEnterEvent(self, event: QDragEnterEvent | None):
        if event is None:
            return
        if event.source() is self and self._selected_script_dicts():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent | None):
        if event is None:
            return
        if event.source() is not self:
            event.ignore()
            return
        target_item = self.itemAt(event.position().toPoint())
        if self._resolve_target_category(target_item) is not None:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent | None):
        if event is None:
            return
        if event.source() is not self:
            event.ignore()
            return

        scripts = self._selected_script_dicts()
        target_item = self.itemAt(event.position().toPoint())
        target_category = self._resolve_target_category(target_item)

        if not scripts or not target_category:
            event.ignore()
            return

        event.acceptProposedAction()
        self.scriptsDropped.emit(scripts, target_category)


class PowerShellHighlighter(QSyntaxHighlighter):
    def __init__(self, document):
        super().__init__(document)
        self.highlightingRules: list[tuple[QRegularExpression, QTextCharFormat]] = []

        keyword_format = QTextCharFormat()
        keyword_format.setForeground(QColor("#ff79c6"))
        keyword_format.setFontWeight(QFont.Weight.Bold)
        keywords = [
            "\\bif\\b", "\\belse\\b", "\\belseif\\b", "\\bforeach\\b",
            "\\bfor\\b", "\\bwhile\\b", "\\bdo\\b", "\\buntil\\b",
            "\\btry\\b", "\\bcatch\\b", "\\bfinally\\b", "\\bthrow\\b",
            "\\breturn\\b", "\\bbreak\\b", "\\bcontinue\\b", "\\bswitch\\b",
            "\\bfunction\\b", "\\bfilter\\b", "\\bworkflow\\b", "\\bclass\\b"
        ]
        for word in keywords:
            pattern = QRegularExpression(word, QRegularExpression.PatternOption.CaseInsensitiveOption)
            self.highlightingRules.append((pattern, keyword_format))

        variable_format = QTextCharFormat()
        variable_format.setForeground(QColor("#8be9fd"))
        pattern = QRegularExpression("\\$[a-zA-Z0-9_:]+")
        self.highlightingRules.append((pattern, variable_format))

        string_format = QTextCharFormat()
        string_format.setForeground(QColor("#f1fa8c"))
        pattern = QRegularExpression("\".*\"|'.*'")
        pattern.setPatternOptions(QRegularExpression.PatternOption.InvertedGreedinessOption)
        self.highlightingRules.append((pattern, string_format))

        comment_format = QTextCharFormat()
        comment_format.setForeground(QColor("#50fa7b"))
        pattern = QRegularExpression("#[^\n]*")
        self.highlightingRules.append((pattern, comment_format))

        self.multi_line_comment_format = QTextCharFormat()
        self.multi_line_comment_format.setForeground(QColor("#50fa7b"))
        self.comment_start_expression = QRegularExpression("<#")
        self.comment_end_expression = QRegularExpression("#>")

    def highlightBlock(self, text: str | None):
        if text is None:
            return
        for pattern, fmt in self.highlightingRules:
            match_iterator = pattern.globalMatch(text)
            while match_iterator.hasNext():
                match = match_iterator.next()
                self.setFormat(match.capturedStart(), match.capturedLength(), fmt)

        self.setCurrentBlockState(0)
        start_index = 0
        if self.previousBlockState() != 1:
            start_index = text.find("<#")

        while start_index >= 0:
            match = self.comment_end_expression.match(text, start_index)
            end_index = match.capturedStart()
            if end_index == -1:
                self.setCurrentBlockState(1)
                comment_length = len(text) - start_index
            else:
                comment_length = end_index - start_index + match.capturedLength()
            self.setFormat(start_index, comment_length, self.multi_line_comment_format)
            start_index = text.find("<#", start_index + comment_length)


class ScriptsView(BaseView):
    def __init__(self, main_window_ref=None):
        super().__init__(main_window_ref)
        self.repo = ScriptRepository()
        self.service = ScriptService(self.repo)
        self.current_script_id: int | None = None
        self._setup_ui()
        self.load_scripts_list()

    def _build_library_group(self) -> QGroupBox:
        lib_group = QGroupBox("Biblioteca de Scripts")
        lib_layout = QVBoxLayout(lib_group)
        lib_layout.setContentsMargins(15, 20, 15, 15)

        self.inp_search = QLineEdit()
        self.inp_search.setFixedHeight(32)
        self.inp_search.setPlaceholderText("🔍 Buscar script...")
        self.inp_search.setStyleSheet("padding: 0 10px; border-radius: 4px;")
        self.inp_search.textChanged.connect(self.filter_scripts)
        lib_layout.addWidget(self.inp_search)

        self.tree_scripts = ScriptTreeWidget()
        self.tree_scripts.setToolTip(
            "Dica: Selecione um ou vários scripts (Ctrl/Shift) e arraste para outra pasta de categoria."
        )
        self.tree_scripts.setStyleSheet("""
            QTreeWidget { font-size: 14px; padding: 5px; border: 1px solid #444; border-radius: 4px; }
            QTreeWidget::item { padding: 4px; }
        """)
        self.tree_scripts.itemClicked.connect(self.on_script_selected)
        self.tree_scripts.scriptsDropped.connect(self.on_scripts_dropped)
        lib_layout.addWidget(self.tree_scripts)

        lib_buttons_layout = QHBoxLayout()

        btn_novo = QPushButton("➕ Novo Script")
        btn_novo.setFixedHeight(32)
        btn_novo.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_novo.setStyleSheet(f"background-color: #2a7de1; color: white; {BTN_BASE_STYLE}")
        btn_novo.clicked.connect(self.prepare_new_script)

        btn_importar = QPushButton("📥 Importar Arquivos")
        btn_importar.setFixedHeight(32)
        btn_importar.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_importar.setStyleSheet(f"background-color: #5bc0de; color: black; {BTN_BASE_STYLE}")
        btn_importar.clicked.connect(self.import_script)

        lib_buttons_layout.addWidget(btn_novo)
        lib_buttons_layout.addWidget(btn_importar)
        lib_layout.addLayout(lib_buttons_layout)
        return lib_group

    def _build_editor_group(self) -> QGroupBox:
        editor_group = QGroupBox("Editor de Código (PowerShell)")
        editor_layout = QVBoxLayout(editor_group)
        editor_layout.setContentsMargins(15, 20, 15, 15)

        row1_layout = QHBoxLayout()
        self.inp_nome = QLineEdit()
        self.inp_nome.setFixedHeight(32)
        self.inp_nome.setPlaceholderText("Nome do Script (ex: Limpar Temp)")
        self.inp_nome.setStyleSheet("padding: 0 10px; font-size: 14px;")

        self.cmb_categoria = QComboBox()
        self.cmb_categoria.setFixedHeight(32)
        self.cmb_categoria.addItems(["Manutenção", "Rede", "Segurança", "Instalação", "Diagnóstico", "Outros"])
        self.cmb_categoria.setStyleSheet("padding: 0 10px;")
        self.cmb_categoria.currentTextChanged.connect(self._update_timeout_label)

        row1_layout.addWidget(QLabel("Nome:"))
        row1_layout.addWidget(self.inp_nome, stretch=2)
        row1_layout.addWidget(QLabel("Categoria:"))
        row1_layout.addWidget(self.cmb_categoria, stretch=1)

        self.lbl_timeout_info = QLabel("⏱ Timeout Padrão: -")
        self.lbl_timeout_info.setStyleSheet("color: #f0ad4e; font-weight: bold; margin-left: 10px;")
        row1_layout.addWidget(self.lbl_timeout_info)

        editor_layout.addLayout(row1_layout)

        row2_layout = QHBoxLayout()
        self.inp_descricao = QLineEdit()
        self.inp_descricao.setFixedHeight(32)
        self.inp_descricao.setPlaceholderText("Descreva o que este script faz...")
        self.inp_descricao.setStyleSheet("padding: 0 10px;")
        row2_layout.addWidget(QLabel("Descrição:"))
        row2_layout.addWidget(self.inp_descricao)
        editor_layout.addLayout(row2_layout)

        self.txt_codigo = CodeEditorWidget()
        self.txt_codigo.editor.setPlaceholderText("# Escreva seu código PowerShell aqui...\n\nWrite-Output 'Olá, SARCC!'")

        self.highlighter = PowerShellHighlighter(self.txt_codigo.editor.document())
        editor_layout.addWidget(self.txt_codigo)

        action_layout = QHBoxLayout()

        self.btn_exportar = QPushButton("📤 Exportar")
        self.btn_exportar.setFixedHeight(32)
        self.btn_exportar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_exportar.setStyleSheet("background-color: #666666; color: white; padding: 0 15px; font-weight: bold; border-radius: 4px;")
        self.btn_exportar.clicked.connect(self.export_script)
        self.btn_exportar.setToolTip("Exporta o script atual ou todos os selecionados na lista")

        self.btn_excluir = QPushButton("🗑️ Excluir")
        self.btn_excluir.setFixedHeight(32)
        self.btn_excluir.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_excluir.setStyleSheet("background-color: #d9534f; color: white; padding: 0 15px; font-weight: bold; border-radius: 4px;")
        self.btn_excluir.clicked.connect(self.delete_script)
        self.btn_excluir.setEnabled(False)

        self.btn_salvar = QPushButton("💾 Salvar Script")
        self.btn_salvar.setFixedHeight(32)
        self.btn_salvar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_salvar.setStyleSheet("background-color: #1e8a5e; color: white; padding: 0 20px; font-weight: bold; border-radius: 4px;")
        self.btn_salvar.clicked.connect(self.save_script)

        action_layout.addStretch()
        action_layout.addWidget(self.btn_exportar)
        action_layout.addWidget(self.btn_excluir)
        action_layout.addWidget(self.btn_salvar)
        editor_layout.addLayout(action_layout)

        return editor_group

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        title = QLabel("Gestor de Scripts Automáticos")
        title.setStyleSheet("font-size: 24px; font-weight: bold; color: #4a90e2; margin-bottom: 10px;")
        layout.addWidget(title)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        splitter.addWidget(self._build_library_group())
        splitter.addWidget(self._build_editor_group())
        splitter.setSizes([350, 650])
        layout.addWidget(splitter)

        shortcut_save = QShortcut(QKeySequence.StandardKey.Save, self)
        shortcut_save.activated.connect(self.save_script)

        shortcut_open = QShortcut(QKeySequence.StandardKey.Open, self)
        shortcut_open.activated.connect(self.import_script)

        shortcut_delete = QShortcut(QKeySequence.StandardKey.Delete, self)
        shortcut_delete.activated.connect(self.delete_script)

    def _update_timeout_label(self, categoria: str | None = None):
        resolved_category = self.cmb_categoria.currentText() if categoria is None else categoria
        timeout = CATEGORY_TIMEOUTS.get(resolved_category, 300)
        if timeout >= 3600:
            tempo_str = f"{timeout // 3600}h"
        else:
            tempo_str = f"{timeout // 60} min"

        self.lbl_timeout_info.setText(f"⏱ Timeout Padrão: {tempo_str}")

    def _populate_category_node(self, cat: str, items: list[tuple[int, str, str, str, str]]):
        cat_item = QTreeWidgetItem(self.tree_scripts, [f"📁 {cat}"])
        cat_item.setFlags(
            (cat_item.flags() & ~Qt.ItemFlag.ItemIsSelectable & ~Qt.ItemFlag.ItemIsDragEnabled)
            | Qt.ItemFlag.ItemIsDropEnabled
        )
        cat_item.setData(0, CATEGORY_ROLE, cat)
        cat_item.setForeground(0, Qt.GlobalColor.gray)
        cat_item.setExpanded(True)

        for script_id, nome, descricao, categoria, conteudo in sorted(items, key=lambda x: x[1].lower()):
            child_item = QTreeWidgetItem(cat_item, [f"📄 {nome}"])
            child_item.setFlags(
                (child_item.flags() | Qt.ItemFlag.ItemIsDragEnabled | Qt.ItemFlag.ItemIsDropEnabled)
            )
            child_item.setData(0, Qt.ItemDataRole.UserRole, {
                "id": script_id,
                "nome": nome,
                "descricao": descricao,
                "categoria": categoria,
                "conteudo": conteudo
            })

    def load_scripts_list(self):
        self.tree_scripts.clear()
        scripts = self.repo.list_all()

        categorias_dict: dict[str, list[tuple[int, str, str, str, str]]] = {}
        for s in scripts:
            cat = s[3] if s[3] else "Outros"
            categorias_dict.setdefault(cat, []).append(s)

        for cat in sorted(categorias_dict.keys()):
            self._populate_category_node(cat, categorias_dict[cat])

        if self.inp_search.text().strip():
            self.filter_scripts(self.inp_search.text())

    def on_scripts_dropped(self, scripts: list[dict[str, Any]], target_category: str):
        if not scripts or not target_category:
            return

        try:
            moved_count = self.service.move_scripts_to_category(scripts, target_category)
        except Exception as e:
            log.error(f"Falha ao mover scripts para '{target_category}': {e}", exc_info=True)
            QMessageBox.critical(self, "Erro ao Mover Scripts", f"Não foi possível mover os scripts:\n{e}")
            return

        if moved_count == 0:
            return

        log.info(f"{moved_count} script(s) movido(s) para a categoria '{target_category}'.")

        moved_ids = {s.get("id") for s in scripts}
        if self.current_script_id in moved_ids:
            idx = self.cmb_categoria.findText(target_category)
            if idx >= 0:
                self.cmb_categoria.setCurrentIndex(idx)
            self._update_timeout_label(target_category)

        self.load_scripts_list()

    def filter_scripts(self, text: str):
        search_text = text.lower().strip()
        for i in range(self.tree_scripts.topLevelItemCount()):
            cat_item = self.tree_scripts.topLevelItem(i)
            if cat_item is None:
                continue
            cat_has_visible_child = False

            for j in range(cat_item.childCount()):
                child = cat_item.child(j)
                if child is None:
                    continue
                script_name = child.text(0).lower()
                is_match = search_text in script_name
                child.setHidden(not is_match)
                if is_match:
                    cat_has_visible_child = True

            cat_item.setHidden(not cat_has_visible_child)

    def prepare_new_script(self):
        self.current_script_id = None
        self.inp_nome.clear()
        self.inp_descricao.clear()
        self.cmb_categoria.setCurrentIndex(0)
        self.txt_codigo.setPlainText("")
        self.btn_excluir.setEnabled(False)
        self.tree_scripts.clearSelection()
        self._update_timeout_label()
        self.inp_nome.setFocus()

    def on_script_selected(self, item: QTreeWidgetItem, column: int):
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(data, dict):
            return

        self.current_script_id = data["id"]
        self.inp_nome.setText(data["nome"])
        self.inp_descricao.setText(data["descricao"] or "")

        cat = data.get("categoria") or "Outros"
        index = self.cmb_categoria.findText(cat)
        if index >= 0:
            self.cmb_categoria.setCurrentIndex(index)
        else:
            outros_idx = self.cmb_categoria.findText("Outros")
            if outros_idx >= 0:
                self.cmb_categoria.setCurrentIndex(outros_idx)

        self.txt_codigo.setPlainText(data["conteudo"] or "")
        self.btn_excluir.setEnabled(True)

        self._update_timeout_label(self.cmb_categoria.currentText())

    def import_script(self):
        arquivos, _ = QFileDialog.getOpenFileNames(
            self, "Importar Scripts", "",
            "Arquivos Suportados (*.ps1 *.txt);;Todos os Arquivos (*.*)"
        )
        if not arquivos:
            return

        paths_to_import: list[str | Path] = list(arquivos)
        try:
            importados, atualizados = self.service.import_files(paths_to_import)
        except Exception as e:
            log.error(f"Falha ao importar scripts em lote: {e}", exc_info=True)
            QMessageBox.critical(self, "Erro na Importação", f"Ocorreu um erro durante a importação:\n{e}")
            return

        if importados > 0 or atualizados > 0:
            log.info(f"Importação concluída: {importados} novos, {atualizados} atualizados.")
            QMessageBox.information(
                self, "Importação Concluída",
                f"Processamento finalizado:\n• Novos importados: {importados}\n• Atualizados: {atualizados}"
            )
            self.load_scripts_list()
            self.prepare_new_script()

    def _export_single_script(self, conteudo: str):
        nome_sugerido = sanitize_filename(self.inp_nome.text().strip(), default="Script_SARCC")
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Exportar Script", f"{nome_sugerido}.ps1",
            "PowerShell Script (*.ps1);;Arquivo de Texto (*.txt)"
        )
        if not file_path:
            return
        try:
            Path(file_path).write_text(conteudo, encoding="utf-8")
            QMessageBox.information(self, "Sucesso", "Script exportado e salvo com sucesso!")
        except Exception as e:
            log.error(f"Falha ao salvar arquivo exportado em '{file_path}': {e}", exc_info=True)
            QMessageBox.critical(self, "Erro na Exportação", f"Falha ao salvar o arquivo:\n{e}")

    def export_script(self):
        selected_items = self.tree_scripts.selectedItems()
        script_items = [
            item.data(0, Qt.ItemDataRole.UserRole)
            for item in selected_items
            if isinstance(item.data(0, Qt.ItemDataRole.UserRole), dict)
        ]

        if len(script_items) > 1:
            pasta_destino = QFileDialog.getExistingDirectory(self, "Selecione a Pasta de Destino para os Scripts")
            if not pasta_destino:
                return
            try:
                sucesso = self.service.export_to_directory(script_items, pasta_destino)
                QMessageBox.information(self, "Exportação em Lote", f"{sucesso} arquivo(s) gerados na pasta selecionada!")
            except Exception as e:
                log.error(f"Falha na exportação em lote: {e}", exc_info=True)
                QMessageBox.critical(self, "Erro na Exportação", f"Falha ao exportar scripts:\n{e}")
            return

        conteudo = self.txt_codigo.toPlainText().strip()
        if not conteudo:
            QMessageBox.warning(self, MSG_WARNING, "Não há código no editor para ser exportado.")
            return
        self._export_single_script(conteudo)

    def _select_script_in_tree(self, nome: str):
        for i in range(self.tree_scripts.topLevelItemCount()):
            cat_item = self.tree_scripts.topLevelItem(i)
            if cat_item is None:
                continue
            for j in range(cat_item.childCount()):
                child = cat_item.child(j)
                if child is None:
                    continue
                data = child.data(0, Qt.ItemDataRole.UserRole)
                if isinstance(data, dict) and data.get("nome") == nome:
                    self.tree_scripts.setCurrentItem(child)
                    self.on_script_selected(child, 0)
                    return

    def save_script(self):
        nome = self.inp_nome.text().strip()
        descricao = self.inp_descricao.text().strip()
        categoria = self.cmb_categoria.currentText()
        conteudo = self.txt_codigo.toPlainText().strip()

        if not nome:
            QMessageBox.warning(self, MSG_WARNING, "O nome do script é obrigatório.")
            return
        if not conteudo:
            QMessageBox.warning(self, MSG_WARNING, "O código do script não pode estar vazio.")
            return

        try:
            if self.current_script_id is None:
                self.repo.create(nome, descricao, categoria, conteudo)
                log.info(f"Novo script criado: '{nome}' (categoria: {categoria})")
                QMessageBox.information(self, "Sucesso", "Novo script criado com sucesso!")
            else:
                self.repo.update(self.current_script_id, nome, descricao, categoria, conteudo)
                log.info(f"Script atualizado: '{nome}' (id={self.current_script_id})")
                QMessageBox.information(self, "Sucesso", "Script atualizado com sucesso!")
        except Exception as e:
            log.error(f"Falha ao salvar script '{nome}': {e}", exc_info=True)
            QMessageBox.critical(self, "Erro ao Salvar", f"Não foi possível salvar o script (verifique se o nome já existe):\n{e}")
            return

        self.load_scripts_list()
        self._select_script_in_tree(nome)

    def delete_script(self):
        selected_items = self.tree_scripts.selectedItems()
        scripts_to_delete = []
        for item in selected_items:
            data = item.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(data, dict):
                scripts_to_delete.append(data)

        if not scripts_to_delete:
            return

        reply = QMessageBox.question(
            self, "Excluir",
            f"Tem certeza que deseja excluir {len(scripts_to_delete)} script(s) permanentemente?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )

        if reply == QMessageBox.StandardButton.Yes:
            try:
                for script in scripts_to_delete:
                    self.repo.delete(script["id"])

                QMessageBox.information(self, "Excluído", f"{len(scripts_to_delete)} script(s) removido(s).")
                self.prepare_new_script()
                self.load_scripts_list()
            except Exception as e:
                QMessageBox.critical(self, "Erro ao Excluir", f"Erro: {e}")

    def showEvent(self, event):
        super().showEvent(event)
        self.load_scripts_list()
