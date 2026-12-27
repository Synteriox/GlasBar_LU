"""Antialiased, transparent widget content; shared by live windows and preview."""
from __future__ import annotations
import math
from copy import copy
from PIL import Image,ImageDraw
from .monitor import percent

Q=3

def gib(value):
    return '—' if value is None else f'{value/2**30:.1f} ГиБ'.replace('.',',')

def speed(value):
    if value is None:return '—'
    n=max(0.,float(value))
    for unit in ('Б/с','КиБ/с','МиБ/с','ГиБ/с'):
        if n<1024 or unit=='ГиБ/с':return f'{n:.1f} {unit}'.replace('.',',')
        n/=1024

def pct(value):
    n=percent(value)
    return '—' if n is None else f'{n:.0f}%'

def temp(value):
    return '—' if value is None else f'{value:.0f} °C'

def nice_max(value):
    if not value or value<=0:return 1024.
    power=10**math.floor(math.log10(value))
    return next((n*power for n in (1,2,5,10) if n*power>=value),10*power)

def widget_scale(w,h):
    """Uniform typography scaling; geometry and charts still fill the frame."""
    small=min(w/300,h/170)
    if small<1:return small
    return max(1.,min(1.65,w/420,h/220))

def render_widget_layer(bar,w,h,reading):
    from .renderer import LANCZOS,rgb
    from .desktop import resize_grip
    from .model import shape_radius
    scale=widget_scale(w,h)
    vw,vh=round(w/scale),round(h/scale)
    virtual=copy(bar);virtual.padding=round(bar.padding/scale);virtual.radius=round(bar.radius/scale)
    rect,direction=resize_grip(w,h,shape_radius(bar,w,h),bar.dock_edge)
    left_safe=right_safe=0
    if not bar.locked:
        if 'w' in direction:left_safe=math.ceil((rect.right+3)/scale)
        else:right_safe=math.ceil((w-rect.x+3)/scale)
    # Downsample the supersampled content directly to the target physical size.
    im=_render_widget_content(virtual,vw,vh,reading,(w,h),left_safe,right_safe)
    if not bar.locked:
        # Fixed physical-size handle, independent of data/typography and
        # background alpha. Its entire little rounded tile accepts clicks.
        q=3;grip=Image.new('RGBA',(rect.w*q,rect.h*q));d=ImageDraw.Draw(grip)
        col=rgb(bar.widget_text)
        d.rounded_rectangle((0,0,rect.w*q-1,rect.h*q-1),radius=3*q,fill=(*col,55))
        for n in (4,7,10):
            points=[(rect.w-3-n,rect.h-3),(rect.w-3,rect.h-3-n)]
            if 'w' in direction:points=[(rect.w-1-x,y) for x,y in points]
            if 'n' in direction:points=[(x,rect.h-1-y) for x,y in points]
            d.line([(round(x*q),round(y*q)) for x,y in points],fill=(*col,210),width=q)
        im.alpha_composite(grip.resize((rect.w,rect.h),LANCZOS),(rect.x,rect.y))
    return im

