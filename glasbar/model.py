"""Portable configuration model (no GUI or Windows dependencies)."""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
import json, os, re, sys, tempfile, math
from pathlib import Path
from uuid import uuid4

SCHEMA = 1
WIDGET_MIN_WIDTH, WIDGET_MAX_WIDTH = 260, 960
WIDGET_MIN_HEIGHT, WIDGET_MAX_HEIGHT = 150, 600
SETTINGS_DEFAULT_WIDTH, SETTINGS_DEFAULT_HEIGHT = 1120, 820
SYSTEM_WIDGET_TYPES = ('cpu','ram','gpu','network','disk')
MONITOR_WIDGET_TYPES = SYSTEM_WIDGET_TYPES + ('processes',)
WIDGET_TYPES = SYSTEM_WIDGET_TYPES + ('audio','clock','weather','processes')
WIDGET_NAMES = {'cpu':'Загрузка процессора','ram':'Оперативная память','gpu':'Видеокарта','network':'Сеть','disk':'Диск','audio':'Визуализатор звука','clock':'Часы','weather':'Погода','processes':'Топ процессов'}
HEX = re.compile(r'^#[0-9a-fA-F]{6}$')


def uid():
    return uuid4().hex


def integer(value, default, low, high):
    try:
        return max(low, min(high, int(value)))
    except (ValueError, TypeError, OverflowError):
        return default


def string(value, default='', max_len=4096):
    return value[:max_len] if isinstance(value, str) else default


def color(value, default):
    return value.lower() if isinstance(value, str) and HEX.fullmatch(value) else default


def boolean(value, default):
    return value if isinstance(value, bool) else default


@dataclass
class Shortcut:
    id: str = field(default_factory=uid)
    name: str = 'Приложение'
    target: str = ''
    icon: str = ''
    arguments: str = ''
    working_dir: str = ''
    kind: str = 'shortcut'
    children: list[Shortcut] = field(default_factory=list)

    @classmethod
    def from_dict(cls,data,allow_group=True):
        if not isinstance(data,dict):return None
        kind=data.get('kind','shortcut')
        if kind not in ('shortcut','group','separator'):kind='shortcut'
        if not allow_group and kind!='shortcut':return None
        target=string(data.get('target')).strip()
        if kind=='shortcut' and not target:return None
        default={'shortcut':'Приложение','separator':'Разделитель','group':'Группа'}[kind]
        item=cls(id=string(data.get('id'),uid(),64) or uid(),name=string(data.get('name'),default,128).strip() or default,
                 target=target if kind=='shortcut' else '',icon=string(data.get('icon')) if kind!='separator' else '',
                 arguments=string(data.get('arguments')) if kind=='shortcut' else '',working_dir=string(data.get('working_dir')) if kind=='shortcut' else '',kind=kind)
        if kind=='group' and isinstance(data.get('children'),list):
            seen=set()
            for row in data['children']:
                child=cls.from_dict(row,False)
                if child:
                    if child.id in seen:child.id=uid()
                    seen.add(child.id);item.children.append(child)
        return item


def count_shortcuts(items):
    return sum(len(i.children) if i.kind=='group' else int(i.kind=='shortcut') for i in items)


def group_selected(items,indices,name):
    """Group selected shortcuts in their original order, at the first index."""
    positions=sorted(set(indices))
    if not positions or any(i<0 or i>=len(items) for i in positions):raise ValueError('Выбери ярлыки.')
    selected=[items[i] for i in positions]
    if any(item.kind!='shortcut' for item in selected):raise ValueError('Выбирай только обычные ярлыки, без групп и разделителей.')
    group=Shortcut(name=name.strip()[:128] or 'Группа',kind='group',children=selected)
    for i in reversed(positions):items.pop(i)
    items.insert(positions[0],group);return group


def ungroup(items,index):
    if not 0<=index<len(items) or items[index].kind!='group':raise ValueError('Выбери группу.')
    group=items[index];seen={item.id for i,item in enumerate(items) if i!=index}
    for child in group.children:
        if child.id in seen:child.id=uid()
        seen.add(child.id)
    items[index:index+1]=group.children
    return group.children


def regenerate_ids(item):
    item.id=uid()
    for child in item.children:regenerate_ids(child)


