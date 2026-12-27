"""Portable appearance presets. No shortcuts, coordinates, or sources in a style."""
from __future__ import annotations
from copy import copy
from pathlib import Path
import json,re
from .model import Bar, string, uid, save_json

MAX_PROFILES=128
MAX_PROFILE_BYTES=512*1024
PROFILE_FORMAT='glasbar-lu-appearance'
PROFILE_VERSION=1

PALETTE_FIELDS=(
    'background_mode','background','background_end','background_middle','gradient_three',
    'gradient_direction','gradient_angle','gradient_midpoint','border','hover',
    'shadow_color','glow_color','widget_text','widget_accent','widget_secondary',
    'label_custom_color','label_color',
)
EFFECT_FIELDS=(
    'opacity','border_opacity','hover_opacity','highlight','shadow_enabled','shadow_opacity',
    'shadow_blur','shadow_offset','glow_enabled','glow_opacity','glow_radius',
)
SHAPE_FIELDS=('shape','radius','border_width','label_font_size')
# Animation, native blur, padding, layout, data options and visibility stay local.
STYLE_FIELDS=PALETTE_FIELDS+EFFECT_FIELDS+SHAPE_FIELDS
SCOPES={'all':STYLE_FIELDS,'palette':PALETTE_FIELDS,'effects':EFFECT_FIELDS,
        'shape':SHAPE_FIELDS}
SCOPE_NAMES={'Всё оформление':'all','Только палитра':'palette','Только эффекты и прозрачность':'effects','Только форма и подписи':'shape'}
_HOTBAR_ONLY={'hover','hover_opacity','label_color','label_custom_color','label_font_size'}
_WIDGET_ONLY={'widget_text','widget_accent','widget_secondary'}

def style_snapshot(bar):
    return {k:getattr(bar,k) for k in STYLE_FIELDS}

def clean_style(values):
    if not isinstance(values,dict):return {}
    supplied={k:values[k] for k in STYLE_FIELDS if k in values}
    if not supplied:return {}
    safe=Bar.from_dict(supplied)
    return {k:getattr(safe,k) for k in supplied}

def clean_name(name):
    return ' '.join(''.join(c if c.isprintable() else ' ' for c in string(name,max_len=128)).split())[:64].strip()

def make_profile(name,bar):
    name=clean_name(name)
    if not name:raise ValueError('Укажи название профиля.')
    return {'id':uid(),'name':name,'style':style_snapshot(bar)}

def normalize_profile(row):
    if not isinstance(row,dict):return None
    name=clean_name(row.get('name'))
    style=clean_style(row.get('style'))
    if not name or not style:return None
    ident=string(row.get('id'),max_len=64)
    if not re.fullmatch(r'[0-9a-f]{32}',ident):ident=uid()
    return {'id':ident,'name':name,'style':style}

def unique_name(name,existing):
    taken={p['name'].casefold() for p in existing}
    if name.casefold() not in taken:return name
    for i in range(2,MAX_PROFILES+2):
        suffix=f' ({i})';candidate=name[:64-len(suffix)]+suffix
        if candidate.casefold() not in taken:return candidate
    raise ValueError('Слишком много профилей.')

def normalize_profiles(rows):
    if not isinstance(rows,list):return []
    result=[];seen=set()
    for row in rows[:MAX_PROFILES]:
        p=normalize_profile(row)
        if p:
            if p['id'] in seen:p['id']=uid()
            p['name']=unique_name(p['name'],result)
            result.append(p);seen.add(p['id'])
    return result

def add_profile(existing,profile):
    if len(existing)>=MAX_PROFILES:raise ValueError(f'Можно сохранить не более {MAX_PROFILES} профилей.')
    p=normalize_profile(profile)
    if not p:raise ValueError('Некорректный профиль.')
    if any(v['id']==p['id'] for v in existing):p['id']=uid()
    p['name']=unique_name(p['name'],existing)
    return [*existing,p],p

