"""Componentes de UI padronizados para o SARCC Enterprise."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QAbstractItemView, QLineEdit, QPushButton, QTableWidget

from gui.styles import COLORS


class ActionButton(QPushButton):
    """Botão padronizado com variantes de cor."""
    def __init__(self, text, variant="primary", parent=None):
        super().__init__(text, parent)
        self.setFixedHeight(32)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        bg_color = COLORS.get(variant, COLORS["primary"])
        text_color = COLORS["text_black"] if variant == "warning" else COLORS["text_white"]

        self.setStyleSheet(
            f"background-color: {bg_color}; color: {text_color}; "
            f"padding: 0 15px; font-weight: bold; border-radius: 4px;"
        )


class SecondaryButton(QPushButton):
    """Botão sem cor de fundo (apenas borda ou padrão do sistema)."""
    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setFixedHeight(32)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(
            "padding: 0 15px; font-weight: bold; border-radius: 4px;"
        )


class StandardTable(QTableWidget):
    """Tabela padronizada do SARCC."""
    def __init__(self, rows, columns, parent=None):
        super().__init__(rows, columns, parent)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(True)
        self.verticalHeader().setVisible(False)
        self.horizontalHeader().setStretchLastSection(True)
        self.setSortingEnabled(True)


class SearchInput(QLineEdit):
    """Input de busca padronizado."""
    def __init__(self, placeholder="🔍 Buscar...", parent=None):
        super().__init__(parent)
        self.setFixedHeight(32)
        self.setPlaceholderText(placeholder)
        self.setStyleSheet("padding: 0 10px;")
