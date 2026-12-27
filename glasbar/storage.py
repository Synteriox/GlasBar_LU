"""Transactional local configuration, recovery and no-op write avoidance."""
from __future__ import annotations
from dataclasses import dataclass
import json
import logging
from pathlib import Path
from .model import Config, UnsupportedSchema, atomic_bytes, config_payload, default_config, json_bytes, uid


@dataclass(frozen=True)
class LoadResult:
    config: Config
    first_run: bool = False
    blocked: bool = False
    notice: str = ''


def decode(raw):
    config=Config.from_dict(json.loads(raw.decode('utf-8-sig')))
    json_bytes(config_payload(config))  # reject isolated surrogates before Tk sees them
    return config


def read_optional(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


class ConfigStore:
    """Keep the previous valid commit, protecting files edited outside the app."""
    def __init__(self,path):
        self.path=Path(path)
        self.backup=self.path.with_name(self.path.stem+'.last-good.json')
        self.expected=None
        self.last_good=None
        self.blocked=False
        self.loaded=False

    def open(self):
        try:
            self.expected=read_optional(self.path)
        except OSError as exc:
            self.blocked=True;self.loaded=True
            return LoadResult(default_config(),blocked=True,notice=f'Не удалось прочитать конфигурацию: {exc}. Сохранение отключено.')
        self.loaded=True
        if self.expected is not None:
            try:
                config=decode(self.expected)
            except UnsupportedSchema:
                self.blocked=True
                return LoadResult(default_config(),blocked=True,notice='Конфигурация создана несовместимой версией. Исходный файл не изменён; сохранение отключено.')
            except (ValueError,TypeError,RecursionError):
                archive=self.path.with_name(f'{self.path.stem}.invalid-{uid()[:12]}.json')
                try:atomic_bytes(archive,self.expected)
                except OSError as exc:
                    self.blocked=True
                    return LoadResult(default_config(),blocked=True,notice=f'Повреждённую конфигурацию не удалось скопировать: {exc}. Сохранение отключено.')
                notice=f'Повреждённый файл сохранён: {archive.name}. '
            else:
                self.last_good=self.expected
                return LoadResult(config)
        else:
            notice=''
        try:
            previous=read_optional(self.backup)
            if previous is not None:
                config=decode(previous)
                self.last_good=previous
                return LoadResult(config,notice=notice+'Восстановлена последняя исправная конфигурация.')
        except (OSError,ValueError,TypeError,RecursionError):
            self.blocked=True
            return LoadResult(default_config(),blocked=True,notice=notice+'Резервная конфигурация недоступна. Сохранение отключено; можно экспортировать JSON.')
        if self.expected is None:return LoadResult(default_config(),first_run=True)
        return LoadResult(default_config(),notice=notice+'Исправной резервной копии нет. Создана стандартная раскладка.')

    def save(self,config):
        if not self.loaded or self.blocked:
            raise OSError('Сохранение отключено для защиты исходных данных.')
        try:payload=config_payload(config);raw=json_bytes(payload)
        except (ValueError,TypeError,RecursionError) as exc:raise OSError('Некорректные данные конфигурации') from exc
        current=read_optional(self.path)
        if current!=self.expected:
            raise OSError('config.json изменён вне приложения. Экспортируй текущую раскладку и перезапусти GlasBar LU.')
        if current==raw:
            if read_optional(self.backup) is None:
                atomic_bytes(self.backup,raw)
        else:
            if self.last_good is not None:atomic_bytes(self.backup,self.last_good)
            atomic_bytes(self.path,raw)
            if self.last_good is None:
                # The initial commit must succeed before a recoverable copy is made.
                try:atomic_bytes(self.backup,raw)
                except OSError:logging.warning('Initial configuration saved, backup creation failed',exc_info=True)
        self.expected=raw;self.last_good=raw
        config.workspaces=payload['workspaces']