@dataclass
class Bar:
    id: str = field(default_factory=uid)
    name: str = 'Новая панель'
    x: int = 80
    y: int = 80
    orientation: str = 'horizontal'
    shape: str = 'rounded'
    background: str = '#3e2730'
    background_end: str = '#211c32'
    background_mode: str = 'gradient'
    gradient_direction: str = 'diagonal'
    gradient_angle: int = 45
    gradient_three: bool = False
    background_middle: str = '#583957'
    gradient_midpoint: int = 50
    border: str = '#ac8193'
    hover: str = '#ba8b9b'
    opacity: int = 84
    border_opacity: int = 58
    hover_opacity: int = 32
    highlight: int = 10
    shadow_enabled: bool = False
    shadow_color: str = '#090b14'
    shadow_opacity: int = 40
    shadow_blur: int = 10
    shadow_offset: int = 6
    glow_enabled: bool = False
    glow_color: str = '#ad79db'
    glow_opacity: int = 35
    glow_radius: int = 8
    native_blur: bool = False
    hover_animation: bool = False
    hover_scale: int = 18
    hover_duration: int = 180
    radius: int = 14
    icon_size: int = 48
    spacing: int = 12
    padding: int = 10
    border_width: int = 1
    # True: above normal windows. False: pinned to desktop Z-order.
    topmost: bool = True
    locked: bool = False
    visible: bool = True
    labels: bool = False
    label_custom_color: bool = False
    label_color: str = '#ecf5ff'
    label_font_size: int = 8
    snap_edges: bool = True
    snap_panels: bool = True
    snap_distance: int = 14
    panel_gap: int = 8
    dock_edge: str = 'none'
    auto_hide: bool = False
    hide_delay: int = 900
    reveal_size: int = 6
    separator_size: int = 10
    separator_opacity: int = 70
    widget_type: str = 'none'
    widget_width: int = 360
    widget_height: int = 184
    widget_interval: int = 1
    widget_history: int = 60
    widget_text: str = '#ecf5ff'
    widget_accent: str = '#74dcd4'
    widget_secondary: str = '#b7a0ff'
    widget_disk: str = ''
    widget_network: str = ''
    widget_gpu: int = 0
    widget_gpu_auto: bool = True
    process_sort: str = 'cpu'
    weather_city: str = ''
    weather_lat: str = ''
    weather_lon: str = ''
    audio_style: str = 'bars'
    audio_gain: int = 100
    audio_fps: int = 20
    audio_bands: int = 32
    clock_style: str = 'digital'
    clock_seconds: bool = True
    clock_date: bool = True
    clock_24h: bool = True
    clock_numbers: bool = True
    shortcuts: list[Shortcut] = field(default_factory=list)

    @property
    def is_widget(self):
        return self.widget_type in WIDGET_TYPES


    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict):
            return None
        b = cls()
        b.id = string(data.get('id'), b.id, 64) or b.id
        b.name = string(data.get('name'), b.name, 128).strip() or b.name
        for k in ('x', 'y'):
            setattr(b, k, integer(data.get(k), getattr(b, k), -100000, 100000))
        for k, choices in [('orientation', ('horizontal', 'vertical')),
                           ('shape', ('rounded', 'square', 'pill')),
                           ('background_mode', ('solid', 'gradient')),
                           ('gradient_direction', ('horizontal', 'vertical', 'diagonal', 'diagonal_reverse', 'custom')),
                           ('dock_edge', ('none','top','bottom','left','right')),
                           ('widget_type', ('none',)+WIDGET_TYPES), ('audio_style', ('wave','bars','dots')), ('clock_style', ('digital','analog')), ('process_sort', ('cpu','ram'))]:
            value = data.get(k)
            if value in choices:
                setattr(b, k, value)
        # Old versions stored a single solid colour, not a gradient.
        if 'background_mode' not in data: b.background_mode = 'solid'
        for k in ('background', 'background_end', 'background_middle', 'border', 'hover', 'shadow_color', 'glow_color', 'widget_text', 'widget_accent', 'widget_secondary', 'label_color'):
            setattr(b, k, color(data.get(k), getattr(b, k)))
        for k, lo, hi in [('opacity', 0, 100), ('border_opacity', 0, 100), ('hover_opacity', 0, 100),
                           ('highlight', 0, 40), ('radius', 0, 60), ('icon_size', 24, 128),
                           ('spacing', 0, 40), ('padding', 4, 36), ('border_width', 0, 5),
                           ('gradient_angle', 0, 359), ('gradient_midpoint', 5, 95),
                           ('shadow_opacity', 0, 100), ('shadow_blur', 1, 24), ('shadow_offset', 0, 18),
                           ('glow_opacity', 0, 100), ('glow_radius', 1, 24),
                           ('hover_scale', 0, 35), ('hover_duration', 80, 450),
                           ('snap_distance', 0, 40), ('panel_gap', 0, 40), ('hide_delay', 250, 4000),
                           ('reveal_size', 4, 14), ('separator_size', 4, 28), ('separator_opacity', 0, 100),
                           ('widget_width', WIDGET_MIN_WIDTH, WIDGET_MAX_WIDTH), ('widget_height', WIDGET_MIN_HEIGHT, WIDGET_MAX_HEIGHT), ('widget_interval', 1, 10),
                           ('widget_history', 15, 120), ('widget_gpu', 0, 15), ('label_font_size',8,14), ('audio_gain',25,300), ('audio_fps',10,30), ('audio_bands',12,48)]:
            setattr(b, k, integer(data.get(k), getattr(b, k), lo, hi))
        for k in ('topmost', 'locked', 'visible', 'labels', 'gradient_three', 'shadow_enabled', 'glow_enabled', 'native_blur', 'hover_animation', 'snap_edges', 'snap_panels', 'auto_hide', 'clock_seconds', 'clock_date', 'clock_24h', 'clock_numbers', 'label_custom_color'):
            setattr(b, k, boolean(data.get(k), getattr(b, k)))
        b.widget_disk=string(data.get('widget_disk'),max_len=512).strip()
        b.widget_network=string(data.get('widget_network'),max_len=128).strip()
        b.widget_gpu_auto=boolean(data.get('widget_gpu_auto'),b.widget_gpu==0)
        from .weather import coordinates
        pair=coordinates(data.get('weather_lat'),data.get('weather_lon'))
        city=string(data.get('weather_city'),max_len=160).strip()
        if pair and city:b.weather_city=city;b.weather_lat,b.weather_lon=pair
        if b.is_widget:
            b.hover_animation=False
            if b.shape=='pill':b.shape='rounded'
        rows = data.get('shortcuts', [])
        if isinstance(rows, list):
            seen = set()
            for row in rows:
                s = Shortcut.from_dict(row)
                if s:
                    if s.id in seen:
                        s.id = uid()
                    seen.add(s.id)
                    b.shortcuts.append(s)
        return b


