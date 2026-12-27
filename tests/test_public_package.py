"""Checks for source distribution and bundled legal notices."""
from email.message import Message
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from types import SimpleNamespace
from tools.collect_licenses import collect
from tools import build_windows as build


class PublicPackageTests(TestCase):
    def test_notice_inventory_uses_local_files_and_reports_missing(self):
        with TemporaryDirectory() as td:
            base=Path(td);site=base/'site';site.mkdir();info=site/'demo.dist-info';info.mkdir()
            (info/'LICENSE.txt').write_text('test license',encoding='utf-8')
            (info/'METADATA').write_text('not a license',encoding='utf-8')
            (base/'LICENSE.txt').write_text('Python sample license',encoding='utf-8')
            m=Message();m['Name']='demo';m['License-File']='LICENSE.txt';m['License-File']='COPYING.vendor'
            dist=SimpleNamespace(metadata=m,version='1',files=[Path('demo.dist-info/LICENSE.txt'),Path('demo.dist-info/METADATA')],locate_file=lambda p:site/p)
            out=base/'collected';report=collect(out,[dist],base)
            self.assertEqual(report['packages_needing_review'],['demo'])
            self.assertEqual(report['packages'][0]['missing_declared'],['COPYING.vendor'])
            self.assertEqual(len(report['packages'][0]['files']),1)
            self.assertEqual((out/report['packages'][0]['files'][0]).read_text(),'test license')
            self.assertEqual(len(report['python_tcl_tk_files']),1)
            self.assertEqual(json.loads((out/'INDEX.json').read_text()),report)

    def test_installer_contains_both_localized_notices_and_installs_licenses(self):
        root=build.ROOT;script=(root/'installer/GlasBar_LU.iss').read_text(encoding='utf-8')
        license=(root/'LICENSE').read_text(encoding='utf-8')
        for lang in ('ru','en'):
            notice=(root/f'installer/License_{lang}.txt').read_text(encoding='utf-8-sig')
            self.assertIn(license,notice)
            self.assertIn('https://github.com/Synteriox/GlasBar_LU',notice)
            self.assertIn(f'LicenseFile: "License_{lang}.txt"',script)
        for name in build.PUBLIC_DOCS:
            self.assertTrue((root/name).is_file());self.assertIn('\\'+name+'"',script)
        self.assertIn('THIRD_PARTY_LICENSES\\*',script)

    def test_readmes_link_to_each_other_and_repository(self):
        for name,other in (('README.md','README.ru.md'),('README.ru.md','README.md')):
            content=(build.ROOT/name).read_text(encoding='utf-8')
            self.assertIn('('+other+')',content)
            self.assertIn('https://github.com/Synteriox/GlasBar_LU',content)
            self.assertIn('(LICENSE)',content)
            self.assertIn('(DISCLAIMER.md)',content)

    def test_weather_source_link_opens_only_on_explicit_menu_action(self):
        import tkinter as tk
        from unittest.mock import Mock
        from glasbar.model import new_widget
        from glasbar.ui import Panel
        try:root=tk.Tk()
        except tk.TclError:self.skipTest('No test display')
        self.addCleanup(root.destroy);root.withdraw()
        captured=[]
        panel=SimpleNamespace(resize_session=None,leave=Mock(),index=lambda *_:-1,bar=new_widget('weather'),win=root,
                              app=Mock(),launch_item=Mock(),open_popup=lambda menu,*_:captured.append(menu))
        Panel.menu(panel,SimpleNamespace(x=1,y=1,x_root=1,y_root=1))
        panel.launch_item.assert_not_called();menu=captured[0]
        for i in range(menu.index('end')+1):
            if menu.type(i)=='command' and 'Open-Meteo.com' in menu.entrycget(i,'label'):
                menu.invoke(i);break
        else:self.fail('Weather data attribution menu command is missing')
        panel.launch_item.assert_called_once()
        self.assertEqual(panel.launch_item.call_args.args[0].target,'https://open-meteo.com/')
