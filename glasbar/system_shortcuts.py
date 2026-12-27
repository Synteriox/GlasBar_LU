"""Portable definitions of four native Windows shortcuts and icon identifiers.

Icon references are stored in the existing Shortcut.icon string. No schema
change, copied Windows resources or absolute machine-specific paths needed.
"""
from dataclasses import dataclass
import ntpath
import os
from pathlib import Path
from .model import Shortcut

EXPLORER = r'%SystemRoot%\explorer.exe'
CONTROL = r'%SystemRoot%\System32\control.exe'


@dataclass(frozen=True)
class SystemShortcut:
    key: str
    name: str
    target: str
    arguments: str
    folder_id: str | None = None  # Microsoft KNOWNFOLDERID, not a CLSID
    stock_id: int | None = None

    @property
    def icon(self):return 'system:'+self.key

    def create(self):
        return Shortcut(name=self.name,target=self.target,arguments=self.arguments,icon=self.icon)


PRESETS = (
    SystemShortcut('computer','Мой компьютер',EXPLORER,'shell:MyComputerFolder','0AC0837C-BBF8-452A-850D-79D08E667CA7',94),
    SystemShortcut('recycle','Корзина',EXPLORER,'shell:RecycleBinFolder','B7534046-3ECB-4C18-BE4E-64CD4CB7D6AC',31),
    SystemShortcut('explorer','Проводник',EXPLORER,'',None,3),
    SystemShortcut('control','Панель управления',CONTROL,'','82A74AEB-AEB4-465C-A014-D097EE346D63'),
)
BY_KEY = {p.key:p for p in PRESETS}
BY_ICON = {p.icon:p for p in PRESETS}


def system_icon(value):
    return BY_ICON.get(value.casefold()) if isinstance(value,str) else None


def preset_for(item):
    """Recognize previously manually configured Explorer shell shortcuts."""
    if item.kind!='shortcut':return None
    exe=ntpath.basename(item.target.replace('/','\\')).casefold()
    args=item.arguments.strip().casefold()
    if exe in ('explorer','explorer.exe'):
        if args=='shell:controlpanelfolder':return BY_KEY['control']
        for p in PRESETS[:3]:
            if args==p.arguments.casefold():return p
    if exe in ('control','control.exe') and not args:return BY_KEY['control']
    return None


def icon_reference(item):
    if item.icon:return item.icon
    p=preset_for(item)
    return p.icon if p else ''


def valid_icon_reference(value):
    return not value or system_icon(value) is not None or Path(os.path.expandvars(os.path.expanduser(value))).is_file()


def append_presets(items,keys):
    """Add requested presets in menu order, avoiding existing equivalent links."""
    wanted=set(keys)
    existing={p.key for item in items if (p:=preset_for(item)) is not None}
    added=[]
    for preset in PRESETS:
        if preset.key in wanted and preset.key not in existing:
            item=preset.create();items.append(item);added.append(item)
    return added
