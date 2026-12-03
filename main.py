"""Shelby Recovery Tool entry point.

Also handles --version and the hidden --selftest mode used to check a frozen build."""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import tempfile
import traceback
from pathlib import Path

from core import paths

APP_ID = "Shelby.RecoveryTool.2.2"


def _set_windows_app_id() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass


def _install_exception_hook() -> None:
    def hook(exc_type, exc_value, exc_tb) -> None:
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        logging.getLogger("shelby").error("Unhandled exception:\n%s", text)
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox

            if QApplication.instance() is not None:
                QMessageBox.critical(
                    None, f"{paths.APP_NAME} - unexpected error",
                    f"{exc_type.__name__}: {exc_value}\n\nA traceback was written to app.log.",
                )
        except Exception:
            pass

    sys.excepthook = hook


def _write_selftest_report(lines: list[str], success: bool) -> Path:
    target = paths.data_dir() / "selftest_report.txt"
    header = [
        f"{paths.APP_NAME} {paths.APP_VERSION} self-test",
        f"Executable: {sys.executable}",
        f"Frozen: {paths.is_frozen()}",
        f"Result: {'PASS' if success else 'FAIL'}",
        "",
    ]
    try:
        target.write_text("\n".join(header + lines) + "\n", encoding="utf-8", newline="\n")
    except OSError:
        pass
    return target


