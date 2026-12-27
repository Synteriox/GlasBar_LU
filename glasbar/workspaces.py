"""Named, independent snapshots of the complete desktop layout.

Appearance profiles remain global; a workspace stores complete Bar records,
including shortcuts, geometry, visibility, placement, and widget settings.
"""
from __future__ import annotations
from copy import deepcopy
from dataclasses import asdict, replace
import re
from .model import Bar, string, uid
from .profiles import clean_name, unique_name

MAX_WORKSPACES = 32


def parse_bars(rows):
    bars, seen = [], set()
    for row in rows:
        bar = Bar.from_dict(row)
        if bar is not None:
            if bar.id in seen:
                bar.id = uid()
            seen.add(bar.id)
            bars.append(bar)
    return bars


def normalize_workspaces(rows):
    if not isinstance(rows, list):
        return []
    result, seen = [], set()
    for row in rows[:MAX_WORKSPACES]:
        if not isinstance(row, dict):
            continue
        name = clean_name(row.get('name'))
        items = row.get('bars')
        ident = string(row.get('id'), max_len=64)
        # Reject malformed snapshots as a whole; never replace the live
        # configuration with a partially recovered layout.
        if not name or not isinstance(items, list):
            continue
        bars = parse_bars(items)
        if len(bars) != len(items):
            continue
        if not re.fullmatch(r'[0-9a-f]{32}', ident) or ident in seen:
            ident = uid()
        result.append({'id': ident, 'name': unique_name(name, result),
                       'bars': [asdict(b) for b in bars]})
        seen.add(ident)
    return result


def active_snapshot(config):
    """Return a detached collection with the active layout up to date."""
    rows = deepcopy(config.workspaces)
    for row in rows:
        if row['id'] == config.active_workspace_id:
            row['bars'] = [asdict(b) for b in config.bars]
            break
    return rows


def create_workspace(config, name):
    name = clean_name(name)
    if not name:
        raise ValueError('Укажи название рабочего пространства.')
    rows = active_snapshot(config)
    if len(rows) >= MAX_WORKSPACES:
        raise ValueError(f'Можно сохранить не более {MAX_WORKSPACES} рабочих пространств.')
    ident = uid()
    rows.append({'id': ident, 'name': unique_name(name, rows),
                 'bars': [asdict(b) for b in config.bars]})
    return replace(config, workspaces=rows, active_workspace_id=ident)


def activate_workspace(config, ident):
    rows = active_snapshot(config)
    if not ident or ident == config.active_workspace_id:
        # Keep the existing live objects when leaving a profile.
        return replace(config, workspaces=rows, active_workspace_id=ident)
    target = next((p for p in rows if p['id'] == ident), None)
    if target is None:
        raise ValueError('Рабочее пространство не найдено.')
    return replace(config, workspaces=rows, active_workspace_id=ident,
                   bars=parse_bars(target['bars']))


def rename_workspace(config, ident, name):
    name = clean_name(name)
    if not name:
        raise ValueError('Укажи название рабочего пространства.')
    rows = active_snapshot(config)
    target = next((p for p in rows if p['id'] == ident), None)
    if target is None:
        raise ValueError('Рабочее пространство не найдено.')
    target['name'] = unique_name(name, [p for p in rows if p['id'] != ident])
    return replace(config, workspaces=rows)


def delete_workspace(config, ident):
    rows = active_snapshot(config)
    if not any(p['id'] == ident for p in rows):
        raise ValueError('Рабочее пространство не найдено.')
    return replace(config, workspaces=[p for p in rows if p['id'] != ident],
                   active_workspace_id='' if config.active_workspace_id == ident else config.active_workspace_id)
