"""Small task manager window sharing the system monitor's process sample."""
from __future__ import annotations
import tkinter as tk
from tkinter import ttk,messagebox
from .processes import rank_processes,terminate_process,memory_label
from .ui_style import tree_tags

class ProcessWindow:
    def __init__(self,app):
        self.app=app;self.rows=();self.items={};self.token=None;self.sort='cpu';self.desc=True
        self.win=tk.Toplevel(app.root);self.win.title('GlasBar LU — Диспетчер процессов')
        self.win.geometry('840x560');self.win.minsize(550,360);self.win.protocol('WM_DELETE_WINDOW',self.close)
        app.ui_style.register(self.win)
        body=ttk.Frame(self.win,padding=16);body.pack(fill='both',expand=True)
        ttk.Label(body,text='Диспетчер процессов',style='Title.TLabel').pack(anchor='w')
        ttk.Label(body,text='CPU — доля всей вычислительной мощности • RAM — рабочий набор процесса',style='Muted.TLabel',wraplength=730).pack(anchor='w',pady=(4,12))
        toolbar=ttk.Frame(body);toolbar.pack(fill='x',pady=(0,8))
        ttk.Label(toolbar,text='Поиск:').pack(side='left',padx=(0,7))
        self.search=tk.StringVar()
        ttk.Entry(toolbar,textvariable=self.search).pack(side='left',fill='x',expand=True)
        self.end=ttk.Button(toolbar,text='Завершить процесс',command=self.terminate,state='disabled',style='Danger.TButton')
        self.end.pack(side='right',padx=(8,0))
        holder=ttk.Frame(body);holder.pack(fill='both',expand=True)
        self.tree=ttk.Treeview(holder,columns=('name','pid','cpu','ram'),show='headings',selectmode='browse')
        for field,label,width in [('name','Процесс',335),('pid','PID',90),('cpu','CPU',125),('ram','RAM',140)]:
            self.tree.heading(field,text=label,command=lambda f=field:self.change_sort(f))
            self.tree.column(field,width=width,minwidth=60,anchor='w' if field=='name' else 'e',stretch=field=='name')
        tree_tags(self.tree,app.ui_style.palette)
        scroll=ttk.Scrollbar(holder,command=self.tree.yview);self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side='left',fill='both',expand=True);scroll.pack(side='right',fill='y')
        self.tree.bind('<<TreeviewSelect>>',self.selection_changed)
        self.status=tk.StringVar(value='Сбор данных процессов…')
        ttk.Label(body,textvariable=self.status,style='Muted.TLabel').pack(anchor='w',pady=(10,0))
        self.search.trace_add('write',lambda *_:self.render())
    def change_sort(self,field):
        self.desc=not self.desc if self.sort==field else field in ('cpu','ram')
        self.sort=field;self.render()
    def pause(self):
        self.rows=();self.token=None;self.render()
        self.status.set('Игровой режим: сбор процессов приостановлен')

    def update(self,reading):
        if reading is None or getattr(self.app,'game_paused',False):return
        if reading.current.error:
            self.rows=();self.render();self.status.set('Данные процессов недоступны');return
        data=reading.current.values;token=data.get('sample_time')
        if self.token==token:return
        self.token=token;self.rows=data.get('rows',());self.render()
    def render(self):
        query=self.search.get().strip().casefold()
        rows=[r for r in self.rows if query in r['name'].casefold() or query in str(r['pid'])]
        if self.sort in ('cpu','ram'):
            field='rss' if self.sort=='ram' else 'cpu'
            rows.sort(key=lambda r:(r[field] is None, -(r[field] or 0) if self.desc else (r[field] or 0),r['pid']))
        else:rows.sort(key=lambda r:r['name'].casefold() if self.sort=='name' else r['pid'],reverse=self.desc)
        top={r['pid'] for r in rank_processes(self.rows,'ram' if self.sort=='ram' else 'cpu',4) if r.get('rss' if self.sort=='ram' else 'cpu') is not None}
        old_selection=self.tree.selection();yview=self.tree.yview()
        existing=set(self.tree.get_children());self.items={}
        for i,row in enumerate(rows):
            iid=f"{row['pid']}:{row['created']}"
            self.items[iid]=row
            values=(row['name'],row['pid'],'—' if row['cpu'] is None else f"{row['cpu']:.1f}%",memory_label(row['rss']))
            tags=('even' if i%2==0 else 'odd',)+ (('top',) if row['pid'] in top else ())
            if iid in existing:
                self.tree.item(iid,values=values,tags=tags);self.tree.move(iid,'',i);existing.remove(iid)
            else:self.tree.insert('',i,iid=iid,values=values,tags=tags)
        if existing:self.tree.delete(*existing)
        if old_selection and old_selection[0] in self.items:self.tree.selection_set(old_selection[0])
        if yview:self.tree.yview_moveto(yview[0])
        headings={'name':'Процесс','pid':'PID','cpu':'CPU','ram':'RAM'}
        for field,label in headings.items():self.tree.heading(field,text=label+(' ↓' if self.desc else ' ↑') if field==self.sort else label)
        warming=not any(r['cpu'] is not None for r in self.rows)
        self.status.set(f'Процессов: {len(self.rows)} • Показано: {len(rows)}'+(' • Первый замер CPU' if warming else ' • Топ-4 выделен цветом'))
        self.selection_changed()
    def selection_changed(self,_event=None):
        selection=self.tree.selection()
        self.end.configure(state='normal' if selection and selection[0] in self.items else 'disabled')
    def terminate(self):
        selected=self.tree.selection();row=self.items.get(selected[0]) if selected else None
        if not row or getattr(self.app,'game_paused',False):return
        if not messagebox.askyesno('Завершение процесса',f"Завершить {row['name']} (PID {row['pid']})?\nНесохранённые данные могут быть потеряны.",parent=self.win,default='no'):return
        try:
            import psutil
            terminate_process(psutil,row)
            self.status.set('Запрос завершения отправлен. Список обновится автоматически.')
        except Exception as exc:messagebox.showerror('GlasBar LU',str(exc)[:240],parent=self.win)
    def close(self):
        self.app.process_window=None;self.win.destroy()