def _render_widget_content(bar,w,h,reading,output_size,left_safe=0,right_safe=0):
    from .renderer import font,rgb,LANCZOS
    Q=2 if bar.widget_type=='audio' else 3
    im=Image.new('RGBA',(w*Q,h*Q));d=ImageDraw.Draw(im)
    fg=rgb(bar.widget_text);a=rgb(bar.widget_accent);b=rgb(bar.widget_secondary)
    muted=(*fg,160);light=(*fg,225);grid=(*fg,33);track=(*fg,45)
    # Corners on deliberately high radius settings remain clear.
    pad=max(17,min(35,bar.padding+7),min(34,bar.radius//3+10))
    left,right=max(pad,left_safe),w-max(pad,right_safe)
    def pos(*coords):return tuple(round(x*Q) for x in coords)
    def text(x,y,label,size=12,color=fg,bold=False,anchor='lm',max_width=None,fit=False):
        f=font(size*Q,bold);label=str(label)
        if max_width is not None:
            if fit:
                while size>9 and d.textlength(label,font=f)>max_width*Q:
                    size-=1;f=font(size*Q,bold)
            while len(label)>1 and d.textlength(label,font=f)>max_width*Q:
                label=label.rstrip('…')[:-1]+'…'
        d.text(pos(x,y),label,font=f,fill=color,anchor=anchor)
    def line(points,color,width=1):d.line([pos(*p) for p in points],fill=color,width=max(1,round(width*Q)),joint='curve')
    def rounded(x1,y1,x2,y2,r,color):
        if x2>x1 and y2>y1:d.rounded_rectangle(pos(x1,y1,x2,y2),radius=max(0,round(r*Q)),fill=color)
    def barline(x,y,width,value,color):
        rounded(x,y,x+width,y+6,3,track)
        value=percent(value)
        if value is not None and value>0:rounded(x,y,x+max(2,width*value/100),y+6,3,color)
    def chart(x,y,x2,y2,series,maximum,formatter,span):
        # Actual timestamps remain on a fixed-duration axis. Missing samples
        # and sampling pauses never become fabricated zeroes or joined lines.
        now=reading.current.time;start=now-span
        for frac in (0.,.5,1.):
            yy=y2-(y2-y)*frac;line([(x,yy),(x2,yy)],grid)
            text(x-6,yy,formatter(maximum*frac),9,muted,anchor='rm')
        for field,color in series:
            points=[];previous=None
            for sample in reading.history:
                if sample.time<start or sample.time>now:continue
                value=sample.values.get(field) if not sample.error else None
                if previous is not None and sample.time-previous>2.8:
                    if len(points)>1:line(points,color,1.8)
                    elif points:rounded(points[0][0]-1,points[0][1]-1,points[0][0]+1,points[0][1]+1,1,color)
                    points=[]
                previous=sample.time
                if value is None:
                    if len(points)>1:line(points,color,1.8)
                    elif points:rounded(points[0][0]-1,points[0][1]-1,points[0][0]+1,points[0][1]+1,1,color)
                    points=[];continue
                points.append((x+(x2-x)*(sample.time-start)/span,y2-(y2-y)*max(0.,min(1.,value/maximum))))
            if len(points)>1:line(points,color,1.8)
            elif points:rounded(points[0][0]-1,points[0][1]-1,points[0][0]+1,points[0][1]+1,1,color)
        text(x,y2+10,f'−{span} с',9,muted);text(x2,y2+10,'сейчас',9,muted,anchor='rm')
    # Three-dot drag grip, always visible independently of background alpha.
    for offset in (-5,0,5):
        d.ellipse(pos(left,19+offset-1.3,left+2.6,19+offset+1.3),fill=muted)
    text(left+10,19,bar.name,14,fg,True,max_width=right-left-18)
    line([(left,36),(right,36)],grid)
    if reading is None or reading.current.error:
        text(w/2,h/2-5,'Ожидание данных' if reading is None else 'Данные недоступны',15,fg,True,'mm',right-left)
        if reading and reading.current.error:
            text(w/2,h/2+17,reading.current.error,11,muted,False,'mm',right-left)
        return im.resize(output_size,LANCZOS)
    v=reading.current.values;kind=bar.widget_type
    if kind=='cpu':
        text(left,51,f'{v.get("count",0)} лог. ядер',11,muted,max_width=(right-left)*.40)
        text(right,51,f'ЦП {pct(v.get("load"))}  |  {temp(v.get("temp"))}',12,a,True,'rm',max_width=(right-left)*.60,fit=True)
        graph_top=66;graph_bottom=max(graph_top+18,h-72)
        chart(left+35,graph_top,right,graph_bottom,(('load',a),),100.,lambda n:f'{n:.0f}%',bar.widget_history)
        cores=tuple(v.get('cores') or ())
        label='Нагрузка по ядрам' if cores else 'Первый замер: сбор данных'
        max_bars=max(1,(right-left)//5)
        if len(cores)>max_bars:
            chunk=math.ceil(len(cores)/max_bars)
            cores=tuple(sum(y for y in cores[i:i+chunk] if y is not None)/max(1,sum(y is not None for y in cores[i:i+chunk])) for i in range(0,len(cores),chunk))
            label='Среднее по группам ядер'
        text(left,h-42,label,10,muted)
        if cores:
            cell=(right-left)/len(cores);bh=20
            for i,n in enumerate(cores):
                x=left+i*cell;bw=max(1.,cell-2)
                rounded(x,h-12-bh,x+bw,h-12,2,track)
                if n is not None and n>0:rounded(x,h-12-max(1,bh*n/100),x+bw,h-12,2,a)
    elif kind=='ram':
        radius=min(110,44+max(0,(h-184)//3),(h-52)//2,round((right-left)*.18));cx=left+radius+4;cy=(h+36)/2;gap=max(26,round(radius*.52))
        box=pos(cx-radius,cy-radius,cx+radius,cy+radius)
        d.arc(box,0,359,fill=track,width=8*Q)
        n=percent(v.get('load'))
        if n is not None and n>0:d.arc(box,-90,-90+360*n/100,fill=a,width=8*Q)
        text(cx,cy,pct(n),19,fg,True,'mm')
        tx=cx+radius+12
        labelwidth=max(28,(right-tx)*.48)
        text(tx,cy-gap,'Занято',11,muted,max_width=labelwidth);text(right,cy-gap,gib(v.get('used')),12,a,True,'rm',max_width=(right-tx)*.52,fit=True)
        text(tx,cy,'Всего',11,muted,max_width=labelwidth);text(right,cy,gib(v.get('total')),12,fg,True,'rm',max_width=(right-tx)*.52,fit=True)
        text(tx,cy+gap,'Свободно',11,muted,max_width=labelwidth)
        free=max(0,v['total']-v['used']) if v.get('total') is not None and v.get('used') is not None else None
        text(right,cy+gap,gib(free),12,fg,True,'rm',max_width=(right-tx)*.52,fit=True)
    elif kind=='gpu':
        text(left,52,v.get('name','GPU'),11,muted,max_width=right-left-80)
        text(right,52,temp(v.get('temp')),19,a,True,'rm')
        used,total=v.get('used'),v.get('total')
        rows=[('Загрузка GPU',pct(v.get('load')),v.get('load'),a),
              (v.get('memory_label','Видеопамять'),f'{gib(used)} / {gib(total)}',100*used/total if used is not None and total else None,b)]
        for i,(label,value,n,c) in enumerate(rows):
            y=76+i*max(38,(h-91)//2)
            text(left,y,label,11,muted,max_width=(right-left)*.37);text(right,y,value,12,fg,True,'rm',max_width=(right-left)*.62,fit=True)
            barline(left,y+12,right-left,n,c)
    elif kind=='network':
        text(left,49,v.get('name','Все интерфейсы'),10,muted,max_width=right-left)
        text(left,68,'↓ '+speed(v.get('rx')),14,a,True,max_width=(right-left)*.49,fit=True)
        text(right,68,'↑ '+speed(v.get('tx')),14,b,True,'rm',max_width=(right-left)*.49,fit=True)
        values=[p.values.get(k) for p in reading.history if p.time>=reading.current.time-bar.widget_history for k in ('rx','tx')]
        maximum=nice_max(max((z for z in values if z is not None),default=0))
        chart(left+64,88,right,h-25,(('rx',a),('tx',b)),maximum,speed,bar.widget_history)
    elif kind=='disk':
        text(left,52,v.get('name','Диск'),12,muted,max_width=right-left-70)
        text(right,52,pct(v.get('load')),18,a,True,'rm')
        text(left,77,'Занято',11,muted)
        text(right,77,f'{gib(v.get("used"))} / {gib(v.get("total"))}',12,fg,True,'rm',max_width=(right-left)*.74,fit=True)
        barline(left,91,right-left,v.get('load'),a)
        y=max(116,h-51)
        text(left,y,'I/O • все диски',10,muted)
        text(left,y+13,'Чтение',10,muted);text(right,y+13,'Запись',10,muted,anchor='rm')
        text(left,y+29,speed(v.get('read')),12,a,True,max_width=(right-left)*.48,fit=True)
        text(right,y+29,speed(v.get('write')),12,b,True,'rm',max_width=(right-left)*.48,fit=True)
    elif kind=='weather':
        city=bar.weather_city or v.get('city','')
        text(left,49,city,11,light,True,max_width=right-left)
        mid=79+(h-170)*.20
        # Original vector-like weather symbol, supersampled like other graphics.
        cx=left+22;cy=mid;code=v.get('code');sun=v.get('day',True)
        def ellipse(x,y,r,color):
            d.ellipse(pos(x-r,y-r,x+r,y+r),fill=color)
        if code in (0,1,2):
            if sun:
                ellipse(cx,cy-5,10,a)
                for i in range(8):
                    angle=i*math.tau/8
                    line([(cx+math.cos(angle)*14,cy-5+math.sin(angle)*14),(cx+math.cos(angle)*19,cy-5+math.sin(angle)*19)],a,1.7)
            else:
                d.arc(pos(cx-15,cy-20,cx+15,cy+10),35,285,fill=a,width=3*Q)
        if code not in (0,):
            for x,y,r in ((cx-11,cy+4,9),(cx,cy-3,13),(cx+12,cy+5,9)):
                ellipse(x,y,r,light)
            rounded(cx-21,cy+5,cx+21,cy+14,6,light)
            if code in (51,53,55,56,57,61,63,65,66,67,80,81,82,95,96,99):
                for i in (-12,0,12):line([(cx+i+2,cy+17),(cx+i-2,cy+22)],a,2)
            elif code in (71,73,75,77,85,86):
                for i in (-12,0,12):ellipse(cx+i,cy+20,2,a)
        text(left+47,mid,temp(v.get('temperature')),28,a,True,max_width=max(60,(right-left)*.55-47),fit=True)
        text(right,mid-6,v.get('condition',''),11,fg,False,'rm',max_width=(right-left)*.44,fit=True)
        text(right,mid+11,'Ощущ. '+temp(v.get('feels')),11,muted,False,'rm',max_width=(right-left)*.44)
        def measure(value,suffix):
            return '—' if value is None else f'{value:g}{suffix}'
        y=max(mid+31,h-47)
        text(left,y,'Влажность '+measure(v.get('humidity'),'%'),10,light,max_width=(right-left)*.50)
        text(right,y,'Ветер '+measure(v.get('wind'),' м/с'),10,light,False,'rm',max_width=(right-left)*.50)
        text(left,y+15,'Мин '+temp(v.get('low'))+'  Макс '+temp(v.get('high')),10,muted,max_width=right-left)
        text(left,h-11,'open-meteo.com',9,muted,max_width=(right-left)*.4)
        text(right,h-11,('Устарело: ' if v.get('stale') else 'Обновлено: ')+v.get('updated','—'),9,b if v.get('stale') else muted,False,'rm',max_width=(right-left)*.60)
    elif kind=='processes':
        from .processes import rank_processes,memory_label
        metric='rss' if bar.process_sort=='ram' else 'cpu'
        rows=rank_processes((r for r in v.get('rows',()) if r.get(metric) is not None),bar.process_sort,4)
        text(left,49,'По памяти RAM' if metric=='rss' else 'По нагрузке CPU',10,muted,max_width=(right-left)*.62)
        text(right,49,f'{len(v.get("rows",()))} процессов',10,muted,False,'rm',max_width=(right-left)*.38)
        if not rows:
            text(w/2,(h+45)/2,'Первый замер CPU' if metric=='cpu' else 'Нет данных RAM',13,light,True,'mm',right-left)
        else:
            row_height=max(25,(h-67)//4)
            max_value=max(1.,max(r[metric] for r in rows))
            for i,row in enumerate(rows):
                y=68+i*row_height;value=row[metric]
                label=memory_label(value) if metric=='rss' else f'{value:.1f}%'
                text(left,y,row['name'],11,fg,True,max_width=(right-left)*.63)
                text(right,y,label,12,a,True,'rm',max_width=(right-left)*.36,fit=True)
                rounded(left,y+9,right,y+12,1.5,track)
                if value>0:rounded(left,y+9,left+(right-left)*min(1.,value/(100 if metric=='cpu' else max_value)),y+12,1.5,a)
    elif kind=='audio':
        style=bar.audio_style
        rms=v.get('rms',0.)
        gain=bar.audio_gain/100
        label={'wave':'Осциллограмма','bars':'Спектр • столбики','dots':'Спектр • точки'}[style]
        text(left,49,label,10,muted,max_width=(right-left)*.62)
        text(right,49,'Тишина' if rms<.0001 else f'{20*math.log10(max(rms,.0001)):.0f} dBFS',10,a,False,'rm',max_width=(right-left)*.38)
        top=63;bottom=h-25;mid=(top+bottom)/2
        def blend(t):
            return tuple(round(x+(y-x)*t) for x,y in zip(a,b))
        if style=='wave':
            line([(left,mid),(right,mid)],grid)
            for yy in (top,bottom):line([(left,yy),(right,yy)],grid)
            wave=v.get('wave',())
            points=[(left+(right-left)*i/max(1,len(wave)-1),mid-max(-1.,min(1.,sample*gain))*(bottom-top)*.48) for i,sample in enumerate(wave)]
            if len(points)>1:line(points,a,2)
            text(left,h-13,'Сигнал',9,muted)
        else:
            bands=v.get('bands',())
            count=min(bar.audio_bands,max(1,int((right-left)/4)))
            for frac in (0.,.5,1.):
                yy=bottom-(bottom-top)*frac;line([(left,yy),(right,yy)],grid)
            cell=(right-left)/count
            for i in range(count):
                lo=int(i*len(bands)/count);hi=max(lo+1,math.ceil((i+1)*len(bands)/count))
                level=min(1.,max(0.,max(bands[lo:hi],default=0.)*gain))
                x=left+(i+.5)*cell;c=blend(i/max(1,count-1))
                if not level:continue
                if style=='bars':
                    bw=max(1.,cell*.65);height=max(2,(bottom-top)*level)
                    rounded(x-bw/2,bottom-height,x+bw/2,bottom,min(2,bw/2),c)
                else:
                    radius=max(.8,min(2.6,cell*.31));step=max(4.,2*radius+3)
                    rows=max(1,int((bottom-top)/step))
                    for j in range(math.ceil(level*rows)):
                        yy=bottom-radius-j*step
                        d.ellipse(pos(x-radius,yy-radius,x+radius,yy+radius),fill=c)
            text(left,h-13,'40 Гц',9,muted)
            text(right,h-13,'16 кГц',9,muted,anchor='rm')
    elif kind=='clock':
        from .audio_meter import clock_text
        dt=v['datetime']
        date=dt.strftime('%d.%m.%Y')
        weekdays=('Пн','Вт','Ср','Чт','Пт','Сб','Вс')
        date=weekdays[dt.weekday()]+'  •  '+date
        time_label=clock_text(dt,bar.clock_seconds,bar.clock_24h)
        if bar.clock_style=='digital':
            cy=(h+36)/2
            size=min(96,max(25,round((right-left)*.17)),max(25,round((h-58)*.54)))
            text((left+right)/2,cy-(12 if bar.clock_date else 0),time_label,size,a,True,'mm',right-left,True)
            if bar.clock_date:text((left+right)/2,cy+size*.55,date,13,light,False,'mm',right-left,True)
        else:
            wide=(right-left)>(h-46)*1.3
            date_room=24 if bar.clock_date and not wide else 0
            dial_top=43;dial_bottom=h-10-date_room
            radius=max(12,min((dial_bottom-dial_top)/2,(right-left)*(.25 if wide else .5)))
            cx=left+radius if wide else (left+right)/2;cy=(dial_top+dial_bottom)/2
            d.ellipse(pos(cx-radius,cy-radius,cx+radius,cy+radius),outline=track,width=Q)
            def point(t,r):return cx+math.sin(t*math.tau)*r,cy-math.cos(t*math.tau)*r
            for i in range(60):
                strong=i%5==0
                line([point(i/60,radius-(7 if strong else 3)),point(i/60,radius-2)],light if strong else muted,1.5 if strong else .7)
            if bar.clock_numbers and radius>=30:
                for i in range(1,13):
                    x,y=point(i/12,radius-max(13,radius*.23))
                    text(x,y,i,10 if radius<65 else 12,light,False,'mm')
            # Hour/minute hands account for fractional time.
            line([(cx,cy),point((dt.hour%12+dt.minute/60+dt.second/3600)/12,radius*.50)],a,3.5)
            line([(cx,cy),point((dt.minute+dt.second/60)/60,radius*.72)],fg,2.4)
            if bar.clock_seconds:line([point(dt.second/60,-radius*.15),point(dt.second/60,radius*.83)],b,1.3)
            d.ellipse(pos(cx-3,cy-3,cx+3,cy+3),fill=a)
            if wide:
                lx=cx+radius+14;tw=max(15,right-lx)
                text(lx,cy-(13 if bar.clock_date else 0),time_label,26,a,True,max_width=tw,fit=True)
                if bar.clock_date:text(lx,cy+18,date,12,light,max_width=tw,fit=True)
            elif bar.clock_date:text(cx,h-16,date,11,light,False,'mm',right-left)
    return im.resize(output_size,LANCZOS)