class UnsupportedSchema(ValueError):
    pass


@dataclass
class Config:
    schema: int = SCHEMA
    bars: list[Bar] = field(default_factory=list)
    settings_width: int = SETTINGS_DEFAULT_WIDTH
    settings_height: int = SETTINGS_DEFAULT_HEIGHT
    profiles: list[dict] = field(default_factory=list)
    default_profile_id: str = ''
    workspaces: list[dict] = field(default_factory=list)
    active_workspace_id: str = ''
    ui_theme: str = 'graphite'
    ui_accent: str = ''
    ui_opacity: int = 100
    ui_blur: bool = False
    game_auto: bool = True

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict):
            raise ValueError('Некорректный формат конфигурации')
        if 'schema' not in data:raise ValueError('Версия конфигурации отсутствует')
        if data.get('schema') != SCHEMA:
            raise UnsupportedSchema('Неподдерживаемая версия конфигурации')
        if not isinstance(data.get('bars'), list):
            raise ValueError('Список панелей отсутствует')
        from .workspaces import parse_bars, normalize_workspaces
        bars = parse_bars(data['bars'])
        workspaces = normalize_workspaces(data.get('workspaces', []))
        active = string(data.get('active_workspace_id'), max_len=64)
        snapshot = next((p for p in workspaces if p['id'] == active), None)
        if snapshot is not None:
            bars = parse_bars(snapshot['bars'])
        else:
            active = ''
        from .profiles import normalize_profiles, builtin_profiles
        custom=normalize_profiles(data.get('profiles',[]))
        selected=string(data.get('default_profile_id'),max_len=64)
        if not any(p['id']==selected for p in builtin_profiles()+custom):selected=''
        from .appearance import normalize_preferences
        theme,accent,opacity,blur=normalize_preferences(data.get('ui_theme'),data.get('ui_accent'),data.get('ui_opacity'),data.get('ui_blur'))
        return cls(bars=bars,settings_width=integer(data.get('settings_width'),SETTINGS_DEFAULT_WIDTH,640,3840),
                   settings_height=integer(data.get('settings_height'),SETTINGS_DEFAULT_HEIGHT,440,2160),
                   profiles=custom,default_profile_id=selected,
                   workspaces=workspaces,active_workspace_id=active,ui_theme=theme,ui_accent=accent,ui_opacity=opacity,ui_blur=blur,game_auto=boolean(data.get('game_auto'),True))


