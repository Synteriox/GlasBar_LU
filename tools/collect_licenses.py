"""Collect available notices from the exact build environment, not legal certification.

Run inside the build venv. Wheel RECORD and License-File metadata are used
only for local copying; do not download or execute package code here.
"""
from __future__ import annotations

import argparse
import importlib.metadata as metadata
import json
from pathlib import Path
import re
import shutil
import sys


LICENSE_PREFIXES = ('license', 'licence', 'copying', 'notice', 'copyright', 'authors')


def clean(value):
    return re.sub(r'[^A-Za-z0-9._-]+', '_', str(value)).strip(' ._') or 'unknown'


def collect_distribution(dist, target):
    name = dist.metadata.get('Name') or 'unknown'
    version = dist.version or 'unknown'
    folder = target / (clean(name) + '-' + clean(version))
    declared = [str(x).replace('\\', '/').lstrip('./') for x in (dist.metadata.get_all('License-File') or [])]
    result = {'name': name, 'version': version, 'files': [], 'missing_declared': []}
    expression = dist.metadata.get('License-Expression')
    if expression:
        result['license_expression'] = expression
    base = Path(dist.locate_file('')).resolve()
    covered = set()
    for entry in sorted(dist.files or (), key=str):
        relative = str(entry).replace('\\', '/')
        path = Path(dist.locate_file(entry)).resolve()
        matches = [d for d in declared if relative == d or relative.endswith('/'+d)]
        basename = path.name.lower()
        # Avoid extension/binary data that only happens to be named License*.
        named = basename.startswith(LICENSE_PREFIXES) and path.suffix.lower() not in {'.dll', '.pyd', '.exe', '.so', '.py', '.pyc', '.lib'}
        if not (matches or named):
            continue
        if not path.is_relative_to(base) or not path.is_file():
            continue
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / (f'{len(result["files"])+1:03d}-'+clean(path.name))
        shutil.copyfile(path, dest)
        result['files'].append(dest.relative_to(target).as_posix())
        covered.update(matches)
    result['missing_declared'] = sorted(set(declared)-covered)
    return result


def collect(target, distributions=None, base_prefix=None):
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)
    distributions = metadata.distributions() if distributions is None else distributions
    entries = [collect_distribution(dist, target) for dist in distributions]
    entries.sort(key=lambda entry: (entry['name'].lower(),entry['version']))
    base = Path(base_prefix or sys.base_prefix)
    runtime_candidates = [base / 'LICENSE.txt', base / 'LICENSE']
    tcl = base / 'tcl'
    if tcl.is_dir():
        runtime_candidates += sorted(tcl.rglob('license.terms'))
    runtime_files = []
    for path in runtime_candidates:
        if path.is_file():
            dest = target / 'python-tcl-tk' / (f'{len(runtime_files)+1:03d}-'+clean(path.parent.name)+'-'+clean(path.name))
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
            runtime_files.append(dest.relative_to(target).as_posix())
    report = {
        'note': 'Best-effort inventory only. Review upstream and embedded native component obligations before redistribution; missing files require manual review.',
        'packages': entries,
        'python_tcl_tk_files': runtime_files,
        'packages_needing_review': [e['name'] for e in entries if not e['files'] or e['missing_declared']],
    }
    (target/'INDEX.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    report = collect(args.destination)
    print('Third-party notice inventory: review THIRD_PARTY_LICENSES/INDEX.json before distribution.')
