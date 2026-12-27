import tempfile,unittest
from pathlib import Path
from dataclasses import asdict
from PIL import Image,ImageDraw
from glasbar.model import Bar,Shortcut,Config,panel_layout
from glasbar.renderer import (background_layer,render_panel,gradient_rgb,round_mask,icon_for,fitted_icon,premultiplied_bgra,preview_panel,clear_icons,PALETTES,slider_image)


def opaque_icon(_item,size):return Image.new('RGBA',(size,size),(35,185,245,255))


class RendererTests(unittest.TestCase):
    def test_icon_opaque_independent_of_background(self):
        b=Bar(shape='square',background_mode='solid',opacity=100,border_width=0,highlight=0,shortcuts=[Shortcut(target='fake')])
        w,h,cells=panel_layout(b);x,y,cw,ch=cells[0];px=(x+cw//2,y+ch//2)
        opaque=render_panel(b,icon_provider=opaque_icon)
        b.opacity=0;transparent=render_panel(b,icon_provider=opaque_icon)
        self.assertEqual(opaque.getpixel(px),(35,185,245,255));self.assertEqual(transparent.getpixel(px),(35,185,245,255))
        self.assertEqual(transparent.getpixel((w-2,h-2))[3],0)
        self.assertEqual(opaque.getpixel((w-2,h-2))[3],255)

    def test_half_opacity_and_highlight(self):
        b=Bar(shape='square',opacity=40,border_width=0,highlight=40)
        w,h,_=panel_layout(b);im=background_layer(b,w,h)
        self.assertEqual(im.getchannel('A').getextrema(),(102,102))
        b.opacity=0;self.assertEqual(background_layer(b,w,h).getchannel('A').getextrema(),(0,0))

    def test_independent_border(self):
        b=Bar(shape='square',opacity=0,border_opacity=50,border_width=3,highlight=0)
        w,h,_=panel_layout(b);im=background_layer(b,w,h)
        self.assertGreater(im.getpixel((0,h//2))[3],100);self.assertEqual(im.getpixel((w//2,h//2))[3],0)
        b.border_opacity=0;self.assertEqual(background_layer(b,w,h).getchannel('A').getextrema(),(0,0))

    def test_antialiased_corner(self):
        mask=round_mask(100,50,16)
        self.assertEqual(mask.getpixel((0,0)),0);self.assertEqual(mask.getpixel((50,25)),255)
        self.assertGreater(sum(mask.histogram()[1:255]),0)

    def test_gradient_directions(self):
        s,e='#000000','#ffffff'
        for direction,p0,p1 in [('horizontal',(0,1),(4,1)),('vertical',(2,0),(2,3)),('diagonal',(0,0),(4,3)),('diagonal_reverse',(4,0),(0,3))]:
            with self.subTest(direction=direction):
                im=gradient_rgb(5,4,s,e,direction)
                self.assertEqual(im.getpixel(p0),(0,0,0));self.assertEqual(im.getpixel(p1),(255,255,255))

    def test_hover_does_not_change_background_opacity(self):
        b=Bar(shape='square',opacity=0,border_width=0,hover_opacity=40,shortcuts=[Shortcut(target='test')])
        w,h,cells=panel_layout(b);x,y,cw,ch=cells[0]
        normal=render_panel(b,icon_provider=opaque_icon);hover=render_panel(b,0,icon_provider=opaque_icon)
        self.assertEqual(normal.getpixel((x-2,y+ch//2))[3],0)
        self.assertGreater(hover.getpixel((x-2,y+ch//2))[3],0)
        self.assertEqual(hover.getpixel((x+cw//2,y+ch//2))[3],255)

    def test_premultiplied_bgra(self):
        im=Image.new('RGBA',(2,1));im.putdata([(200,100,50,128),(220,110,40,0)])
        self.assertEqual(premultiplied_bgra(im),bytes([25,50,100,128,0,0,0,0]))

    def test_size_preserves_aspect_ratio(self):
        im=Image.new('RGBA',(256,128),(100,180,120,255));result=fitted_icon(im,49)
        self.assertEqual(result.size,(49,24));self.assertEqual(result.getpixel((24,12))[3],255)

    def test_original_png_and_largest_ico(self):
        with tempfile.TemporaryDirectory() as d:
            img=Image.new('RGBA',(256,256),(20,105,230,255));draw=ImageDraw.Draw(img);draw.ellipse((18,18,238,238),fill=(255,120,0,230))
            for ext in ('.png','.ico'):
                p=Path(d)/('custom'+ext)
                if ext=='.ico':img.save(p,sizes=[(16,16),(32,32),(128,128),(256,256)])
                else:img.save(p)
                s=Shortcut(target='x.exe',icon=str(p));result=icon_for(s,93)
                self.assertEqual(result.size,(93,93));self.assertGreater(result.getpixel((46,46))[0],220)
            clear_icons()

    def test_v1_compatibility_and_roundtrip(self):
        old={'schema':1,'bars':[{'id':'bar','background':'#aa1234','opacity':60,'shortcuts':[{'id':'one','name':'Editor','target':'a.exe'}]}]}
        parsed=Config.from_dict(old);b=parsed.bars[0]
        self.assertEqual((b.background,b.background_mode,b.opacity,b.shortcuts[0].target),('#aa1234','solid',60,'a.exe'))
        b.background_mode='gradient';b.background_end='#13579b';b.opacity=0;b.border_opacity=0;b.icon_size=112
        b.gradient_direction='diagonal_reverse';self.assertEqual(Config.from_dict(asdict(parsed)),parsed)

    def test_modern_slider(self):
        a=slider_image(220,30,0);b=slider_image(220,30,1);c=slider_image(220,30,.5,True)
        self.assertEqual(a.size,(220,30));self.assertNotEqual(a.tobytes(),b.tobytes());self.assertNotEqual(b.tobytes(),c.tobytes())
        self.assertEqual(a.getpixel((11,15)),b.getpixel((208,15)))

    def test_shapes_orientations_and_sizes(self):
        for shape in ('rounded','square','pill'):
            for orientation in ('horizontal','vertical'):
                for size in (24,128):
                    for opacity in (0,100):
                        b=Bar(shape=shape,orientation=orientation,icon_size=size,opacity=opacity,labels=True,padding=4,shortcuts=[Shortcut(name='Проводник / terminal',target='first'),Shortcut(name='Настройки',target='second')])
                        with self.subTest(shape=shape,orientation=orientation,size=size,opacity=opacity):
                            image=render_panel(b,1,icon_provider=opaque_icon)
                            self.assertEqual(image.size,panel_layout(b)[:2]);self.assertEqual(image.mode,'RGBA')

    def test_preset_palettes_and_preview(self):
        for name,c1,c2,border,hover,dir in PALETTES:
            b=Bar(background=c1,background_end=c2,border=border,hover=hover,gradient_direction=dir,opacity=20)
            with self.subTest(palette=name):self.assertEqual(preview_panel(b,450,110).size,(450,110))


if __name__=='__main__':unittest.main()