def new_widget(kind):
    if kind not in WIDGET_TYPES:raise ValueError('Неизвестный тип виджета.')
    return Bar(name=WIDGET_NAMES[kind],widget_type=kind,background='#17283b',
               background_end='#28243d',border='#7d9bac',opacity=88,border_opacity=65,
               widget_accent={'cpu':'#76ddcf','ram':'#7cbcf3','gpu':'#ffc385','network':'#76ddcf','disk':'#7cbcf3','audio':'#76ddcf','clock':'#e6c6a0','weather':'#83d8f6','processes':'#8de1c9'}[kind],widget_secondary='#b9a2ff',
               highlight=5,shadow_enabled=True,shadow_blur=7,shadow_opacity=42,
               radius=15,widget_height={'cpu':202,'ram':174,'gpu':192,'network':185,'disk':192,'audio':190,'clock':214,'weather':190,'processes':204}[kind])


def default_config():
    return Config(bars=[Bar(name='Быстрый запуск',shadow_enabled=True,hover_animation=True,shortcuts=[
        Shortcut(name='Проводник', target='explorer.exe'),
        Shortcut(name='Блокнот', target='notepad.exe'),
        Shortcut(name='Калькулятор', target='calc.exe'),
        Shortcut(name='Параметры', target='ms-settings:'),
    ])])


def config_path(portable=False):
    if portable:
        base = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent.parent
        return base / 'config.json'
    return Path(os.environ.get('APPDATA') or Path.home() / '.config') / 'GlasBar LU' / 'config.json'


def load_config(path: Path):
    return Config.from_dict(json.loads(path.read_text(encoding='utf-8-sig')))


def config_payload(config: Config):
    payload = asdict(config)
    for row in payload['workspaces']:
        if row['id'] == config.active_workspace_id:
            row['bars'] = payload['bars']
            break
    return payload


def save_config(path: Path, config: Config):
    """Atomic write, never truncate existing valid config in case of failure."""
    payload = config_payload(config)
    save_json(path,payload)
    config.workspaces = payload['workspaces']


def json_bytes(data):
    return (json.dumps(data, ensure_ascii=False, indent=2)+'\n').encode('utf-8')


def save_json(path: Path, data):
    atomic_bytes(path,json_bytes(data))


def atomic_bytes(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.glasbar-', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, path)
    finally:
        try: os.unlink(temporary)
        except FileNotFoundError: pass


def shortcut_name(target):
    target = target.strip().rstrip('\\/')
    if '://' in target:
        return target.split('://', 1)[1].split('/', 1)[0] or target
    leaf = re.split(r'[\\/]', target)[-1]
    return leaf.rsplit('.', 1)[0] if '.' in leaf and not leaf.startswith('.') else leaf or 'Ярлык'


def icon_area(bar: Bar):
    return math.ceil(bar.icon_size*(1+bar.hover_scale/100)) if bar.hover_animation else bar.icon_size


def panel_layout(bar: Bar):
    """Logical cells, including compact variable-width separators."""
    if bar.is_widget:return bar.widget_width,bar.widget_height,[]
    edge=max(bar.padding,bar.border_width+2);grip=12;label_h=max(19,bar.label_font_size+11) if bar.labels else 0;area=icon_area(bar)
    cw=max(area,80) if bar.labels else area;ch=area+label_h;cells=[];cursor=edge+grip
    if bar.orientation=='vertical':
        for item in bar.shortcuts:
            height=bar.separator_size if item.kind=='separator' else ch
            cells.append((edge,cursor,cw,height));cursor+=height+bar.spacing
        h=cursor-bar.spacing+edge if cells else edge*2+grip+ch
        return edge*2+cw,h,cells
    for item in bar.shortcuts:
        width=bar.separator_size if item.kind=='separator' else cw
        cells.append((cursor,edge,width,ch));cursor+=width+bar.spacing
    w=cursor-bar.spacing+edge if cells else edge*2+grip+cw
    return w,edge*2+ch,cells


def visual_layout(bar: Bar):
    """Keep the saved x/y on the logical bar, not its transparent effect margin."""
    w,h,cells=panel_layout(bar)
    shadow=bar.shadow_blur*3+2 if bar.shadow_enabled and bar.shadow_opacity else 0
    glow=bar.glow_radius*3+2 if bar.glow_enabled and bar.glow_opacity else 0
    left=max(shadow,glow);top=max(max(0,shadow-bar.shadow_offset) if shadow else 0,glow)
    right=left;bottom=max(shadow+bar.shadow_offset if shadow else 0,glow)
    return w+left+right,h+top+bottom,left,top,w,h,[(x+left,y+top,cw,ch) for x,y,cw,ch in cells]


def shape_radius(bar, w, h):
    if bar.shape == 'square':
        return 0
    if bar.shape == 'pill':
        return min(w, h) // 2
    return min(bar.radius, w // 2, h // 2)


def reorder(items, index, shift):
    new = index + shift
    if 0 <= index < len(items) and 0 <= new < len(items):
        items[index], items[new] = items[new], items[index]
        return new
    return index
