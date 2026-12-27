"""Antialiased, per-pixel-alpha panel renderer and high-resolution icon cache.

All coordinates are physical output pixels; only the outline and shapes are
supersampled. The icons are composited at 100% independent from the background.
"""
from __future__ import annotations
from functools import lru_cache, wraps
from collections import OrderedDict
from pathlib import Path
from io import BytesIO
import os, math
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageColor, ImageFilter
from . import native
from .system_shortcuts import icon_reference, system_icon
from .model import panel_layout, shape_radius, visual_layout, icon_area

AA = 4
LANCZOS = Image.Resampling.LANCZOS

# name, start, end, frame, hover, direction
PALETTES = [
    ('Bordeaux', '#4b2632', '#211827', '#a96e89', '#ce8ba7', 'diagonal'),
    ('Arctic', '#193d57', '#192637', '#75b9df', '#8adcf3', 'diagonal'),
    ('Obsidian', '#303744', '#11151f', '#72809a', '#9faed0', 'vertical'),
    ('Mint', '#194440', '#182d34', '#6bcbb8', '#95e3cd', 'diagonal'),
    ('Amber', '#4e3822', '#2a1e22', '#d2a160', '#f0ce99', 'horizontal'),
    ('Aurora', '#493064', '#123b50', '#a895e1', '#b5c6fd', 'diagonal'),
]


def rgb(color): return ImageColor.getrgb(color)


def scale_alpha(value): return round(max(0, min(100, value)) * 255 / 100)


def contrast(color):
    r,g,b = rgb(color)
    return '#111827' if (0.2126*r+0.7152*g+0.0722*b)>164 else '#ffffff'


MASK_CACHE_LIMIT=4*1024*1024
_MASK_CACHE=OrderedDict()
_mask_bytes=0

def mask_cache_info():
    return len(_MASK_CACHE),_mask_bytes

def clear_mask_cache():
    global _mask_bytes
    _MASK_CACHE.clear();_mask_bytes=0

def round_mask(w,h,r,inset=0):
    """Draw geometry at four times resolution, then filter to smooth subpixels."""
    global _mask_bytes
    key=(w,h,r,inset)
    found=_MASK_CACHE.get(key)
    if found is not None:
        _MASK_CACHE.move_to_end(key);return found
    m=Image.new('L',(w*AA,h*AA),0); d=ImageDraw.Draw(m)
    q=inset*AA
    if w*AA-1-q >= q and h*AA-1-q >= q:
        d.rounded_rectangle((q,q,w*AA-1-q,h*AA-1-q),radius=max(0,(r-inset)*AA),fill=255)
    result=m.resize((w,h),LANCZOS)
    size=w*h
    if size<=MASK_CACHE_LIMIT:
        while _MASK_CACHE and (_mask_bytes+size>MASK_CACHE_LIMIT or len(_MASK_CACHE)>=64):
            old,_=_MASK_CACHE.popitem(last=False);_mask_bytes-=old[0]*old[1]
        _MASK_CACHE[key]=result;_mask_bytes+=size
    return result


def gradient_rgb(w,h,start,end,direction, middle=None, midpoint=50, angle=45):
    """Two/three-stop gradient with a geometric angle projected on the surface."""
    start,end=rgb(start),rgb(end);mid=rgb(middle) if middle else None
    if start==end and (mid is None or mid==start):return Image.new('RGB',(w,h),start)
    stop=max(.05,min(.95,midpoint/100))
    def interpolate(t):
        t=max(0.,min(1.,t))
        if mid is not None:
            if t<=stop:a,b,f=start,mid,t/stop
            else:a,b,f=mid,end,(t-stop)/(1-stop)
        else:a,b,f=start,end,t
        return tuple(round(x+(y-x)*f) for x,y in zip(a,b))
    if direction=='horizontal':
        strip=Image.new('RGB',(w,1));strip.putdata([interpolate(x/max(1,w-1)) for x in range(w)]);return strip.resize((w,h))
    if direction=='vertical':
        strip=Image.new('RGB',(1,h));strip.putdata([interpolate(y/max(1,h-1)) for y in range(h)]);return strip.resize((w,h))
    if direction in ('diagonal','diagonal_reverse'):
        max_i=max(1,w+h-2);lut=[interpolate(i/max_i) for i in range(max_i+1)]
        # Pillow receives packed RGB instead of a large Python list of pixels.
        palette=[bytes(px) for px in lut]
        packed=b''.join(palette)
        if direction=='diagonal_reverse' and w>1:
            reversed_palette=b''.join(reversed(palette))
            return Image.frombytes('RGB',(w,h),b''.join(reversed_palette[(max_i-y-w+1)*3:(max_i-y+1)*3] for y in range(h)))
        return Image.frombytes('RGB',(w,h),b''.join(packed[y*3:(y+w)*3] for y in range(h)))
    theta=math.radians(angle%360);dx,dy=math.cos(theta),math.sin(theta)
    if abs(dx)<1e-10:dx=0.
    if abs(dy)<1e-10:dy=0.
    corners=(0.,dx*(w-1),dy*(h-1),dx*(w-1)+dy*(h-1));lo=min(corners);span=max(corners)-lo or 1.
    # 1024-entry RGB interpolation lookup keeps angular gradients inexpensive.
    lut=[bytes(interpolate(i/1024)) for i in range(1025)]
    # A row's temporary allocation is proportional to width, not area.
    result=Image.new('RGB',(w,h))
    for y in range(h):
        row=b''.join(lut[max(0,min(1024,round(((x*dx+y*dy-lo)/span)*1024)))] for x in range(w))
        result.paste(Image.frombytes('RGB',(w,1),row),(0,y))
    return result


