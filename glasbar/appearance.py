"""Global UI appearance preferences. Independent of panel styles/workspaces."""
from __future__ import annotations
from dataclasses import dataclass
import re

DEFAULT_THEME='graphite'
THEME_NAMES={
    'graphite':'Black Glass',
    'crimson':'Crimson Glass',
    'ocean':'Ocean Glass',
    'frost':'Frosted Glass',
    'violet':'Amethyst Glass',
}
# The window surfaces are deliberately opaque by default for maximum contrast.
# Translucency is an explicit choice and never applies to hotbars/widgets.
THEMES={
    'graphite':('#11141b','#1a1f29','#242b37','#83ddd1'),
    'crimson':('#141215','#201a20','#2e242c','#ff7779'),
    'ocean':('#101823','#192735','#243746','#81c9ff'),
    'frost':('#20252d','#2b323d','#394352','#b3def4'),
    'violet':('#171522','#241f32','#322841','#c2adff'),
}
_HEX=re.compile(r'^#[0-9a-fA-F]{6}$')

def normalize_preferences(theme,accent,opacity,blur):
    theme=theme if isinstance(theme,str) and theme in THEMES else DEFAULT_THEME
    accent=accent.lower() if isinstance(accent,str) and _HEX.fullmatch(accent) else ''
    try:opacity=max(75,min(100,int(opacity))) if not isinstance(opacity,bool) else 100
    except (ValueError,TypeError,OverflowError):opacity=100
    return theme,accent,opacity,blur if isinstance(blur,bool) else False

def mix(a,b,t):
    v=[round(int(a[i:i+2],16)*(1-t)+int(b[i:i+2],16)*t) for i in (1,3,5)]
    return '#'+''.join(f'{n:02x}' for n in v)

def luminance(color):
    channels=[int(color[i:i+2],16)/255 for i in (1,3,5)]
    linear=[x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4 for x in channels]
    return sum(a*b for a,b in zip(linear,(.2126,.7152,.0722)))

def contrast(a,b):
    hi,lo=sorted((luminance(a),luminance(b)),reverse=True)
    return (hi+.05)/(lo+.05)

def readable(color,background,target=4.5):
    if contrast(color,background)>=target:return color
    # All built-in surfaces are dark. Very dark custom accents must not
    # become invisible for text, focus indicators or primary buttons.
    for step in range(1,21):
        c=mix(color,'#ffffff',step/20)
        if contrast(c,background)>=target:return c
    return '#ffffff'

def ink(color):
    return max(('#101319','#ffffff'),key=lambda fg:contrast(fg,color))

@dataclass(frozen=True)
class Palette:
    bg: str
    surface: str
    input: str
    stripe: str
    border: str
    fg: str
    muted: str
    disabled: str
    accent: str
    accent_ink: str
    selected: str
    success: str
    danger: str
    hover: str
    pressed: str

def palette(theme=DEFAULT_THEME,accent=''):
    theme,accent,_,_=normalize_preferences(theme,accent,100,False)
    bg,surface,field,base=THEMES[theme]
    fg='#edf2fb';base=readable(accent or base,field)
    selected=mix(surface,base,.22)
    muted=readable('#a6b0c1',field)
    return Palette(bg,surface,field,mix(surface,field,.28),mix(field,fg,.16),fg,muted,
        '#8290a1',base,ink(base),selected,readable('#79dfb4',field),readable('#ff8c97',field),
        mix(field,fg,.055),mix(field,base,.15))
