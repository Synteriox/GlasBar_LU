import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from glasbar.model import *
from glasbar.native import blend_icon, png_rgba
import struct, zlib


class ModelTests(unittest.TestCase):
    def test_roundtrip(self):
        c=default_config(); c.bars[0].x=-1900; c.bars[0].shortcuts[0].name='Проводник & test'; c.bars[0].opacity=81
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'app'/'config.json'; save_config(p,c); self.assertEqual(load_config(p),c)
            c.bars[0].name='Update'; save_config(p,c); self.assertEqual(load_config(p),c)
            self.assertEqual(list(p.parent.glob('*.tmp')),[])

    def test_atomic_failure_retains_original(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'config.json'; c=default_config();save_config(p,c); original=p.read_bytes()
            with patch('glasbar.model.os.replace',side_effect=OSError('failure')):
                c.bars[0].name='new'
                with self.assertRaises(OSError):save_config(p,c)
            self.assertEqual(p.read_bytes(),original); self.assertEqual(list(p.parent.glob('*.tmp')),[])

    def test_strict_schema(self):
        for data in ({},{'schema':2,'bars':[]},{'schema':1,'bars':None},[],''):
            with self.subTest(data=data),self.assertRaises(ValueError): Config.from_dict(data)

    def test_empty_config_valid(self):
        self.assertEqual(Config.from_dict({'schema':1,'bars':[]}).bars,[])

    def test_clamping_and_bad_color(self):
        b=Bar.from_dict({'opacity':999,'icon_size':-1,'padding':None,'radius':-100,'background':'red','shape':'bad','visible':'false','orientation':'bad','x':-2440})
        self.assertEqual((b.opacity,b.icon_size,b.padding,b.radius,b.background,b.shape,b.visible,b.orientation,b.x),(100,24,10,0,'#3e2730','rounded',True,'horizontal',-2440))

    def test_duplicate_ids(self):
        c=Config.from_dict({'schema':1,'bars':[{'id':'x','shortcuts':[{'id':'item','target':'a'},{'id':'item','target':'b'},{'target':''}]},{'id':'x'}]})
        self.assertNotEqual(c.bars[0].id,c.bars[1].id)
        self.assertEqual(len(c.bars[0].shortcuts),2); self.assertNotEqual(c.bars[0].shortcuts[0].id,c.bars[0].shortcuts[1].id)

    def test_layout(self):
        b=Bar(shortcuts=[Shortcut(target='a'),Shortcut(target='b')],icon_size=48,spacing=12,padding=10)
        w,h,cells=panel_layout(b); self.assertEqual((w,h),(140,68));self.assertEqual(cells,[(22,10,48,48),(82,10,48,48)])
        b.orientation='vertical'; w,h,cells=panel_layout(b); self.assertEqual((w,h),(68,140)); self.assertEqual(cells,[(10,22,48,48),(10,82,48,48)])
        b.labels=True; w,h,cells=panel_layout(b); self.assertEqual((w,h),(100,178)); self.assertEqual(cells[0],(10,22,80,67))

    def test_empty_panel_shape(self):
        b=Bar(); w,h,cells=panel_layout(b); self.assertEqual(cells,[])
        self.assertGreater(w,0); self.assertGreater(h,0)
        b.shape='pill';self.assertEqual(shape_radius(b,w,h),min(w,h)//2)
        b.shape='square';self.assertEqual(shape_radius(b,w,h),0)
        b.shape='rounded';b.radius=60;self.assertEqual(shape_radius(b,w,h),min(w,h)//2)

    def test_reorder(self):
        data=['a','b','c'];self.assertEqual(reorder(data,0,-1),0);self.assertEqual(data,['a','b','c'])
        self.assertEqual(reorder(data,1,1),2);self.assertEqual(data,['a','c','b'])
        self.assertEqual(reorder(data,2,1),2)

    def test_shortcut_names(self):
        self.assertEqual(shortcut_name(r'C:\Program Files\Test.exe'),'Test');self.assertEqual(shortcut_name('https://example.com/a'),'example.com')
        self.assertEqual(shortcut_name('C:\\Data\\'),'Data')

    def test_blending(self):
        # BGRX transparent, opaque red, 50%-opaque blue (premultiplied).
        black=bytes([0,0,0,0,0,0,255,0,128,0,0,0]);white=bytes([255,255,255,0,0,0,255,0,255,127,127,0])
        self.assertEqual(blend_icon(black,white),bytes([0,0,0,0,255,0,0,255,0,0,255,128]))

    def test_png_encoding(self):
        data=png_rgba(1,1,b'\x11\x22\x33\xff');self.assertTrue(data.startswith(b'\x89PNG\r\n\x1a\n'))
        pos=8; chunks={}
        while pos<len(data):
            n=struct.unpack('!I',data[pos:pos+4])[0];tag=data[pos+4:pos+8];payload=data[pos+8:pos+8+n]
            self.assertEqual(struct.unpack('!I',data[pos+8+n:pos+12+n])[0],zlib.crc32(tag+payload)&0xffffffff)
            chunks[tag]=payload;pos+=12+n
        self.assertEqual(zlib.decompress(chunks[b'IDAT']),b'\x00\x11\x22\x33\xff')


if __name__=='__main__':unittest.main()