def apply_mask(layer, mask, alpha=255):
    layer=layer.convert('RGBA')
    if alpha!=255: mask=mask.point(lambda n:round(n*alpha/255))
    layer.putalpha(mask);return layer


def background_layer(bar,w,h):
    radius=shape_radius(bar,w,h);mask=round_mask(w,h,radius)
    end=bar.background_end if bar.background_mode=='gradient' else bar.background
    fill=gradient_rgb(w,h,bar.background,end,bar.gradient_direction,bar.background_middle if bar.gradient_three and bar.background_mode=='gradient' else None,bar.gradient_midpoint,bar.gradient_angle)
    # Highlight is a colour modulation, not an extra opacity layer. The
    # entire background respects the requested alpha, even at 0% opacity.
    if bar.highlight:
        amount=bar.highlight/100
        decay=Image.new('L',(1,h));decay.putdata([round(255*amount*(1-y/max(1,h-1))**2) for y in range(h)])
        fill=Image.composite(Image.new('RGB',(w,h),'white'),fill,decay.resize((w,h)))
    image=apply_mask(fill,mask,scale_alpha(bar.opacity))
    if bar.border_width and bar.border_opacity:
        inside=round_mask(w,h,radius,bar.border_width)
        outline=ImageChops.subtract(mask,inside)
        image.alpha_composite(apply_mask(Image.new('RGB',(w,h),bar.border),outline,scale_alpha(bar.border_opacity)))
    return image


@lru_cache(maxsize=32)
def font(size,bold=False):
    winds=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
    possibilities=[winds/('segoeuib.ttf' if bold else 'segoeui.ttf'),winds/('arialbd.ttf' if bold else 'arial.ttf'),
                   Path('/usr/share/fonts/truetype/dejavu')/('DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf')]
    for path in possibilities:
        try:return ImageFont.truetype(str(path),size)
        except OSError:pass
    return ImageFont.load_default(size=size)


def fitted_icon(image,size):
    """Resize with aspect ratio and one high-quality filter; no integer zoom."""
    image=image.convert('RGBA')
    if image.width<=0 or image.height<=0:raise ValueError('empty icon')
    factor=size/max(image.width,image.height)
    dims=(max(1,round(image.width*factor)),max(1,round(image.height*factor)))
    return image.resize(dims,LANCZOS) if image.size!=dims else image.copy()


def _stamp(path):
    try:return os.stat(os.path.expandvars(path)).st_mtime_ns
    except OSError:return 0


def bounded_image_cache(max_bytes,max_entries):
    """LRU with both pixel-memory and item-count limits."""
    def decorate(fn):
        entries=OrderedDict();used=0
        @wraps(fn)
        def cached(*args):
            nonlocal used
            if args in entries:
                entries.move_to_end(args)
                return entries[args][0]
            value=fn(*args);size=value.width*value.height*4 if value is not None else 0
            if size<=max_bytes:
                while entries and (used+size>max_bytes or len(entries)>=max_entries):
                    _,(_,old_size)=entries.popitem(last=False);used-=old_size
                entries[args]=(value,size);used+=size
            return value
        def clear():
            nonlocal used
            entries.clear();used=0
        cached.cache_clear=clear
        cached.cache_usage=lambda:(len(entries),used)
        return cached
    return decorate


