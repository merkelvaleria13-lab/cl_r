# -*- coding: utf-8 -*-
"""Точка загрузки плагина QGIS."""


def classFactory(iface):
    from .clip_reproject import ClipReproject

    return ClipReproject(iface)
