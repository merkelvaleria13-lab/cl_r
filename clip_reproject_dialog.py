# -*- coding: utf-8 -*-
"""Диалог параметров: сбор данных, живая валидация и блокировка кнопки ОК."""

import glob
import os

from qgis.core import Qgis, QgsCoordinateReferenceSystem, QgsVectorLayer
from qgis.PyQt.QtGui import QIntValidator
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)


class ClipReprojectDialog(QDialog):
    """Собирает параметры и держит кнопку ОК активной только при валидной форме."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Clip & Reproject — параметры обработки")
        self.resize(540, 340)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)

        self.osm_dir_edit = QLineEdit()
        osm_dir_row = QHBoxLayout()
        osm_dir_row.addWidget(self.osm_dir_edit)
        osm_dir_btn = QPushButton("Обзор...")
        osm_dir_btn.clicked.connect(lambda: self._choose_dir(self.osm_dir_edit))
        osm_dir_row.addWidget(osm_dir_btn)
        form.addRow("Папка с OSM (*.shp):", osm_dir_row)

        self.adm_shp_edit = QLineEdit()
        adm_row = QHBoxLayout()
        adm_row.addWidget(self.adm_shp_edit)
        adm_btn = QPushButton("Обзор...")
        adm_btn.clicked.connect(lambda: self._choose_file(self.adm_shp_edit))
        adm_row.addWidget(adm_btn)
        form.addRow("Административный слой:", adm_row)

        self.field_combo = QComboBox()
        form.addRow("Поле атрибута:", self.field_combo)

        self.value_edit = QLineEdit()
        self.value_edit.setPlaceholderText("Например: Новосибирск")
        form.addRow("Значение атрибута:", self.value_edit)

        self.epsg_edit = QLineEdit()
        self.epsg_edit.setPlaceholderText("Например: 4326")
        self.epsg_edit.setValidator(QIntValidator(0, 999999, self))
        form.addRow("EPSG целевой СК:", self.epsg_edit)

        self.result_dir_edit = QLineEdit()
        result_row = QHBoxLayout()
        result_row.addWidget(self.result_dir_edit)
        result_btn = QPushButton("Обзор...")
        result_btn.clicked.connect(lambda: self._choose_dir(self.result_dir_edit))
        result_row.addWidget(result_btn)
        form.addRow("Папка результата:", result_row)

        self.add_map_check = QCheckBox("Отобразить результаты на карте")
        layout.addWidget(self.add_map_check)

        self.error_label = QLabel("")
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet("color: #b3261e;")
        layout.addWidget(self.error_label)

        self.ok_cancel = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok_cancel.accepted.connect(self.accept)
        self.ok_cancel.rejected.connect(self.reject)
        self.ok_button = self.ok_cancel.button(QDialogButtonBox.Ok)
        self.ok_button.setEnabled(False)
        layout.addWidget(self.ok_cancel)

        self.osm_dir_edit.textChanged.connect(self._update_ok)
        self.adm_shp_edit.textChanged.connect(self._on_adm_changed)
        self.field_combo.currentTextChanged.connect(self._update_ok)
        self.value_edit.textChanged.connect(self._update_ok)
        self.epsg_edit.textChanged.connect(self._update_ok)
        self.result_dir_edit.textChanged.connect(self._update_ok)

    def _choose_dir(self, edit):
        path = QFileDialog.getExistingDirectory(self, "Выберите папку")
        if path:
            edit.setText(path)

    def _choose_file(self, edit):
        path, _ = QFileDialog.getOpenFileName(self, "Выберите SHP-файл", "", "Shapefile (*.shp)")
        if path:
            edit.setText(path)

    def _on_adm_changed(self):
        """Перечитывает список полей админслоя и обновляет состояние кнопки ОК."""
        self.field_combo.clear()
        admin = self._load_admin(self.adm_shp_edit.text().strip())
        if admin is not None:
            self.field_combo.addItems([f.name() for f in admin.fields()])
        self._update_ok()

    def _load_admin(self, path):
        """Открывает админслой как QgsVectorLayer; возвращает None, если не читается."""
        if not path or not os.path.isfile(path):
            return None
        layer = QgsVectorLayer(path, os.path.basename(path), "ogr")
        return layer if layer.isValid() else None

    def _update_ok(self):
        """Включает ОК только при прохождении проверок; текст ошибки — в подписи."""
        error = self.validate()
        self.ok_button.setEnabled(not error)
        self.error_label.setText(error)

    def validate(self):
        """Проверки по заданию ПР3. Пустая строка — ошибок нет, иначе текст первой."""
        osm_dir = self.osm_dir_edit.text().strip()
        if not osm_dir or not os.path.isdir(osm_dir):
            return "Укажите существующую папку с файлами OSM."
        shp_files = glob.glob(os.path.join(osm_dir, "*.shp"))
        if not shp_files:
            return "В папке OSM нет ни одного файла *.shp."

        adm = self.adm_shp_edit.text().strip()
        if not adm or not os.path.isfile(adm):
            return "Укажите существующий файл административного слоя."
        admin = self._load_admin(adm)
        if admin is None:
            return "Файл админслоя не открывается как векторный слой."
        if admin.geometryType() != Qgis.GeometryType.Polygon:
            return "Административный слой должен быть полигональным."

        field = self.field_combo.currentText()
        if field not in [f.name() for f in admin.fields()]:
            return "Выберите существующее поле атрибута."

        if not self.value_edit.text().strip():
            return "Введите значение атрибута."

        epsg_text = self.epsg_edit.text().strip()
        if not epsg_text or not epsg_text.isdigit():
            return "EPSG должен быть целым числом."
        if not QgsCoordinateReferenceSystem.fromEpsgId(int(epsg_text)).isValid():
            return f"Код EPSG {epsg_text} не распознан."

        result_dir = self.result_dir_edit.text().strip()
        if not result_dir:
            return "Укажите папку для сохранения результата."
        try:
            os.makedirs(result_dir, exist_ok=True)
        except OSError as err:
            return f"Не удалось создать папку результата: {err}"
        if not os.access(result_dir, os.W_OK):
            return "Нет прав на запись в папку результата."

        for shp_path in shp_files:
            layer = QgsVectorLayer(shp_path, os.path.basename(shp_path), "ogr")
            if not layer.isValid():
                return f"Файл {os.path.basename(shp_path)} не читается как векторный слой."
            if layer.crs() != admin.crs():
                return f"СК файла {os.path.basename(shp_path)} не совпадает с СК админслоя."

        return ""

    def get_params(self):
        """Собирает введённые параметры в словарь для Processor.process()."""
        return {
            "osm_dir": self.osm_dir_edit.text().strip(),
            "adm_shp": self.adm_shp_edit.text().strip(),
            "field": self.field_combo.currentText(),
            "value": self.value_edit.text().strip(),
            "epsg": int(self.epsg_edit.text().strip()),
            "result_dir": self.result_dir_edit.text().strip(),
            "add_to_map": self.add_map_check.isChecked(),
        }

    def accept(self):
        """ОК работает только при прохождении валидации (страховка от Enter)."""
        error = self.validate()
        if error:
            QMessageBox.warning(self, "Проверка ввода", error)
            return
        super().accept()