SOURCE_ICON_CACHE_LIMIT=8*1024*1024
SCALED_ICON_CACHE_LIMIT=6*1024*1024
FALLBACK_CACHE_LIMIT=3*1024*1024
SOURCE_ICON_MAX_EDGE=384


def bounded_source(image):
    if max(image.size)>SOURCE_ICON_MAX_EDGE:
        image.thumbnail((SOURCE_ICON_MAX_EDGE,SOURCE_ICON_MAX_EDGE),LANCZOS)
    return image


@bounded_image_cache(SOURCE_ICON_CACHE_LIMIT,192)
def _source_icon(target,custom,stamp):
    # Pillow reads the original PNG/WebP/JPG and largest ICO frame instead
    # of requesting a tiny icon and stretching it. It also keeps source alpha.
    path=os.path.expandvars(os.path.expanduser(custom or target))
    if custom and Path(path).suffix.lower() in ('.png','.gif','.webp','.jpg','.jpeg','.ico','.bmp'):
        try:
            with Image.open(path) as src:
                if src.format=='ICO' and hasattr(src,'ico'):
                    best=max(src.ico.sizes(),key=lambda z:z[0]*z[1]);return bounded_source(src.ico.getimage(best).convert('RGBA'))
                # Avoid loading unreasonable custom icon dimensions.
                if src.width*src.height > 32_000_000:return None
                return bounded_source(src.convert('RGBA'))
        except (OSError,ValueError,Image.DecompressionBombError):pass
    try:
        png=native.icon_png(target,custom,256)
        if png:
            with Image.open(BytesIO(png)) as src:
                image=src.convert('RGBA')
                # Some legacy entries in the jumbo list contain a small icon
                # surrounded by a large transparent canvas. Trim only that
                # transparent padding, never the source's opaque pixels.
                bounds=image.getchannel('A').getbbox()
                if bounds and max(bounds[2]-bounds[0],bounds[3]-bounds[1])<image.width*.70:
                    image=image.crop(bounds)
                return bounded_source(image)
    except (OSError,ValueError):pass
    return None


@bounded_image_cache(SCALED_ICON_CACHE_LIMIT,384)
def _scaled(target,custom,stamp,size):
    src=_source_icon(target,custom,stamp)
    return fitted_icon(src,size) if src is not None else None


def icon_for(item,size):
    custom=icon_reference(item)
    preset=system_icon(custom)
    if preset:
        # All uses of one system icon share the existing bounded caches.
        return _scaled('',preset.icon,0,size)
    return _scaled(item.target,custom,_stamp(custom or item.target),size)


def clear_icons():_source_icon.cache_clear();_scaled.cache_clear();fallback_tile.cache_clear()


