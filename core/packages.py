"""Transsion debloat package list.

SAFE entries are used by the safe pass, AIO entries only by the all-in-one pass. The tags drive both the GUI and the command flow."""

from __future__ import annotations

from dataclasses import dataclass

SAFE = "SAFE"
AIO = "AIO"


@dataclass(frozen=True)
class PackageEntry:
    category: str
    package: str
    tag: str

    @property
    def safe(self) -> bool:
        return self.tag == SAFE

    @property
    def tag_label(self) -> str:
        return "Safe" if self.safe else "All-in-one"


@dataclass(frozen=True)
class PackageGroup:
    title: str
    entries: tuple[PackageEntry, ...]


_RAW_GROUPS: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    ("Assistants / AI", (
        (SAFE, "com.transsion.aivoiceassistant"),
        (SAFE, "com.transsion.folax"),
        (SAFE, "com.transsion.kolun.assistant"),
        (AIO, "com.transsion.tranvoicecommand"),
        (AIO, "com.transsion.smartrecognition"),
    )),
    ("Ads / promo / recommendation / telemetry", (
        (SAFE, "com.transsion.magazinelockscreen"),
        (SAFE, "com.transsion.magazineservice.xos"),
        (SAFE, "com.transsion.mtimes"),
        (SAFE, "com.transsion.personalizedService.xos"),
        (AIO, "com.transsion.tranengine"),
        (SAFE, "com.transsion.statisticalsales"),
        (AIO, "com.transsion.succ"),
        (SAFE, "com.transsion.wezone"),
        (AIO, "com.transsion.mol"),
        (SAFE, "com.idea.questionnaire"),
        (SAFE, "com.transsion.chromecustomization"),
        (SAFE, "com.android.google.adservices.api"),
    )),
    ("App stores / updaters / push", (
        (SAFE, "com.transsnet.store"),
        (SAFE, "net.bat.store"),
        (SAFE, "com.transsion.plat.appupdate"),
        (SAFE, "com.talpa.hiservice"),
        (SAFE, "com.transsion.gamecenter"),
        (SAFE, "com.transsion.themeshop"),
    )),
    ("Cleaners / utilities", (
        (AIO, "com.transsion.phonemaster"),
        (AIO, "com.transsion.phonemanager"),
        (AIO, "com.transsion.applock"),
        (SAFE, "com.transsion.agingfunction"),
        (SAFE, "com.transsion.manualguide"),
        (SAFE, "com.transsion.repaircard"),
        (SAFE, "com.transsion.carlcare"),
        (SAFE, "com.transsion.globalsearch"),
        (AIO, "com.transsion.scanningrecharger"),
        (SAFE, "com.transsion.health"),
        (AIO, "com.rlk.weathers"),
        (SAFE, "com.zaz.translate"),
        (AIO, "com.mediatek.mdmconfig"),
        (SAFE, "com.transsion.tips"),
        (AIO, "com.transsion.filemanagerx"),
        (AIO, "com.transsion.dualapp"),
        (AIO, "com.xui.xhide"),
        (AIO, "com.transsion.tranfacicon"),
        (AIO, "com.geniex.vsimhelper"),
    )),
    ("Transfer / sharing / connect", (
        (SAFE, "com.transsion.mobilecloner"),
        (SAFE, "com.transsion.letswitch"),
        (AIO, "com.transsion.cloudserver"),
        (SAFE, "com.transsion.pcconnect"),
        (SAFE, "com.talpa.share"),
        (SAFE, "com.transsion.wifiplaytogether"),
        (AIO, "com.transsion.audiosmartconnect"),
        (AIO, "tech.palm.find"),
    )),
    ("Launcher / browser / keyboard / media", (
        (SAFE, "com.talpa.hibrowser"),
        (AIO, "com.facemoji.lite.transsion"),
        (SAFE, "com.transsion.videoplayer.overseas"),
        (SAFE, "com.google.android.apps.nbu.files"),
        (SAFE, "com.transsion.magicshow"),
        (SAFE, "com.trassion.infinix.xclub"),
        (AIO, "com.android.chrome"),
        (AIO, "com.funbase.xradio"),
    )),
    ("Wallpapers / kids mode", (
        (SAFE, "com.transsion.livewallpaper.mecha"),
        (SAFE, "com.transsion.livewallpaper.saibo"),
        (SAFE, "com.transsion.livewallpaper.airship"),
        (SAFE, "com.transsion.livewallpaper.spacecraft"),
        (SAFE, "com.transsion.livewallpaper.pictorial"),
        (SAFE, "com.transsion.childmode"),
        (SAFE, "com.transsion.childmode.resoverlay"),
    )),
    ("Facebook / Google extras", (
        (SAFE, "com.facebook.services"),
        (SAFE, "com.facebook.appmanager"),
        (SAFE, "com.facebook.system"),
        (SAFE, "com.google.android.feedback"),
        (SAFE, "com.google.android.projection.gearhead"),
        (SAFE, "com.google.android.videos"),
        (SAFE, "com.google.android.apps.youtube.music"),
        (SAFE, "com.google.android.apps.tachyon"),
        (SAFE, "com.google.android.apps.wellbeing"),
        (SAFE, "com.google.android.gms.location.history"),
        (SAFE, "com.android.hotwordenrollment.xgoogle"),
        (SAFE, "com.android.hotwordenrollment.okgoogle"),
        (AIO, "com.google.android.apps.photos"),
        (AIO, "com.google.android.googlequicksearchbox"),
        (AIO, "com.google.android.healthconnect.controller"),
    )),
)

GROUPS: tuple[PackageGroup, ...] = tuple(
    PackageGroup(
        title=title,
        entries=tuple(
            PackageEntry(category=title, package=package, tag=tag)
            for tag, package in entries
        ),
    )
    for title, entries in _RAW_GROUPS
)

ALL_ENTRIES: tuple[PackageEntry, ...] = tuple(
    entry for group in GROUPS for entry in group.entries
)
SAFE_ENTRIES: tuple[PackageEntry, ...] = tuple(e for e in ALL_ENTRIES if e.safe)
AIO_ENTRIES: tuple[PackageEntry, ...] = tuple(e for e in ALL_ENTRIES if not e.safe)
ALL_PACKAGES: tuple[str, ...] = tuple(e.package for e in ALL_ENTRIES)
SAFE_PACKAGES: tuple[str, ...] = tuple(e.package for e in SAFE_ENTRIES)
AIO_PACKAGES: tuple[str, ...] = tuple(e.package for e in AIO_ENTRIES)

TOTAL_COUNT = len(ALL_ENTRIES)
SAFE_COUNT = len(SAFE_ENTRIES)
AIO_COUNT = len(AIO_ENTRIES)

_BY_PACKAGE = {entry.package: entry for entry in ALL_ENTRIES}


def entry_for(package: str) -> PackageEntry | None:
    return _BY_PACKAGE.get(package)


def packages_for_mode(mode: str) -> tuple[str, ...]:
    """``safe`` -> safe list, ``all`` -> every entry, ``custom`` -> caller list."""
    if mode.lower() == "safe":
        return SAFE_PACKAGES
    if mode.lower() == "all":
        return ALL_PACKAGES
    return ()
