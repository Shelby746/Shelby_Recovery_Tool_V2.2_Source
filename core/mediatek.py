"""Scatter parsing and firmware validation.

No flashing happens here. antumbra does the download; this module reads the XML, checks the referenced images and builds the summaries."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

KNOWN_FIELDS = {
    "partition_index",
    "partition_name",
    "file_name",
    "is_download",
    "type",
    "partition_size",
    "region",
    "storage",
    "boundary",
    "physical_start_addr",
    "linear_start_addr",
    "file_system",
}

CHIP_RE = re.compile(r"(MT\d{4}|MTK\d{4}|[A-Z]{2}\d{4})", re.IGNORECASE)


@dataclass
class ScatterPartition:
    index: str = ""
    name: str = ""
    file_name: str = ""
    is_download: bool = False
    kind: str = ""
    size_text: str = ""
    region: str = ""
    storage: str = ""
    file_path: Path | None = None
    exists: bool = False

    @property
    def size_bytes(self) -> int | None:
        return parse_size(self.size_text)

    @property
    def size_human(self) -> str:
        size = self.size_bytes
        return format_size(size) if size is not None else self.size_text or "-"

    @property
    def needs_image(self) -> bool:
        return self.is_download and self.file_name.upper() not in {"", "NONE"}


@dataclass
class ScatterReport:
    path: Path
    partitions: list[ScatterPartition] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def download_partitions(self) -> list[ScatterPartition]:
        return [p for p in self.partitions if p.needs_image]

    @property
    def missing(self) -> list[ScatterPartition]:
        return [p for p in self.download_partitions if not p.exists]

    @property
    def valid(self) -> bool:
        return not self.errors and bool(self.partitions)

    @property
    def ready(self) -> bool:
        return self.valid and not self.missing

    @property
    def summary(self) -> str:
        if not self.partitions:
            return "No partitions found"
        parts = [f"{len(self.partitions)} partitions"]
        if self.download_partitions:
            parts.append(f"{len(self.download_partitions)} to flash")
        if self.missing:
            parts.append(f"{len(self.missing)} missing")
        return " / ".join(parts)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].strip().lower()


def parse_size(text: str) -> int | None:
    if not text:
        return None
    value = text.strip()
    try:
        if value.lower().startswith("0x"):
            return int(value, 16)
        return int(value, 10)
    except ValueError:
        match = re.match(r"^([0-9]+)\s*([KMG]?B?)$", value, re.IGNORECASE)
        if not match:
            return None
        number = int(match.group(1))
        unit = match.group(2).upper().rstrip("B")
        factor = {"": 1, "K": 1024, "M": 1024 ** 2, "G": 1024 ** 3}.get(unit, 1)
        return number * factor


def format_size(size: int | None) -> str:
    if size is None:
        return "-"
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def parse_scatter(path: str | Path) -> ScatterReport:
    scatter_path = Path(path)
    report = ScatterReport(path=scatter_path)
    if not scatter_path.is_file():
        report.errors.append("Scatter file does not exist.")
        return report

    try:
        tree = ET.parse(scatter_path)
    except ET.ParseError as exc:
        report.errors.append(f"Invalid XML: {exc}")
        return report
    except OSError as exc:
        report.errors.append(f"Could not read the file: {exc}")
        return report

    root = tree.getroot()
    current: dict[str, str] | None = None

    def flush() -> None:
        nonlocal current
        if not current:
            return
        name = current.get("partition_name", "").strip()
        if not name:
            current = None
            return
        file_name = current.get("file_name", "").strip()
        is_download = current.get("is_download", "").strip().lower() == "true"
        file_path: Path | None = None
        exists = False
        if file_name.upper() not in {"", "NONE"}:
            file_path = Path(file_name)
            if not file_path.is_absolute():
                file_path = scatter_path.parent / file_name
            exists = file_path.is_file()
        report.partitions.append(
            ScatterPartition(
                index=current.get("partition_index", ""),
                name=name,
                file_name=file_name,
                is_download=is_download,
                kind=current.get("type", ""),
                size_text=current.get("partition_size", ""),
                region=current.get("region", ""),
                storage=current.get("storage", ""),
                file_path=file_path,
                exists=exists,
            )
        )
        current = None

    for element in root.iter():
        tag = _local(element.tag)
        if tag == "partition_index":
            flush()
            current = {"partition_index": (element.text or "").strip()}
        elif current is not None and tag in KNOWN_FIELDS:
            text = (element.text or "").strip()
            if text:
                current[tag] = text
    flush()

    if not report.partitions:
        report.errors.append(
            "No partition entries were found. Is this a MediaTek scatter file?"
        )
        return report

    duplicated = {
        partition.name for partition in report.partitions
        if sum(1 for other in report.partitions if other.name == partition.name) > 1
    }
    if duplicated:
        report.warnings.append(
            "Duplicate partition entries: " + ", ".join(sorted(duplicated))
        )

    missing = report.missing
    if missing:
        names = ", ".join(partition.file_name for partition in missing[:6])
        if len(missing) > 6:
            names += f" and {len(missing) - 6} more"
        report.warnings.append(f"Missing firmware images next to the scatter file: {names}")

    if not report.download_partitions:
        report.warnings.append(
            "No downloadable partitions are marked in this scatter file."
        )
    if not scatter_path.parent.is_dir():
        report.errors.append("Scatter folder is not accessible.")
    return report


def find_scatter_files(folder: str | Path) -> list[Path]:
    base = Path(folder)
    if not base.is_dir():
        return []
    return sorted(
        (path for path in base.rglob("*.xml") if path.is_file()),
        key=lambda p: (len(p.parts), p.name.lower()),
    )


@dataclass(frozen=True)
class DaFile:
    path: Path
    name: str
    chip: str
    size: int

    @property
    def size_human(self) -> str:
        return format_size(self.size)

    @property
    def label(self) -> str:
        suffix = f"  [{self.chip}]" if self.chip else ""
        return f"{self.name}{suffix}  ({self.size_human})"


def scan_da_files(folder: str | Path) -> list[DaFile]:
    base = Path(folder)
    if not base.is_dir():
        return []
    files: list[DaFile] = []
    for path in sorted(base.glob("*.bin"), key=lambda p: p.name.lower()):
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        match = CHIP_RE.search(path.stem)
        chip = match.group(1).upper() if match else ""
        files.append(DaFile(path=path, name=path.name, chip=chip, size=size))
    return files


CHIP_MODEL_RE = re.compile(r"(?:MTK|MT|K)(\d{4})", re.IGNORECASE)


def detect_chipset(*names: str | Path | None) -> str:
    """Return the MTxxxx model found in a file, folder or package name."""
    for name in names:
        if not name:
            continue
        match = CHIP_MODEL_RE.search(Path(str(name)).name)
        if match:
            return f"MT{match.group(1)}"
    return ""


def da_candidates_for_chip(folder: str | Path, chip: str) -> list[DaFile]:
    """DA files in ``folder`` whose name mentions ``chip``."""
    wanted = (chip or "").upper()
    if not wanted:
        return []
    return [entry for entry in scan_da_files(folder) if wanted in entry.name.upper()]


def pick_da_for_chip(folder: str | Path, chip: str) -> DaFile | None:
    """Pick the most likely bundled DA for a chipset.

    The choice is deterministic and the operator can always override it in the
    DA library combo.  Names of the form ``DA<chip>.bin`` win over
    ``DA_<chip>...``; everything else is alphabetical.
    """
    candidates = da_candidates_for_chip(folder, chip)
    if not candidates:
        return None
    wanted = chip.upper()

    def rank(entry: DaFile) -> tuple[int, str]:
        stem = Path(entry.name).stem.upper()
        if stem == f"DA{wanted}":
            return (0, entry.name.lower())
        if stem.startswith(f"DA_{wanted}") or stem.startswith(f"DA{wanted}_"):
            return (1, entry.name.lower())
        return (2, entry.name.lower())

    return sorted(candidates, key=rank)[0]



def validate_image(path: str | Path, allowed_suffixes: tuple[str, ...] = (".img", ".bin")) -> str:
    """Return an empty string when the image is usable, otherwise a reason."""
    image = Path(path)
    if not path:
        return "No file selected."
    if not image.is_file():
        return "File does not exist."
    if image.stat().st_size == 0:
        return "File is empty."
    if image.suffix.lower() not in allowed_suffixes:
        return f"Unexpected file type '{image.suffix or 'none'}'."
    return ""
