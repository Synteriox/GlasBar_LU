import copy,unittest
from dataclasses import asdict
from PIL import Image
from glasbar.model import Bar,Shortcut,Config,panel_layout,visual_layout,group_selected,ungroup,count_shortcuts,regenerate_ids
from glasbar.desktop import Rect,snap_position,dock_position,nearest_edge,reveal_rect,AutoHideState
from glasbar.renderer import render_panel,group_tile
from glasbar import native

class DesktopTests(unittest.TestCase):
    def test_snap_screen_and_corner_orientation(self):
        work=(0,0,1000,700)
        self.assertEqual(snap_position(Rect(7,350,100,60),work,[],14),(0,350,'left'))
        self.assertEqual(snap_position(Rect(895,631,100,60),work,[],14,orientation='horizontal'),(900,640,'bottom'))
        self.assertEqual(snap_position(Rect(895,631,100,60),work,[],14,orientation='vertical'),(900,640,'right'))
    def test_snap_negative_monitor(self):
        work=(-1920,-100,0,960)
        self.assertEqual(snap_position(Rect(-1913,300,120,50),work,[],12),(-1920,300,'left'))
        self.assertEqual(dock_position(Rect(-800,325,120,50),work,'bottom'),(-800,910))
    def test_magnetic_align_adjacent(self):
        q=Rect(200,100,120,60);work=(0,0,1000,800)
        self.assertEqual(snap_position(Rect(333,104,90,60),work,[q],12,True,True,8),(328,100,'none'))
        self.assertEqual(snap_position(Rect(333,104,90,60),work,[q],12,True,False,8),(333,104,'none'))
        # Far-away bars don't influence horizontal snapping.
        self.assertEqual(snap_position(Rect(333,630,90,60),work,[q],12,True,True,8),(333,630,'none'))
    def test_snap_disabled_clamp_has_no_dock(self):
        self.assertEqual(snap_position(Rect(-50,25,100,50),(0,0,1000,800),[],14,False,False),(0,25,'none'))
    def test_nearest_edge_and_clamped_dock(self):
        self.assertEqual(nearest_edge(Rect(410,610,100,60),(0,0,1000,700)),'bottom')
        self.assertEqual(dock_position(Rect(950,300,120,60),(0,0,1000,700),'top'),(880,0))
    def test_reveal_handle_on_work_boundary(self):
        work=(-500,-100,0,500);rect=Rect(-350,430,200,70)
        r=reveal_rect(rect,work,'bottom',6);self.assertEqual((r.w,r.h,r.bottom),(130,6,500));self.assertTrue(r.contains(r.x,r.y))
        for edge in ('left','right','top','bottom'):
            with self.subTest(edge=edge):
                handle=reveal_rect(Rect(-550,490,450,180),work,edge,10)
                self.assertGreaterEqual(handle.x,work[0]);self.assertGreaterEqual(handle.y,work[1]);self.assertLessEqual(handle.right,work[2]);self.assertLessEqual(handle.bottom,work[3])
        self.assertIsNone(reveal_rect(rect,work,'none'))
    def test_auto_hide_show_delay_and_block(self):
        a=AutoHideState();a.reset(1.)
        self.assertIsNone(a.tick(1.4,False,True,False,900));self.assertIsNone(a.tick(1.8,True,True,False,900))
        self.assertIsNone(a.tick(2.4,False,True,False,900));self.assertEqual(a.tick(2.8,False,True,False,900),'hide');self.assertTrue(a.hidden)
        self.assertIsNone(a.tick(3.,False,True,False,900));self.assertEqual(a.tick(3.1,False,True,False,900,True),'show');self.assertFalse(a.hidden)
        self.assertIsNone(a.tick(4.5,False,True,True,900));self.assertEqual(a.tick(5.5,False,True,False,900),'hide')
        self.assertEqual(a.tick(5.6,False,False,False,900),'show');self.assertFalse(a.hidden)
    def test_group_order_and_ungroup(self):
        a,b,c=(Shortcut(name=x,target=x) for x in ('a','b','c'));items=[a,b,c]
        g=group_selected(items,[2,0],'Tools');self.assertEqual([x.kind for x in items],['group','shortcut']);self.assertEqual([x.target for x in g.children],['a','c']);self.assertEqual(count_shortcuts(items),3)
        ungroup(items,0);self.assertEqual([x.target for x in items],['a','c','b'])
    def test_invalid_group_keeps_list(self):
        items=[Shortcut(target='a'),Shortcut(kind='separator',name='separator')];old=list(items)
        with self.assertRaises(ValueError):group_selected(items,[0,1],'group')
        self.assertEqual(items,old)
    def test_group_serialization_and_nested_rejection(self):
        rows=[{'kind':'group','name':'Tools','children':[{'target':'a','id':'dup'},{'target':'b','id':'dup'},{'kind':'group','name':'nested','children':[{'target':'lost'}]}]}, {'kind':'separator','name':'sep'}, {'target':'test.exe','name':'Exec'}]
        cfg=Config.from_dict({'schema':1,'bars':[{'shortcuts':rows,'dock_edge':'right','auto_hide':True,'snap_distance':999}]});b=cfg.bars[0]
        self.assertEqual([i.kind for i in b.shortcuts],['group','separator','shortcut']);self.assertEqual(len(b.shortcuts[0].children),2);self.assertNotEqual(b.shortcuts[0].children[0].id,b.shortcuts[0].children[1].id)
        self.assertEqual((b.dock_edge,b.auto_hide,b.snap_distance),('right',True,40));self.assertEqual(Config.from_dict(asdict(cfg)),cfg)
    def test_empty_group_and_duplicate_ids(self):
        g=Shortcut(kind='group',children=[Shortcut(target='a')]);clone=copy.deepcopy(g);regenerate_ids(clone)
        self.assertNotEqual(g.id,clone.id);self.assertNotEqual(g.children[0].id,clone.children[0].id)
        self.assertEqual(Shortcut.from_dict({'kind':'group','name':'Empty'}).children,[])
    def test_separator_compact_axes(self):
        b=Bar(icon_size=48,spacing=8,padding=10,separator_size=6,shortcuts=[Shortcut(target='a'),Shortcut(kind='separator'),Shortcut(target='b')])
        w,h,c=panel_layout(b);self.assertEqual((c[1][2],c[1][3]),(6,48));self.assertEqual(c[2][0]-c[1][0],14)
        b.orientation='vertical';w,h,c=panel_layout(b);self.assertEqual((c[1][2],c[1][3]),(48,6));self.assertEqual(c[2][1]-c[1][1],14)
    def test_render_group_separator(self):
        g=Shortcut(name='Group',kind='group',children=[Shortcut(target='1'),Shortcut(target='2')]);b=Bar(shape='square',opacity=0,border_width=0,separator_opacity=100,shortcuts=[Shortcut(target='a'),Shortcut(kind='separator'),g]);calls=[]
        def icon(item,size):calls.append((item.target,size));return Image.new('RGBA',(size,size),'#00ddbb')
        im=render_panel(b,icon_provider=icon);w,h,c=panel_layout(b);self.assertEqual(im.size,(w,h));self.assertEqual([x[0] for x in calls],['a','1','2']);self.assertLess(calls[1][1],48)
        x,y,cw,ch=c[1];self.assertGreater(im.getpixel((x+cw//2,y+ch//2))[3],0)
        self.assertEqual(group_tile(Shortcut(kind='group'),48,b,icon).size,(48,48))
    def test_old_plain_shortcut_migration(self):
        b=Config.from_dict({'schema':1,'bars':[{'id':'bar','x':-100,'y':77,'shortcuts':[{'name':'one','target':'a.exe'}]}]}).bars[0]
        self.assertEqual((b.x,b.y,b.dock_edge,b.auto_hide,b.shortcuts[0].kind),(-100,77,'none',False,'shortcut'))
    @unittest.skipIf(native.IS_WINDOWS,'No real HWND in this test')
    def test_tray_safe_non_windows(self):
        t=native.TrayController(None);self.assertFalse(t.available);self.assertEqual(t.popup([]),0);self.assertFalse(t.add());t.close()

if __name__=='__main__':unittest.main()
