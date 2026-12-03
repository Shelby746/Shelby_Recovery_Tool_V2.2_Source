"""MediaTek command builders for the bundled antumbra engine.

The argument order follows flash_tool_V2_1.bat. The read-only inspection commands use the same engine interface."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .mediatek import format_size

VALID_BACKENDS = ("auto", "usb", "libusb", "serial")
VALID_LOG_LEVELS = ("trace", "debug", "info", "warning", "warn", "error", "fatal")


@dataclass
class MtkOptions:
    tool: Path
    da: Path
    auth: Path | None = None
    preloader: Path | None = None
    backend: str = "auto"
    log_level: str = "info"

    def global_options(self) -> list[str]:
        options = ["-d", str(self.da)]
        if self.auth:
            options.extend(["-a", str(self.auth)])
        if self.preloader:
            options.extend(["-p", str(self.preloader)])
        if self.backend and self.backend != "auto":
            options.extend(["-b", self.backend])
        if self.log_level and self.log_level != "info":
            options.extend(["-l", self.log_level])
        return options

    def command(self, *arguments: str) -> list[str]:
        return [str(self.tool), *[str(a) for a in arguments], *self.global_options()]

    # -- batch operations -----------------------------------------------
    def pgpt(self) -> list[str]:
        return self.command("pgpt")

    def read_all(self, folder: str | Path) -> list[str]:
        return self.command("read-all", "--skip", "userdata", str(folder))

    def read_partition(self, partition: str, output: str | Path) -> list[str]:
        return self.command("read", partition, str(output))

    def write_partition(self, partition: str, image: str | Path) -> list[str]:
        return self.command("write", partition, str(image))

    def scatter(self, scatter_xml: str | Path) -> list[str]:
        return self.command("scatter", str(scatter_xml))

    def format_partition(self, partition: str) -> list[str]:
        return self.command("format", partition)

    def reboot(self, mode: str = "") -> list[str]:
        return self.command("reboot", *([mode] if mode else []))

    # -- additional read-only engine queries -----------------------------
    def storage_info(self) -> list[str]:
        return self.command("storage-info")

    def keys(self) -> list[str]:
        return self.command("keys")

    def get_active_slot(self) -> list[str]:
        return self.command("get-active-slot")

    def set_active_slot(self, slot: str) -> list[str]:
        return self.command("set-active-slot", slot)


def validate_options(options: MtkOptions) -> list[str]:
    """Return a list of problems that must be fixed before a flash."""
    problems: list[str] = []
    if not options.tool or not Path(options.tool).is_file():
        problems.append("MediaTek engine (antumbra.exe) was not found.")
    if not options.da or not Path(options.da).is_file():
        problems.append("Select a valid Download Agent (DA) file.")
    if options.auth and not Path(options.auth).is_file():
        problems.append("The selected auth file does not exist.")
    if options.preloader and not Path(options.preloader).is_file():
        problems.append("The selected preloader file does not exist.")
    if options.backend not in VALID_BACKENDS:
        problems.append(f"Unknown backend '{options.backend}'.")
    if options.log_level not in VALID_LOG_LEVELS:
        problems.append(f"Unknown log level '{options.log_level}'.")
    return problems


def validate_image(image: str | Path, label: str) -> str:
    path = Path(image)
    if not str(image):
        return f"Select a {label}."
    if not path.is_file():
        return f"The {label} does not exist."
    if path.stat().st_size == 0:
        return f"The {label} is empty."
    return ""


def validate_image_fit(image: str | Path, partition_size: int | None) -> str:
    """Return a problem when an image is larger than its target partition.

    Unknown partition sizes are allowed: a custom partition name often has no
    entry in the scatter file, and the engine remains the final authority there.
    """
    if not partition_size or partition_size <= 0:
        return ""
    try:
        size = Path(image).stat().st_size
    except OSError:
        return ""
    if size > partition_size:
        return (
            f"The image is {format_size(size)} but the partition holds only "
            f"{format_size(partition_size)}."
        )
    return ""


def partition_name_ok(name: str) -> bool:
    """Keep user-entered partition names to the characters the engine accepts."""
    if not name:
        return False
    if len(name) > 64:
        return False
    return all(ch.isalnum() or ch in "_-." for ch in name)
