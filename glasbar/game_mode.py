"""Small runtime state machine; no process scans, hooks or extra threads."""
from dataclasses import dataclass

MODES = {'off':'Выключен','auto':'Автоматически','manual':'Пауза вручную'}

@dataclass
class GameMode:
    mode: str = 'auto'
    active: bool = False
    last_match: float | None = None
    grace: float = 3.0

    def choose(self, mode):
        if mode not in MODES:raise ValueError('Неизвестный режим')
        self.mode=mode
        self.last_match=None

    def update(self, now, fullscreen=False):
        if self.mode=='manual':desired=True
        elif self.mode=='off':desired=False
        else:
            if fullscreen:self.last_match=now
            desired=self.last_match is not None and now-self.last_match<self.grace
        changed=desired!=self.active
        self.active=desired
        return changed