@bounded_image_cache(FALLBACK_CACHE_LIMIT,384)
def fallback_tile(name,size,color):
    s=size*AA; tile=Image.new('RGBA',(s,s));d=ImageDraw.Draw(tile)
    base=rgb(color)
    lighter=tuple(round(0.75*x+0.25*255) for x in base)
    d.rounded_rectangle((0,0,s-1,s-1),radius=int(s*.26),fill=(*base,255),outline=(*lighter,255),width=max(AA,s//45))
    f=font(max(10,round(size*.35))*AA,True)
    d.text((s/2,s/2),name[:2].upper() or '+',font=f,fill=contrast(color),anchor='mm')
    return tile.resize((size,size),LANCZOS)


def group_tile(item,size,bar,icon_provider):
    """A compact folder preview made of up to four child icons."""
    if item.icon:
        own=icon_provider(item,size)
        if own is not None:return own
    tile=Image.new('RGBA',(size*AA,size*AA));d=ImageDraw.Draw(tile);s=size*AA
    base=tuple(round(c*.47) for c in rgb(bar.hover));outline=rgb(bar.border)
    d.rounded_rectangle((1,1,s-2,s-2),radius=max(6,round(s*.25)),fill=(*base,255),outline=(*outline,230),width=max(AA,s//45))
    if not item.children:
        q=s//4;d.rounded_rectangle((q,q,s-q,round(s*.72)),radius=max(3,s//20),fill=(*outline,255))
        d.rounded_rectangle((q,round(s*.22),round(s*.49),round(s*.40)),radius=max(3,s//24),fill=(*outline,255))
    tile=tile.resize((size,size),LANCZOS)
    mini=max(6,round(size*.34));positions=((.30,.30),(.70,.30),(.30,.70),(.70,.70))
    if len(item.children)==1:positions=((.5,.5),);mini=max(6,round(size*.62))
    for child,(px,py) in zip(item.children[:4],positions):
        icon=icon_provider(child,mini)
        if icon is None:icon=fallback_tile(child.name,mini,bar.hover)
        tile.alpha_composite(icon,(round(size*px-icon.width/2),round(size*py-icon.height/2)))
    return tile


def render_base(bar):
    ow,oh,left,top,w,h,_=visual_layout(bar)
    if ow*oh>12_000_000 or max(ow,oh)>24_000:raise ValueError('Панель слишком длинная; раздели ярлыки на несколько панелей.')
    base=Image.new('RGBA',(ow,oh));inner=round_mask(w,h,shape_radius(bar,w,h))
    if bar.shadow_enabled or bar.glow_enabled:
        silhouette=Image.new('L',(ow,oh));silhouette.paste(inner,(left,top));outside=ImageChops.invert(silhouette)
        if bar.shadow_enabled and bar.shadow_opacity:
            shadow=Image.new('L',(ow,oh));shadow.paste(inner,(left,top+bar.shadow_offset))
            shadow=ImageChops.multiply(shadow.filter(ImageFilter.GaussianBlur(bar.shadow_blur)),outside)
            base.alpha_composite(apply_mask(Image.new('RGB',(ow,oh),bar.shadow_color),shadow,scale_alpha(bar.shadow_opacity)))
        if bar.glow_enabled and bar.glow_opacity:
            glow=ImageChops.multiply(silhouette.filter(ImageFilter.GaussianBlur(bar.glow_radius)),outside)
            base.alpha_composite(apply_mask(Image.new('RGB',(ow,oh),bar.glow_color),glow,scale_alpha(bar.glow_opacity)))
    base.alpha_composite(background_layer(bar,w,h),(left,top))
    return base


def _detail_layer(bar,w,h,cells,hover_amounts):
    hi=Image.new('RGBA',(w*AA,h*AA));d=ImageDraw.Draw(hi)
    def rect(x1,y1,x2,y2,r,color):
        d.rounded_rectangle(tuple(round(v*AA) for v in (x1,y1,x2,y2)),radius=round(r*AA),fill=color)
    def dot(x,y,c):d.ellipse(((x-1.6)*AA,(y-1.6)*AA,(x+1.6)*AA,(y+1.6)*AA),fill=c)
    fg=rgb(contrast(bar.background));grip=(*fg,105 if bar.locked else 210);edge=max(bar.padding,bar.border_width+2)
    if bar.orientation=='horizontal':
        for off in (-6,0,6):dot(edge+5,h/2+off,grip)
    else:
        for off in (-6,0,6):dot(w/2+off,edge+5,grip)
    if bar.hover_opacity:
        for i,amount in hover_amounts.items():
            if 0<=i<len(cells) and amount>0 and bar.shortcuts[i].kind!='separator':
                x,y,cw,ch=cells[i];rect(x-2,y-2,x+cw+2,y+ch+2,10,(*rgb(bar.hover),scale_alpha(bar.hover_opacity*amount)))
    # Separators occupy less space than a full icon and have independent alpha.
    for i,(x,y,cw,ch) in enumerate(cells):
        if bar.shortcuts[i].kind!='separator':continue
        fill=(*rgb(bar.border),scale_alpha(bar.separator_opacity));th=1.6
        if bar.orientation=='vertical':rect(x+cw*.20,y+ch/2-th/2,x+cw*.80,y+ch/2+th/2,1,fill)
        else:rect(x+cw/2-th/2,y+ch*.18,x+cw/2+th/2,y+ch*.82,1,fill)
    if bar.labels:
        f=font(bar.label_font_size*AA)
        label_fg=rgb(bar.label_color) if bar.label_custom_color else fg
        for i,(x,y,cw,ch) in enumerate(cells):
            if bar.shortcuts[i].kind=='separator':continue
            name=bar.shortcuts[i].name
            while len(name)>1 and d.textlength(name,font=f)>(cw-4)*AA:name=name.rstrip('…')[:-1]+'…'
            d.text(((x+cw/2)*AA,(y+ch-max(8,(bar.label_font_size+8)/2))*AA),name,font=f,fill=(*label_fg,255),anchor='mm')
    if not cells:d.text(((w/2+5)*AA,h/2*AA),'+',font=font(24*AA,True),fill=(*fg,255),anchor='mm')
    return hi.resize((w,h),LANCZOS)


def render_panel(bar,hover_index=-1,icon_provider=icon_for,base=None,hover_amounts=None,reading=None):
    w,h,cells=panel_layout(bar);ow,oh,left,top,_,_,_=visual_layout(bar)
    if ow*oh>12_000_000 or max(ow,oh)>24_000:raise ValueError('Панель слишком длинная; раздели ярлыки на несколько панелей.')
    image=base.copy() if base is not None and base.size==(ow,oh) else render_base(bar)
    if bar.is_widget:
        from .widget_render import render_widget_layer
        chrome=render_widget_layer(bar,w,h,reading)
        if bar.shape!='square':chrome.putalpha(ImageChops.multiply(chrome.getchannel('A'),round_mask(w,h,shape_radius(bar,w,h))))
        image.alpha_composite(chrome,(left,top));return image
    amounts=hover_amounts if hover_amounts is not None else ({hover_index:1.} if hover_index>=0 else {})
    chrome=_detail_layer(bar,w,h,cells,amounts);area=icon_area(bar)
    for i,(x,y,cw,ch) in enumerate(cells):
        item=bar.shortcuts[i]
        if item.kind=='separator':continue
        amount=max(0.,min(1.,amounts.get(i,0.)))
        size=round(bar.icon_size*(1+bar.hover_scale/100*amount)) if bar.hover_animation else bar.icon_size
        icon=group_tile(item,size,bar,icon_provider) if item.kind=='group' else icon_provider(item,size)
        if icon is None:icon=fallback_tile(item.name,size,bar.hover)
        chrome.alpha_composite(icon,(round(x+(cw-icon.width)/2),round(y+(area-icon.height)/2)))
    if bar.shape!='square':chrome.putalpha(ImageChops.multiply(chrome.getchannel('A'),round_mask(w,h,shape_radius(bar,w,h))))
    image.alpha_composite(chrome,(left,top));return image


def checkerboard(w,h,step=12):
    im=Image.new('RGBA',(w,h),'#252d39');d=ImageDraw.Draw(im)
    for y in range(0,h,step):
        for x in range(0,w,step):
            if (x//step+y//step)%2:d.rectangle((x,y,x+step-1,y+step-1),fill='#344150')
    return im


def premultiplied_bgra(image):
    """Win32 ULW_ALPHA expects a *premultiplied* BGRA DIB, not ordinary RGBA."""
    r,g,b,a=image.convert('RGBa').split()
    return Image.merge('RGBA',(b,g,r,a)).tobytes()


def preview_panel(bar,width=650,height=116):
    """Show actual renderer over a checkerboard; cap sample shortcut count."""
    from copy import copy
    from .model import Shortcut
    sample=copy(bar)
    sample.shortcuts=list(bar.shortcuts[:5]) if bar.shortcuts else [Shortcut(name='Проводник',target='explorer.exe'),Shortcut(name='Блокнот',target='notepad.exe'),Shortcut(name='Параметры',target='ms-settings:')]
    if sample.orientation=='vertical':sample.shortcuts=sample.shortcuts[:3]
    if sample.is_widget:
        from .monitor import demo_reading
        im=render_panel(sample,reading=demo_reading(sample.widget_type))
    else:im=render_panel(sample,hover_index=1 if sample.hover_animation and len(sample.shortcuts)>1 else -1)
    im.thumbnail((max(1,width-28),max(1,height-18)),LANCZOS)
    board=checkerboard(width,height)
    board.alpha_composite(im,((width-im.width)//2,(height-im.height)//2))
    return board.convert('RGB')


def slider_image(width,height,fraction,focused=False,bg='#141a24',accent='#77e0d0'):
    """The actual slider surface used by the desktop Settings window."""
    w=max(35,int(width));h=max(28,int(height));q=3
    im=Image.new('RGB',(w*q,h*q),bg);d=ImageDraw.Draw(im)
    left,right,mid=11,w-12,h/2
    x=left+(right-left)*max(0,min(1,fraction))
    def box(a,b,c,e,r,fill,outline=None,stroke_width=1):
        d.rounded_rectangle(tuple(round(i*q) for i in (a,b,c,e)),radius=round(r*q),fill=fill,outline=outline,width=round(stroke_width*q))
    from .appearance import mix,ink
    box(left,mid-3,right,mid+3,3,mix(bg,'#a8b7c8',.22))
    if x>left:box(left,mid-3,max(left+3,x),mid+3,3,accent)
    if focused:box(x-11,mid-11,x+11,mid+11,11,mix(bg,accent,.38))
    box(x-7.5,mid-7.5,x+7.5,mid+7.5,8,mix(accent,'#ffffff',.72),accent,1)
    return im.resize((w,h),LANCZOS)
