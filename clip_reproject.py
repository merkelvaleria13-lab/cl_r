# -*- coding: utf-8 -*-
"""Плагин Clip & Reproject: подключение к QGIS, меню и запуск обработки.

run() показывает диалог, собирает параметры, вызывает Processor.process(),
перехватывает все ошибки и по галочке загружает результат на карту.
"""

import os
import traceback

from qgis.core import Qgis, QgsProcessingFeedback, QgsProject, QgsVectorLayer
from qgis.PyQt.QtWidgets import QAction, QMessageBox

from .clip_reproject_dialog import ClipReprojectDialog
from .processor import ProcessingError, Processor, log


class ClipReproject:
    """Точка входа плагина."""

    def __init__(self, iface):
        self.iface = iface
        self.action = None

    def initGui(self):
        self.action = QAction("Clip & Reproject", self.iface.mainWindow())
        self.action.triggered.connect(self.run)
        self.iface.addPluginToVectorMenu("&Clip & Reproject", self.action)

    def unload(self):
        self.iface.removePluginMenu("&Clip & Reproject", self.action)
        self.iface.removeToolBarIcon(self.action)

    def run(self):
        """UI-логика: диалог -> параметры -> Processor.process() -> результат."""
        dialog = ClipReprojectDialog(self.iface.mainWindow())
        if not dialog.exec_():
            return

        params = dialog.get_params()
        feedback = QgsProcessingFeedback()
        try:
            results = Processor().process(params, feedback)
        except ProcessingError as err:
            self._report(str(err), QMessageBox.Warning)
            return
        except Exception as err:
            log("Непредвиденная ошибка:\n" + traceback.format_exc(), Qgis.Critical)
            self._report(
                f"Непредвиденная ошибка: {err}. Подробности — в журнале сообщений QGIS.",
                QMessageBox.Critical,
            )
            return

        if params["add_to_map"]:
            self._load_results(results)

        self.iface.messageBar().pushSuccess(
            "Clip & Reproject", f"Готово! Сохранено файлов: {len(results)}"
        )

    def _load_results(self, paths):
        """Загружает сохранённые GeoPackage в проект, если стоит галочка."""
        for path in paths:
            name = os.path.splitext(os.path.basename(path))[0]
            layer = QgsVectorLayer(path, name, "ogr")
            if layer.isValid():
                QgsProject.instance().addMapLayer(layer)

    def _report(self, message, icon):
        """Показывает короткое сообщение пользователю и дублирует его в журнал."""
        log(message, Qgis.Warning if icon == QMessageBox.Warning else Qgis.Critical)
        box = QMessageBox(self.iface.mainWindow())
        box.setIcon(icon)
        box.setWindowTitle("Clip & Reproject")
        box.setText(message)
        box.exec_()
