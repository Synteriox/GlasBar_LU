"""Shared process samples, CPU deltas and conservative process termination."""
from __future__ import annotations
import math
import os

def memory_label(value):
    if value is None:return '—'
    return f'{value/2**30:.2f} ГиБ' if value>=2**30 else f'{value/2**20:.1f} МиБ'

def rank_processes(rows,metric='cpu',limit=None):
    key='rss' if metric=='ram' else 'cpu'
    ordered=sorted(rows,key=lambda r:(r.get(key) is None,-(r.get(key) or 0),r['name'].casefold(),r['pid']))
    return ordered if limit is None else ordered[:limit]

class ProcessCollector:
    def __init__(self,source):
        self.source=source;self.previous={};self.last=None;self.cached=None
    def reset(self):
        self.previous.clear();self.last=None;self.cached=None
    def read(self,now):
        if self.last is not None and 0<=now-self.last<1.8:return self.cached
        cores=max(1,self.source.cpu_count() or 1)
        rows=[];baseline={}
        # psutil may cache Process instances even after PID reuse. Clear cache
        # on supported versions, and always use fresh creation time.
        iterator=self.source.process_iter
        clear=getattr(iterator,'cache_clear',None)
        if clear:clear()
        for proc in iterator(attrs=['pid','name','create_time','cpu_times','memory_info'],ad_value=None):
            try:
                info=proc.info;pid=int(info['pid'])
                if pid<=0:continue
                created=info.get('create_time')
                ident=(pid,created)
                times=info.get('cpu_times');cpu=None
                if times is not None and created is not None:
                    total=float(times.user)+float(times.system)
                    if math.isfinite(total) and total>=0:
                        old=self.previous.get(ident)
                        baseline[ident]=total
                        if old is not None and self.last is not None and 0<now-self.last<=10 and total>=old:
                            cpu=min(100.,(total-old)/(now-self.last)*100/cores)
                memory=info.get('memory_info')
                rss=max(0,int(memory.rss)) if memory is not None else None
                name=str(info.get('name') or f'PID {pid}')[:260]
                rows.append(dict(pid=pid,created=created,name=name,cpu=cpu,rss=rss))
            except (ValueError,TypeError,AttributeError,OverflowError,OSError):continue
        self.previous=baseline;self.last=now
        self.cached=dict(rows=tuple(rows),primed=any(r['cpu'] is not None for r in rows),sample_time=now)
        return self.cached

PROTECTED=frozenset(('system','registry','idle','smss.exe','csrss.exe','wininit.exe','winlogon.exe','services.exe',
    'lsass.exe','lsaiso.exe','svchost.exe','dwm.exe','explorer.exe','fontdrvhost.exe','taskhostw.exe','sihost.exe',
    'winlogon','systemd','init','kernel_task','glasbar_lu.exe'))

def terminate_process(source,row):
    """No privilege elevation, no system process, no process tree; identity checked before action."""
    pid=row['pid'];created=row.get('created')
    if pid<=4 or created is None:raise ValueError('Этот процесс защищён или его идентификатор недоступен.')
    me=source.Process(os.getpid())
    if pid==me.pid or pid in {p.pid for p in me.parents()}:raise ValueError('Нельзя завершить GlasBar LU или его родительский процесс.')
    proc=source.Process(pid)
    if abs(proc.create_time()-created)>0.001:raise ValueError('Процесс уже изменился. Обновите список.')
    if proc.name().casefold() in PROTECTED or proc.username().casefold()!=me.username().casefold():
        raise ValueError('Завершение системного процесса или процесса другого пользователя запрещено.')
    exe=proc.exe()
    if not exe:raise ValueError('Не удалось проверить исполняемый файл процесса.')
    if os.name=='nt':
        root=os.path.normcase(os.path.abspath(os.environ.get('WINDIR','C:/Windows')))
        target=os.path.normcase(os.path.abspath(exe))
        try:inside=os.path.commonpath([root,target])==root
        except ValueError:inside=False
        if inside:raise ValueError('Процессы из каталога Windows защищены.')
    if not proc.is_running():raise ValueError('Процесс уже завершён.')
    proc.terminate()
