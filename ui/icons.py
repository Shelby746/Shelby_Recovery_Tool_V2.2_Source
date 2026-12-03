"""Vector icon set drawn at runtime (no external icon dependency)."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_BODY: dict[str, str] = {
    "dashboard": (
        '<rect x="3" y="3" width="7" height="7" rx="1.6"/>'
        '<rect x="14" y="3" width="7" height="7" rx="1.6"/>'
        '<rect x="3" y="14" width="7" height="7" rx="1.6"/>'
        '<rect x="14" y="14" width="7" height="7" rx="1.6"/>'
    ),
    "adb": (
        '<rect x="7" y="2.5" width="10" height="19" rx="2.2"/>'
        '<line x1="10.5" y1="18.3" x2="13.5" y2="18.3"/>'
    ),
    "fastboot": '<polygon points="13 2 4 14 11 14 10 22 19 10 12 10 13 2"/>',
    "chip": (
        '<rect x="6" y="6" width="12" height="12" rx="2"/>'
        '<rect x="9.5" y="9.5" width="5" height="5" rx="1"/>'
        '<line x1="9" y1="2" x2="9" y2="5"/><line x1="15" y1="2" x2="15" y2="5"/>'
        '<line x1="9" y1="19" x2="9" y2="22"/><line x1="15" y1="19" x2="15" y2="22"/>'
        '<line x1="2" y1="9" x2="5" y2="9"/><line x1="2" y1="15" x2="5" y2="15"/>'
        '<line x1="19" y1="9" x2="22" y2="9"/><line x1="19" y1="15" x2="22" y2="15"/>'
    ),
    "gsi": (
        '<polygon points="12 3 21 8 12 13 3 8 12 3"/>'
        '<polyline points="3 12.5 12 17.5 21 12.5"/>'
        '<polyline points="3 17 12 22 21 17"/>'
    ),
    "root": (
        '<circle cx="8" cy="8" r="4.2"/>'
        '<path d="M11 11l8.5 8.5"/>'
        '<path d="M16.5 16.5l2-2"/><path d="M19 19l1.6-1.6"/>'
    ),
    "transsion": (
        '<rect x="3" y="3" width="5.4" height="5.4" rx="1.2"/>'
        '<rect x="9.6" y="3" width="5.4" height="5.4" rx="1.2"/>'
        '<rect x="16.2" y="3" width="4.8" height="5.4" rx="1.2"/>'
        '<rect x="3" y="9.6" width="5.4" height="5.4" rx="1.2"/>'
        '<rect x="9.6" y="9.6" width="5.4" height="5.4" rx="1.2"/>'
        '<rect x="16.2" y="9.6" width="4.8" height="5.4" rx="1.2"/>'
        '<rect x="3" y="16.2" width="5.4" height="4.8" rx="1.2"/>'
        '<rect x="9.6" y="16.2" width="5.4" height="4.8" rx="1.2"/>'
        '<rect x="16.2" y="16.2" width="4.8" height="4.8" rx="1.2"/>'
    ),
    "utilities": (
        '<path d="M14.6 6.4a3.6 3.6 0 0 0-4.7 4.4L4 16.7 7.3 20l5.9-5.9a3.6 3.6 0 0 0 4.4-4.7l-2.2 2.2-2.1-2.1z"/>'
    ),
    "settings": (
        '<line x1="6" y1="3" x2="6" y2="21"/><circle cx="6" cy="9" r="2.2"/>'
        '<line x1="12" y1="3" x2="12" y2="21"/><circle cx="12" cy="15" r="2.2"/>'
        '<line x1="18" y1="3" x2="18" y2="21"/><circle cx="18" cy="7.5" r="2.2"/>'
    ),
    "about": (
        '<circle cx="12" cy="12" r="9"/>'
        '<line x1="12" y1="11" x2="12" y2="16.5"/>'
        '<circle cx="12" cy="7.8" r="0.9" fill="currentColor" stroke="none"/>'
    ),
    "user": (
        '<circle cx="12" cy="8" r="4"/>'
        '<path d="M4.2 21a7.8 7.8 0 0 1 15.6 0"/>'
    ),
    "usb": (
        '<line x1="12" y1="21" x2="12" y2="3.2"/>'
        '<polyline points="8.6 6.8 12 3.2 15.4 6.8"/>'
        '<line x1="7" y1="13.4" x2="7" y2="17"/>'
        '<circle cx="7" cy="18.6" r="1.5"/>'
        '<line x1="17" y1="10.6" x2="17" y2="13.6"/>'
        '<rect x="15.4" y="13.6" width="3.2" height="3.2" rx="0.6"/>'
    ),
    "refresh": (
        '<path d="M21 12a9 9 0 1 1-2.6-6.4"/>'
        '<polyline points="21 3 21 9 15 9"/>'
    ),
    "folder": (
        '<path d="M3 7.2A2.2 2.2 0 0 1 5.2 5h3.6l2.1 2.2h7.9A2.2 2.2 0 0 1 21 9.4v8.4A2.2 2.2 0 0 1 18.8 20H5.2A2.2 2.2 0 0 1 3 17.8z"/>'
    ),
    "file": (
        '<path d="M6 2.5h7.5L19 8v13.5H6z"/>'
        '<polyline points="13.2 2.5 13.2 8.1 19 8.1"/>'
    ),
    "image": (
        '<rect x="3" y="4" width="18" height="16" rx="2"/>'
        '<circle cx="8.5" cy="9.5" r="1.6"/>'
        '<polyline points="21 16 15.5 10.5 6 20"/>'
    ),
    "play": '<polygon points="8 4.5 19.5 12 8 19.5 8 4.5"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="1.4"/>',
    "trash": (
        '<path d="M4 7h16"/>'
        '<path d="M9 7V4.8A1.3 1.3 0 0 1 10.3 3.5h3.4A1.3 1.3 0 0 1 15 4.8V7"/>'
        '<path d="M6 7l1 13h10l1-13"/>'
        '<line x1="10" y1="11" x2="10" y2="16.5"/><line x1="14" y1="11" x2="14" y2="16.5"/>'
    ),
    "copy": (
        '<rect x="9" y="9" width="11" height="11" rx="2"/>'
        '<path d="M5.5 15H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h9a1 1 0 0 1 1 1v.5"/>'
    ),
    "export": (
        '<line x1="12" y1="15" x2="12" y2="3"/><polyline points="8 6.5 12 2.8 16 6.5"/>'
        '<path d="M4 14v5.5A1.5 1.5 0 0 0 5.5 21h13a1.5 1.5 0 0 0 1.5-1.5V14"/>'
    ),
    "download": (
        '<line x1="12" y1="3" x2="12" y2="15"/><polyline points="8 11.5 12 15.2 16 11.5"/>'
        '<path d="M4 14v5.5A1.5 1.5 0 0 0 5.5 21h13a1.5 1.5 0 0 0 1.5-1.5V14"/>'
    ),
    "upload": (
        '<line x1="12" y1="15" x2="12" y2="3"/><polyline points="8 6.5 12 2.8 16 6.5"/>'
        '<path d="M4 14v5.5A1.5 1.5 0 0 0 5.5 21h13a1.5 1.5 0 0 0 1.5-1.5V14"/>'
    ),
    "check": '<polyline points="4.5 12.5 9.5 17.5 19.5 6.5"/>',
    "warning": (
        '<path d="M10.3 3.7L2.6 17a2 2 0 0 0 1.7 3h15.4a2 2 0 0 0 1.7-3L13.7 3.7a2 2 0 0 0-3.4 0z"/>'
        '<line x1="12" y1="9" x2="12" y2="13.8"/>'
        '<circle cx="12" cy="17" r="0.9" fill="currentColor" stroke="none"/>'
    ),
    "search": '<circle cx="10.5" cy="10.5" r="6.5"/><line x1="15.4" y1="15.4" x2="21" y2="21"/>',
    "close": '<line x1="5" y1="5" x2="19" y2="19"/><line x1="19" y1="5" x2="5" y2="19"/>',
    "chevron_down": '<polyline points="6 9.5 12 15.5 18 9.5"/>',
    "chevron_right": '<polyline points="9.5 6 15.5 12 9.5 18"/>',
    "terminal": (
        '<rect x="2.5" y="4" width="19" height="16" rx="2.2"/>'
        '<polyline points="6.5 9 9.8 12.2 6.5 15.4"/>'
        '<line x1="12.5" y1="15.4" x2="17.5" y2="15.4"/>'
    ),
    "shield": (
        '<path d="M12 2.5l8 3v6.2c0 4.6-3.2 8.3-8 9.8-4.8-1.5-8-5.2-8-9.8V5.5z"/>'
        '<polyline points="8.6 12 11.2 14.6 15.6 9.8"/>'
    ),
    "power": (
        '<path d="M7 5.2A8 8 0 1 0 17 5.2"/>'
        '<line x1="12" y1="2.5" x2="12" y2="11"/>'
    ),
    "eye": (
        '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/>'
        '<circle cx="12" cy="12" r="3.2"/>'
    ),
    "eye_off": (
        '<path d="M4 4l16 16"/>'
        '<path d="M9.9 5.9A9.6 9.6 0 0 1 12 5.5c6 0 9.5 6.5 9.5 6.5a17 17 0 0 1-3 3.8"/>'
        '<path d="M6.2 7.9A17 17 0 0 0 2.5 12S6 18.5 12 18.5a9.9 9.9 0 0 0 4-.8"/>'
    ),
    "clock": '<circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12.4 16 14.5"/>',
    "drive": (
        '<rect x="2.5" y="7" width="19" height="10" rx="2"/>'
        '<line x1="6" y1="12" x2="13" y2="12"/>'
        '<circle cx="17.5" cy="12" r="0.9" fill="currentColor" stroke="none"/>'
    ),
    "lock": (
        '<rect x="4.5" y="10.5" width="15" height="10" rx="2"/>'
        '<path d="M8 10.5V7.6a4 4 0 0 1 8 0v2.9"/>'
    ),
    "unlock": (
        '<rect x="4.5" y="10.5" width="15" height="10" rx="2"/>'
        '<path d="M8 10.5V7.6a4 4 0 0 1 7.6-1.8"/>'
    ),
    "list": (
        '<line x1="8" y1="6" x2="21" y2="6"/><line x1="8" y1="12" x2="21" y2="12"/>'
        '<line x1="8" y1="18" x2="21" y2="18"/>'
        '<circle cx="4" cy="6" r="1" fill="currentColor" stroke="none"/>'
        '<circle cx="4" cy="12" r="1" fill="currentColor" stroke="none"/>'
        '<circle cx="4" cy="18" r="1" fill="currentColor" stroke="none"/>'
    ),
    "info": '<circle cx="12" cy="12" r="9"/><line x1="12" y1="11" x2="12" y2="16.5"/><circle cx="12" cy="7.8" r="0.9" fill="currentColor" stroke="none"/>',
    "save": (
        '<path d="M4.5 3.5h12L20.5 7.5v13h-16z"/>'
        '<polyline points="8 3.5 8 9 16 9 16 3.5"/>'
        '<rect x="8" y="13.5" width="8" height="7"/>'
    ),
    "external": (
        '<path d="M14 4h6v6"/><line x1="20" y1="4" x2="11" y2="13"/>'
        '<path d="M18 14v5.5a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 4 19.5v-11A1.5 1.5 0 0 1 5.5 7H11"/>'
    ),
    "phone": (
        '<rect x="6.5" y="2.5" width="11" height="19" rx="2.4"/>'
        '<line x1="10.3" y1="5.4" x2="13.7" y2="5.4"/>'
        '<circle cx="12" cy="18.3" r="0.9" fill="currentColor" stroke="none"/>'
    ),
    "bolt": '<polygon points="13 2 4 14 11 14 10 22 19 10 12 10 13 2"/>',
    "camera": (
        '<path d="M3 7.5A1.5 1.5 0 0 1 4.5 6h3l1.6-2.2h5.8L16.5 6h3A1.5 1.5 0 0 1 21 7.5v11A1.5 1.5 0 0 1 19.5 20h-15A1.5 1.5 0 0 1 3 18.5z"/>'
        '<circle cx="12" cy="12.5" r="3.6"/>'
    ),
    "plus": '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
    "arrow_left": '<line x1="20" y1="12" x2="4" y2="12"/><polyline points="10 6 4 12 10 18"/>',
    "arrow_right": '<line x1="4" y1="12" x2="20" y2="12"/><polyline points="14 6 20 12 14 18"/>',
}

_TEMPLATE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
    'stroke="{color}" stroke-width="{width}" stroke-linecap="round" '
    'stroke-linejoin="round">{body}</svg>'
)


@lru_cache(maxsize=512)
def icon(name: str, color: str = "#FFFFFF", size: int = 20) -> QIcon:
    body = _BODY.get(name, _BODY["info"])
    svg = _TEMPLATE.format(color=color, width="1.7", body=body)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    scale = 2
    pixmap = QPixmap(size * scale, size * scale)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, size * scale, size * scale))
    painter.end()
    pixmap.setDevicePixelRatio(scale)
    return QIcon(pixmap)


@lru_cache(maxsize=64)
def mark_pixmap(size: int = 40, mono: bool = True) -> QPixmap:
    """The Shelby trace-S mark, generated at render time.

    ``mono`` is kept for call-site compatibility; the mark is always white
    because the whole interface is monochrome.
    """
    from . import brand

    scale = 2
    pixmap = QPixmap.fromImage(brand.mark_image(size * scale, "#FFFFFF"))
    pixmap.setDevicePixelRatio(scale)
    return pixmap


@lru_cache(maxsize=32)
def mark_icon(size: int = 26, mono: bool = True) -> QIcon:
    return QIcon(mark_pixmap(size, mono))


@lru_cache(maxsize=16)
def watermark_pixmap(size: int = 172, opacity: float = 0.14) -> QPixmap:
    """The mark painted faintly white, for the idle log field."""
    from . import brand

    scale = 2
    canvas = QPixmap(size * scale, size * scale)
    canvas.fill(Qt.transparent)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
    painter.setOpacity(opacity)
    painter.drawImage(0, 0, brand.mark_image(size * scale, "#FFFFFF"))
    painter.end()
    canvas.setDevicePixelRatio(scale)
    return canvas


def logo_pixmap(size: int = 40, accent: str = "#FFFFFF",
                bg: str = "#050505") -> QPixmap:
    """The application icon plate, matching the generated .ico."""
    from . import brand

    scale = 2
    pixmap = QPixmap.fromImage(brand.tile_image(size * scale, accent, bg))
    pixmap.setDevicePixelRatio(scale)
    return pixmap


@lru_cache(maxsize=16)
def logo_icon(size: int = 40) -> QIcon:
    return QIcon(logo_pixmap(size))


def render_icon_png(name: str, path: str, size: int = 64, color: str = "#FFFFFF") -> None:
    """Used by the icon generator script."""
    ic = icon(name, color, size)
    ic.pixmap(size, size).save(path)