def style_patch(bar,profile,scope='all'):
    if scope not in SCOPES:raise ValueError('Неизвестный режим применения.')
    cleaned=clean_style(profile.get('style'))
    skip=_HOTBAR_ONLY if bar.is_widget else _WIDGET_ONLY
    patch={k:cleaned[k] for k in SCOPES[scope] if k in cleaned and k not in skip}
    if bar.is_widget and patch.get('shape')=='pill':patch['shape']='rounded'
    return patch

def styled_bar(bar,profile,scope='all'):
    result=copy(bar)
    for k,v in style_patch(bar,profile,scope).items():setattr(result,k,v)
    return result

def export_profiles(path,profiles):
    rows=normalize_profiles(profiles)
    if not rows:raise ValueError('Нет профилей для экспорта.')
    save_json(Path(path),{'format':PROFILE_FORMAT,'version':PROFILE_VERSION,'profiles':rows})

def import_profiles(path,existing):
    path=Path(path)
    if path.stat().st_size>MAX_PROFILE_BYTES:raise ValueError('Файл профилей слишком большой (максимум 512 КиБ).')
    doc=json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(doc,dict) or doc.get('format')!=PROFILE_FORMAT or doc.get('version')!=PROFILE_VERSION:
        raise ValueError('Это не поддерживаемый файл профилей GlasBar LU.')
    rows=doc.get('profiles')
    if not isinstance(rows,list) or not rows or len(rows)+len(existing)>MAX_PROFILES:
        raise ValueError('Некорректное количество профилей или превышен лимит.')
    result=list(existing);added=[]
    for row in rows:
        p=normalize_profile(row)
        if not p:raise ValueError('В файле есть некорректный профиль. Импорт отменён.')
        p['id']=uid()  # import is a copy, never replace an existing profile
        result,p=add_profile(result,p);added.append(p)
    return result,added

def _theme(ident,name,start,end,border,accent,secondary,**overrides):
    bar=Bar(background=start,background_end=end,border=border,hover=accent,
            widget_text='#eef4ff',widget_accent=accent,widget_secondary=secondary,
            opacity=88,border_opacity=65,radius=16,highlight=5,
            shadow_enabled=True,shadow_blur=8,shadow_opacity=45,shadow_offset=4,
            glow_color=accent,hover_opacity=24,gradient_direction='diagonal',
            label_custom_color=True,label_color='#eef4ff')
    for k,v in overrides.items():setattr(bar,k,v)
    return {'id':'builtin:'+ident,'name':name,'style':style_snapshot(bar)}

def builtin_profiles():
    # New copies on each call: built-ins never become mutable user state.
    return [
        _theme('midnight','Midnight Glass','#15283b','#302441','#6b9eb6','#77ddcc','#bba2ff'),
        _theme('mint','Mint Frost','#123a3a','#162c36','#67bda8','#a7f1cf','#74c8ed',opacity=83),
        _theme('aurora','Aurora Neon','#392253','#162e51','#a58bf0','#8bf5e2','#db9dff',gradient_three=True,background_middle='#174d61',gradient_direction='custom',gradient_angle=35,gradient_midpoint=48,glow_enabled=True,glow_opacity=42,glow_radius=8),
        _theme('bordeaux','Bordeaux Velvet','#502331','#291923','#b86e8c','#ffc3a5','#ea8bab',opacity=91,shadow_color='#180a13'),
        _theme('amber','Amber Gold','#4b3524','#231c26','#cba46c','#ffd89c','#d9afde',gradient_direction='horizontal',radius=19),
        _theme('arctic','Arctic Blue','#153c5a','#142637','#79b6e4','#92e7ff','#b8c5ff',gradient_direction='vertical'),
        _theme('graphite','Graphite Minimal','#282c34','#15191f','#72788a','#c9d6e5','#8da6d7',background_mode='solid',opacity=94,border_opacity=35,radius=8,highlight=0,shadow_enabled=False),
        _theme('clear','Clear Glass','#1a2636','#273852','#8eb7cf','#8ce9e0','#d3c4ff',opacity=0,border_opacity=38,highlight=0,shadow_enabled=False,glow_enabled=False),
    ]
