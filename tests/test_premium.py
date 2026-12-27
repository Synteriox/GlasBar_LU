import copy,unittest
from dataclasses import asdict
from PIL import Image
from glasbar.model import Bar,Shortcut,Config,panel_layout,visual_layout,icon_area
from glasbar.renderer import gradient_rgb,render_panel,render_base
from glasbar.animation import HoverTransition,ease
from glasbar.ui import Panel
from glasbar import native

class PremiumVisuals(unittest.TestCase):
    def test_three_color_stop_exact(self):
        g=gradient_rgb(101,3,'#000000','#ffffff','horizontal','#ff0000',37)
        self.assertEqual(g.getpixel((0,1)),(0,0,0));self.assertEqual(g.getpixel((37,1)),(255,0,0));self.assertEqual(g.getpixel((100,1)),(255,255,255))
    def test_custom_angular_directions(self):
        for angle,a,b in [(0,(0,3),(10,3)),(90,(5,0),(5,8)),(180,(10,3),(0,3)),(270,(5,8),(5,0)),(45,(0,0),(10,8))]:
            with self.subTest(angle=angle):
                g=gradient_rgb(11,9,'#001122','#eeddcc','custom',angle=angle)
                self.assertEqual(g.getpixel(a),(0,17,34));self.assertEqual(g.getpixel(b),(238,221,204))
    def test_effect_margins_and_logical_coords(self):
        b=Bar(shadow_enabled=True,glow_enabled=True,shadow_blur=8,shadow_offset=7,glow_radius=6,shortcuts=[Shortcut(target='x')])
        w,h,cells=panel_layout(b);ow,oh,l,t,iw,ih,shifted=visual_layout(b)
        self.assertEqual((iw,ih),(w,h));self.assertGreater(ow,w);self.assertGreater(oh,h)
        self.assertEqual(shifted[0],(cells[0][0]+l,cells[0][1]+t,*cells[0][2:]));self.assertGreater(oh-h-t,t)
        b.shadow_enabled=b.glow_enabled=False;self.assertEqual(visual_layout(b)[:6],(w,h,0,0,w,h))
    def test_glow_and_shadow_outside_not_inside(self):
        b=Bar(shape='square',opacity=0,border_width=0,shadow_enabled=True,shadow_opacity=80,shadow_blur=8,shadow_offset=6,glow_enabled=True,glow_opacity=85,glow_radius=8)
        ow,oh,l,t,w,h,_=visual_layout(b);im=render_base(b);self.assertEqual(im.size,(ow,oh))
        # Scene behind fill remains exactly transparent, even with both effects.
        self.assertEqual(im.getpixel((l+w//2,t+h//2))[3],0)
        self.assertGreater(im.getpixel((l-3,t+h//2))[3],0)
        self.assertGreater(im.getpixel((l+w//2,t+h+3))[3],0)
        self.assertLessEqual(im.getpixel((0,0))[3],1)
    def test_effects_keep_opaque_icon(self):
        b=Bar(shape='square',opacity=0,border_width=0,shadow_enabled=True,glow_enabled=True,shortcuts=[Shortcut(target='x')])
        _,_,_,_,_,_,cells=visual_layout(b);x,y,cw,ch=cells[0]
        im=render_panel(b,icon_provider=lambda _,s:Image.new('RGBA',(s,s),(26,210,130,255)))
        self.assertEqual(im.getpixel((x+cw//2,y+ch//2)),(26,210,130,255))
    def test_zoom_reserved_geometry_and_icon_sizes(self):
        b=Bar(icon_size=48,hover_animation=True,hover_scale=25,shortcuts=[Shortcut(target='a'),Shortcut(target='b')])
        self.assertEqual(icon_area(b),60);sizes=[]
        def provider(_,size):sizes.append(size);return Image.new('RGBA',(size,size),'white')
        a=render_panel(b,icon_provider=provider,hover_amounts={0:0.5,1:1.0});self.assertEqual(sizes,[54,60]);sizes.clear()
        c=render_panel(b,icon_provider=provider,hover_amounts={});self.assertEqual(sizes,[48,48]);self.assertEqual(a.size,c.size)
    def test_transition_interrupted_and_stops(self):
        t=HoverTransition();t.retarget(1,5.0,200);v,active=t.values(5.1);self.assertAlmostEqual(v[1],0.5);self.assertTrue(active)
        t.retarget(2,5.1,200);v,active=t.values(5.2);self.assertAlmostEqual(v[1],.25);self.assertAlmostEqual(v[2],.5)
        v,active=t.values(5.31);self.assertEqual(v,{2:1.});self.assertFalse(active)
        t.retarget(-1,5.31,200);self.assertEqual(t.values(5.52),({},False));self.assertEqual(ease(-1),0);self.assertEqual(ease(2),1)
    def test_v02_migration_and_full_roundtrip(self):
        old={'schema':1,'bars':[{'id':'p','background_mode':'gradient','gradient_direction':'diagonal','background':'#123456','opacity':65,'shortcuts':[{'id':'a','target':'a.exe'}]}]}
        parsed=Config.from_dict(old);b=parsed.bars[0];self.assertEqual((b.background,b.gradient_direction,b.opacity),('#123456','diagonal',65));self.assertFalse(b.shadow_enabled or b.glow_enabled or b.hover_animation or b.gradient_three or b.native_blur)
        b.gradient_three=b.shadow_enabled=b.glow_enabled=b.hover_animation=True;b.gradient_direction='custom';b.gradient_angle=219;b.gradient_midpoint=65;b.glow_color='#ffeedd';b.hover_duration=240
        self.assertEqual(Config.from_dict(asdict(parsed)),parsed)
    def test_preview_does_not_mutate_saved_appearance(self):
        p=Panel.__new__(Panel);p.bar=Bar(locked=True,topmost=False,x=45,y=33);p._draft=None;p.press=None;p.resize_session=None
        def refresh(draft=None):p._draft=draft
        p.refresh=refresh
        draft=copy.copy(p.bar);draft.opacity=15;draft.shadow_enabled=True;draft.locked=False;draft.topmost=True
        p.preview(draft);self.assertEqual(p.bar.opacity,84);self.assertFalse(p.bar.shadow_enabled);self.assertEqual(p.display_bar.opacity,15);self.assertTrue(p.display_bar.locked);self.assertFalse(p.display_bar.topmost)
        p.restore_preview();self.assertIs(p.display_bar,p.bar)
    @unittest.skipIf(native.IS_WINDOWS,'No real HWND in this test')
    def test_native_blur_nonwindows_safe(self):self.assertFalse(native.request_native_blur(None,True))

if __name__=='__main__':unittest.main()