def run_selftest() -> int:
    """Exercise core parsing, command execution and full UI construction."""
    lines: list[str] = []
    failures: list[str] = []

    def check(name: str, condition: bool, detail: str = "") -> None:
        marker = "PASS" if condition else "FAIL"
        lines.append(f"[{marker}] {name}" + (f" - {detail}" if detail else ""))
        if not condition:
            failures.append(name)

    try:
        from PySide6.QtWidgets import QApplication

        from core.command_runner import run_command
        from core.logger import SessionLog
        from core.mediatek import parse_scatter, scan_da_files
        from core.packages import AIO_COUNT, SAFE_COUNT, TOTAL_COUNT
        from core.settings import Settings
        from ui.main_window import MainWindow

        app = QApplication.instance() or QApplication(["shelby-selftest"])
        check("Qt application", app is not None, f"platform={app.platformName()}")

        with tempfile.TemporaryDirectory(prefix="shelby-selftest-") as temporary:
            base = Path(temporary)
            settings_path = base / "settings.json"
            settings = Settings(settings_path)
            settings.set("appearance", "theme", "amoled")
            settings.set("behaviour", "max_console_lines", 1234)
            settings.save()
            loaded = Settings(settings_path)
            check(
                "settings round-trip",
                loaded.get("appearance", "theme") == "amoled"
                and loaded.get("behaviour", "max_console_lines") == 1234,
            )

            command = (
                ["cmd", "/c", "echo", "runner-ok"]
                if sys.platform == "win32"
                else ["sh", "-c", "echo runner-ok"]
            )
            result = run_command(command, timeout=20)
            check(
                "command runner",
                result.ok and "runner-ok" in result.combined_output,
                f"exit={result.returncode}",
            )

            image = base / "boot.img"
            image.write_bytes(b"\x00" * 4096)
            missing = base / "vendor.img"
            scatter = base / "MT6789_Android_scatter.xml"
            scatter.write_text(
                """<?xml version="1.0" encoding="UTF-8"?>
<scatter>
  <partition_index>0</partition_index>
  <partition_name>boot</partition_name>
  <file_name>boot.img</file_name>
  <is_download>true</is_download>
  <partition_size>0x1000</partition_size>
  <region>EMMC_USER</region>
  <partition_index>1</partition_index>
  <partition_name>vendor</partition_name>
  <file_name>vendor.img</file_name>
  <is_download>true</is_download>
  <partition_size>0x2000</partition_size>
  <region>EMMC_USER</region>
</scatter>
""",
                encoding="utf-8",
            )
            report = parse_scatter(scatter)
            check(
                "scatter parser",
                report.valid and len(report.partitions) == 2 and len(report.missing) == 1,
                report.summary,
            )
            missing.write_bytes(b"\x00" * 8192)
            ready = parse_scatter(scatter)
            check("scatter readiness", ready.ready, ready.summary)

            from core.flash_engine import (
                MtkOptions, partition_name_ok, validate_image_fit,
            )

            options = MtkOptions(tool=Path("antumbra.exe"), da=Path("da.bin"))
            read_command = options.read_partition("nvram", base / "nvram.bin")
            write_command = options.write_partition("my_part", image)
            check(
                "custom partition commands",
                read_command[1:4] == ["read", "nvram", str(base / "nvram.bin")]
                and write_command[1:4] == ["write", "my_part", str(image)]
                and partition_name_ok("my_part")
                and not partition_name_ok("../bad"),
                "read/write accept names outside the scatter",
            )
            oversized = base / "oversized.img"
            oversized.write_bytes(b"\x00" * 8192)
            check(
                "partition size guard",
                validate_image_fit(image, 0x1000) == ""
                and bool(validate_image_fit(oversized, 0x1000)),
                "equal image allowed, oversized image blocked",
            )

            check(
                "package list",
                TOTAL_COUNT == SAFE_COUNT + AIO_COUNT and TOTAL_COUNT > 0,
                f"{TOTAL_COUNT} packages ({SAFE_COUNT} safe, {AIO_COUNT} all-in-one)",
            )

            adb_path, _ = paths.find_tool("adb.exe")
            fb_path, _ = paths.find_tool("fastboot.exe")
            tool_path, _ = paths.find_tool("antumbra.exe")
            check("adb present", adb_path is not None, str(adb_path or "missing"))
            check("fastboot present", fb_path is not None, str(fb_path or "missing"))
            check("antumbra present", tool_path is not None, str(tool_path or "missing"))
            da_files = scan_da_files(paths.da_library_dir())
            check("DA library", len(da_files) >= 10, f"{len(da_files)} DA files")

            # Full window construction with a throwaway settings file.  No
            # device polling and no operation is started.
            window_settings = Settings(base / "window-settings.json")
            window = MainWindow(settings=window_settings, start_polling=False)
            check("main window", len(window.pages) == 5, f"{len(window.pages)} pages")
            check("page stack", window.stack.count() == 5)
            check("console panel", window.console is not None)
            check(
                "theme",
                window.palette.key == "amoled" and window.palette.bg == "#000000",
                f"{window.palette.name}, mono={window.mono}",
            )
            from PySide6.QtGui import QFontDatabase

            check(
                "typeface",
                window.mono == "IBM Plex Mono"
                and "IBM Plex Sans" in QFontDatabase.families()
                and (
                    paths.resource_dir() / "assets" / "fonts"
                    / "IBMPlexSans-Regular.ttf"
                ).exists(),
                f"UI=IBM Plex Sans, log={window.mono}",
            )
            from PySide6.QtCore import Qt

            check(
                "log panel side",
                window.splitter.orientation() == Qt.Horizontal
                and window.splitter.count() == 2
                and window.splitter.widget(0) is window.console
                and not window.splitter.isCollapsible(0)
                and not hasattr(window, "console_button"),
                "permanent left-hand splitter",
            )
            check(
                "mode rail",
                tuple(window.menu_buttons) == (
                    "flash", "fastboot", "gsi", "root", "transsion",
                )
                and all(b.accessibleName() for b in window.menu_buttons.values())
                and window.menu_buttons["flash"].toolTip() == "MTK Flash"
                and window.menu_buttons["transsion"].toolTip() == "Transsion"
                and len({b.size() for b in window.menu_buttons.values()}) == 1,
                f"{len(window.menu_buttons)} rail entries with labels",
            )
            from core import paths as _paths

            logo_asset = _paths.resource_dir() / "assets" / "logo" / "mark_white.png"
            check(
                "shelby chrome",
                window.title_bar is not None
                and window.title_bar.logo_button.toolTip() == "MTK Flash"
                and logo_asset.exists()
                and not window.title_bar.logo_button.icon().isNull()
                and window.model_value is not None
                and window.user_label.text() == "SHELBY 746"
                and window.credit_label.text() == "MTK"
                and not hasattr(window, "device_combo")
                and not hasattr(window, "refresh_button")
                and not hasattr(window, "device_bar"),
                "trace-S mark, title bar, header and bottom bar",
            )
            flash_page = window.pages["flash"]
            check(
                "flash workspace",
                flash_page.partition_table.columnCount() == 4
                and flash_page.partition_table.horizontalHeaderItem(3).text()
                == "File Location"
                and flash_page.scatter_field.mode == "file"
                and flash_page.da_field is not None
                and flash_page.auth_field is not None
                and flash_page.auth_field.slot is not None
                and flash_page.preloader_field.slot is not None
                and flash_page.tabs.count() == 4
                and flash_page.content_stack.count() == 4
                and flash_page.content_stack.currentIndex() == 0,
                "scatter row, four workspace tabs, partition table, action bar",
            )
            check(
                "partition manager",
                flash_page.manager_table.columnCount() == 4
                and flash_page.manager_table.horizontalHeaderItem(0).text()
                == "Partition",
                "read-only scatter listing",
            )
            check(
                "flash mode",
                flash_page.backend_combo.count() == 1
                and flash_page.backend_combo.currentData() == "libusb",
                f"{flash_page.backend_combo.currentText()} only",
            )
            check(
                "drivers removed",
                not (paths.app_dir() / "drivers").exists()
                and not (paths.resource_dir() / "drivers").exists(),
                "drivers are installed manually",
            )
            window.close()
            app.processEvents()

    except Exception:
        failures.append("unhandled exception")
        lines.append("[FAIL] unhandled exception")
        lines.append(traceback.format_exc())

    success = not failures
    target = _write_selftest_report(lines, success)
    if sys.stdout is not None:
        try:
            print("\n".join(lines))
            print(f"\nSelf-test {'PASSED' if success else 'FAILED'}; report: {target}")
        except Exception:
            pass
    return 0 if success else 1


def main() -> int:
    arguments = sys.argv[1:]
    if "--version" in arguments:
        print(f"{paths.APP_NAME} {paths.APP_VERSION}")
        return 0
    if "--selftest" in arguments:
        return run_selftest()

    _set_windows_app_id()
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName(paths.APP_NAME)
    app.setApplicationVersion(paths.APP_VERSION)
    app.setOrganizationName(paths.APP_ORGANIZATION)
    app.setDesktopFileName(APP_ID)

    from core.logger import setup_logging
    from core.settings import Settings
    from ui.main_window import MainWindow

    settings = Settings()
    log_file = setup_logging(settings.log_dir)
    logging.getLogger("shelby").info("Log file: %s", log_file)
    _install_exception_hook()

    window = MainWindow(settings=settings)
    app.setWindowIcon(window.windowIcon())
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
