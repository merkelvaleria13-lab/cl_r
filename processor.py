# -*- coding: utf-8 -*-
"""Логика геообработки плагина.

Здесь живёт вся работа с данными: проверки входных данных, выбор объекта
административного слоя по атрибуту, вырезка shp-файлов из папки OSM,
перепроецирование в EPSG и сохранение результата.
Модуль ничего не знает об интерфейсе, поэтому его легко тестировать отдельно.
"""

import glob
import os

from qgis import processing
from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsMessageLog,
    QgsProject,
    QgsVectorFileWriter,
    QgsVectorLayer,
)

PLUGIN_TAG = "cl_r"


class ProcessingError(Exception):
    """Ошибка валидации или геообработки, которую нужно показать пользователю."""


def log(message, level=Qgis.Info):
    """Запись в журнал сообщений QGIS (Просмотр -> Панели -> Журнал сообщений)."""
    QgsMessageLog.logMessage(str(message), PLUGIN_TAG, level)


class Processor:
    """Выполняет сценарий обработки по словарю параметров."""

    def process(self, params, feedback=None):
        """Полный цикл: проверки -> выбор объекта -> вырезка -> перепроецирование."""
        self.check_params(params)
        admin = self.load_admin_layer(params["adm_shp"])
        self.check_admin_geometry(admin)
        overlay = self.extract_overlay(admin, params["field"], params["value"])

        shp_files = self.find_shp_files(params["osm_dir"])
        total = max(len(shp_files), 1)
        results = []
        for i, shp_path in enumerate(shp_files):
            if feedback is not None:
                if feedback.isCanceled():
                    raise ProcessingError("Операция отменена пользователем")
                feedback.setProgress(int(100 * i / total))
                feedback.setText(f"Обработка: {os.path.basename(shp_path)}")

            layer = self.load_input_layer(shp_path)
            self.check_crs_match(admin, layer)
            clipped = self.clip_layer(layer, overlay, feedback)
            reprojected = self.reproject_layer(clipped, params["epsg"], feedback)
            path = self.save_layer(reprojected, params["result_dir"], layer.name())
            results.append(path)
            log(f"Обработан слой '{layer.name()}' -> {path}")

        if feedback is not None:
            feedback.setProgress(100)
        return results

    def check_params(self, params):
        """Быстрые проверки параметров до обращения к слоям (по заданию ПР3)."""
        required = ("osm_dir", "adm_shp", "field", "value", "epsg", "result_dir")
        missing = [key for key in required if key not in params]
        if missing:
            raise ProcessingError(f"Не заданы параметры: {', '.join(missing)}")
        if not os.path.isdir(params["osm_dir"]):
            raise ProcessingError(f"Папка OSM не найдена: {params['osm_dir']}")
        if not self.find_shp_files(params["osm_dir"]):
            raise ProcessingError("В папке OSM нет ни одного файла *.shp")
        if not os.path.isfile(params["adm_shp"]):
            raise ProcessingError(f"Файл админслоя не найден: {params['adm_shp']}")
        if not str(params["value"]).strip():
            raise ProcessingError("Не задано значение атрибута")
        try:
            int(params["epsg"])
        except (TypeError, ValueError):
            raise ProcessingError("EPSG должен быть целым числом") from None

    def find_shp_files(self, osm_dir):
        """Возвращает список *.shp из папки OSM или бросает ошибку, если папки нет."""
        if not os.path.isdir(osm_dir):
            raise ProcessingError(f"Папка OSM не существует: {osm_dir}")
        return sorted(glob.glob(os.path.join(osm_dir, "*.shp")))

    def load_admin_layer(self, path):
        """Открывает административный слой и проверяет его валидность."""
        layer = QgsVectorLayer(str(path), os.path.basename(str(path)), "ogr")
        if not layer.isValid():
            raise ProcessingError(f"Файл админслоя не читается как слой: {path}")
        return layer

    def check_admin_geometry(self, admin):
        """Проверяет, что геометрия админслоя полигональная."""
        if admin.geometryType() != Qgis.GeometryType.Polygon:
            raise ProcessingError(
                f"Слой '{admin.name()}' не полигональный — нужен полигон адм. деления"
            )

    def extract_overlay(self, admin, field, value):
        """Выбирает объект админслоя по атрибуту; должен найтись ровно один объект."""
        if field not in [f.name() for f in admin.fields()]:
            raise ProcessingError(f"Поле '{field}' отсутствует в слое '{admin.name()}'")
        escaped = str(value).replace("'", "''")
        expression = f"\"{field}\" = '{escaped}'"
        result = processing.run(
            "native:extractbyexpression",
            {"INPUT": admin, "EXPRESSION": expression, "OUTPUT": "memory:"},
        )
        overlay = result["OUTPUT"]
        found = overlay.featureCount()
        if found != 1:
            raise ProcessingError(
                f"После выборки найдено объектов: {found} вместо ровно одного —"
                f" уточните значение '{value}' для поля '{field}'"
            )
        log(f"Выбран объект: {field} = '{value}'")
        return overlay

    def load_input_layer(self, shp_path):
        """Открывает один входной shp-файл и проверяет его валидность."""
        layer = QgsVectorLayer(shp_path, os.path.basename(shp_path), "ogr")
        if not layer.isValid():
            raise ProcessingError(f"Файл не читается как слой: {shp_path}")
        return layer

    def check_crs_match(self, admin, layer):
        """Проверяет совпадение СК админслоя и входного файла."""
        if admin.crs() != layer.crs():
            raise ProcessingError(
                f"СК слоя '{layer.name()}' ({layer.crs().authid()}) не совпадает"
                f" с СК админслоя ({admin.crs().authid()})"
            )

    def clip_layer(self, layer, overlay, feedback=None):
        """Вырезает входной слой по геометрии выбранного объекта."""
        result = processing.run(
            "native:clip",
            {"INPUT": layer, "OVERLAY": overlay, "OUTPUT": "memory:"},
            feedback=feedback,
        )
        clipped = result["OUTPUT"]
        if clipped.featureCount() == 0:
            log(f"Слой '{layer.name()}': после вырезки не осталось объектов", Qgis.Warning)
        return clipped

    def reproject_layer(self, layer, epsg, feedback=None):
        """Перепроецирует слой в СК по коду EPSG (если СК уже совпадает — пропускает)."""
        target_crs = QgsCoordinateReferenceSystem.fromEpsgId(int(epsg))
        if not target_crs.isValid():
            raise ProcessingError(f"Не удалось создать СК по коду EPSG {epsg}")
        if layer.crs() == target_crs:
            return layer
        result = processing.run(
            "native:reprojectlayer",
            {"INPUT": layer, "TARGET_CRS": target_crs, "OUTPUT": "memory:"},
            feedback=feedback,
        )
        return result["OUTPUT"]

    def save_layer(self, layer, output_dir, base_name):
        """Сохраняет слой в GeoPackage с безопасным именем файла."""
        os.makedirs(str(output_dir), exist_ok=True)
        if not os.access(str(output_dir), os.W_OK):
            raise ProcessingError(f"Нет прав на запись в папку: {output_dir}")
        forbidden = '\\/:*?"<>|'
        safe = "".join(ch for ch in base_name if ch not in forbidden).strip() or "layer"
        path = os.path.join(str(output_dir), f"{safe}_clip.gpkg")
        options = QgsVectorFileWriter.SaveVectorOptions()
        options.driverName = "GPKG"
        options.fileEncoding = "UTF-8"
        error_code, error_message, _ = QgsVectorFileWriter.writeAsVectorFormatV3(
            layer, path, QgsProject.instance().transformContext(), options
        )
        if error_code != QgsVectorFileWriter.NoError:
            raise ProcessingError(f"Не удалось сохранить слой: {error_message}")
        return path
