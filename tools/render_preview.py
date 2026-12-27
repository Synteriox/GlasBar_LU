"""Generate the renderer proof image without Windows or its shell icons."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image,ImageDraw
from glasbar.model import Bar,Shortcut,panel_layout,visual_layout
from glasbar.desktop import Rect,reveal_rect
from glasbar.renderer import render_panel,gradient_rgb,fitted_icon,font,checkerboard,PALETTES,LANCZOS,slider_image

# Original synthetic high-resolution icons for deterministic preview/testing;
# Windows obtains real application icons from the shell at runtime.
def icon_provider(item,size):
    n=int(item.target);im=Image.new('RGBA',(256,256));d=ImageDraw.Draw(im)
    if n==0:
        d.rounded_rectangle((14,55,242,223),radius=30,fill='#cc8c39');d.rounded_rectangle((17,37,120,87),radius=14,fill='#efb854');d.rounded_rectangle((14,72,242,223),radius=24,fill='#f6cc78');d.rounded_rectangle((29,86,227,111),radius=9,fill='#ffe3a8')
    elif n==1:
        d.rounded_rectangle((12,20,244,236),radius=45,fill='#263952',outline='#7cb5de',width=7);d.line((50,85,90,128,50,171),fill='#b2ffdd',width=17,joint='curve');d.rounded_rectangle((110,163,187,178),radius=7,fill='#b2ffdd')
    elif n==2:
        d.ellipse((9,9,247,247),fill='#4599ca');d.ellipse((32,32,224,224),outline='#aeeaff',width=16);d.ellipse((79,32,177,224),outline='#aeeaff',width=13);d.line((36,128,220,128),fill='#aeeaff',width=14)
    elif n==3:
        d.rounded_rectangle((18,10,238,246),radius=35,fill='#6758b6');d.rounded_rectangle((44,40,212,80),radius=9,fill='#cbd3ff');
        for yy in (103,160):
            for xx in (45,99,153):d.rounded_rectangle((xx,yy,xx+40,yy+40),radius=10,fill='#c0b9f4')
    else:
        d.rounded_rectangle((12,12,244,244),radius=52,fill='#237f79');d.ellipse((64,64,192,192),outline='#b9ffeb',width=25);d.ellipse((111,111,145,145),fill='#b9ffeb')
    return fitted_icon(im,size)


def main():
    from glasbar.model import new_widget
    from glasbar.monitor import demo_reading
    bg=gradient_rgb(1000,690,'#101623','#24334b','custom','#20394a',42,27).convert('RGBA')
    d=ImageDraw.Draw(bg)
    d.text((30,20),'GlasBar LU 1.1.0 RC1',font=font(30,True),fill='#eef4ff')
    d.text((30,60),'Новые виджеты • демонстрационные показания',font=font(16),fill='#a4b9ce')
    def panel(x,y,b):
        im=render_panel(b,reading=demo_reading(b.widget_type))
        _,_,l,t,_,_,_=visual_layout(b)
        bg.alpha_composite(im,(x-l,y-t))
    for col,(w,h,x) in enumerate(((260,150,30),(360,204,330))):
        for row,kind in enumerate(('weather','processes')):
            b=new_widget(kind);b.widget_width=w;b.widget_height=h;b.locked=False
            if kind=='weather':b.weather_city='Франкфурт-на-Майне, Германия'
            if row and col:b.process_sort='ram'
            panel(x,105+row*225,b)
    b=new_widget('gpu');b.widget_width=260;b.widget_height=150
    panel(720,105,b)
    d=ImageDraw.Draw(bg)
    d.text((30,650),'GPU: DXGI / WDDM + NVIDIA NVML • процессы: CPU / RAM • погода: Open-Meteo',font=font(14),fill='#a4b9ce')
    path=Path(__file__).resolve().parents[1]/'VISUAL_PREVIEW.png';bg.convert('RGB').save(path,optimize=True);print(path)
if __name__=='__main__':main()
