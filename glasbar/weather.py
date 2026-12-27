"""Opt-in city weather. No IP/GPS lookup; all HTTP runs off the GUI thread."""
from __future__ import annotations
from datetime import datetime
import json
import math
import threading
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

FORECAST_URL='https://api.open-meteo.com/v1/forecast'
GEOCODE_URL='https://geocoding-api.open-meteo.com/v1/search'
UPDATE_SECONDS=900
RETRY_SECONDS=120
MAX_RESPONSE=512*1024

def coordinates(lat,lon):
    try:
        if isinstance(lat,bool) or isinstance(lon,bool):return None
        a,b=float(lat),float(lon)
        if math.isfinite(a) and math.isfinite(b) and -90<=a<=90 and -180<=b<=180:
            return f'{a:.5f}',f'{b:.5f}'
    except (ValueError,TypeError,OverflowError):pass
    return None

def weather_key(bar):
    pair=coordinates(bar.weather_lat,bar.weather_lon)
    return pair if bar.weather_city and pair else None

def get_json(url,params):
    req=Request(url+'?'+urlencode(params),headers={'User-Agent':'GlasBar-LU/1.1','Accept':'application/json'})
    with urlopen(req,timeout=6) as result:
        raw=result.read(MAX_RESPONSE+1)
    if len(raw)>MAX_RESPONSE:raise ValueError('Ответ слишком большой')
    data=json.loads(raw)
    if not isinstance(data,dict) or data.get('error'):raise ValueError('Некорректный ответ сервиса')
    return data

def search_cities(query,fetch=get_json):
    query=query.strip()[:120]
    if len(query)<2:raise ValueError('Введите не менее двух букв.')
    rows=fetch(GEOCODE_URL,{'name':query,'count':10,'language':'ru','format':'json'}).get('results',[])
    cities=[]
    for row in rows[:10] if isinstance(rows,list) else []:
        if not isinstance(row,dict):continue
        pair=coordinates(row.get('latitude'),row.get('longitude'))
        name=row.get('name')
        if not pair or not isinstance(name,str) or not name.strip():continue
        parts=[]
        for value in (name,row.get('admin1'),row.get('country')):
            if isinstance(value,str) and value.strip() and value.strip() not in parts:parts.append(value.strip())
        cities.append((', '.join(parts)[:160],*pair))
    return tuple(cities)

def condition(code):
    if code==0:return 'Ясно'
    if code in (1,2):return 'Переменная облачность'
    if code==3:return 'Пасмурно'
    if code in (45,48):return 'Туман'
    if code in (51,53,55,56,57):return 'Морось'
    if code in (61,63,65,66,67,80,81,82):return 'Дождь'
    if code in (71,73,75,77,85,86):return 'Снег'
    if code in (95,96,99):return 'Гроза'
    return 'Нет описания'

def number(value,lo=-200,hi=200):
    if isinstance(value,bool):return None
    try:
        n=float(value)
        return n if math.isfinite(n) and lo<=n<=hi else None
    except (TypeError,ValueError,OverflowError):return None

def fetch_weather(key,fetch=get_json):
    lat,lon=key
    data=fetch(FORECAST_URL,{'latitude':lat,'longitude':lon,
        'current':'temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code,is_day',
        'daily':'temperature_2m_min,temperature_2m_max',
        'timezone':'auto','forecast_days':1,'temperature_unit':'celsius','wind_speed_unit':'ms'})
    current=data.get('current') or {};daily=data.get('daily') or {}
    temperature=number(current.get('temperature_2m'))
    if temperature is None:raise ValueError('Нет данных температуры')
    code=number(current.get('weather_code'),0,99)
    def first(field):
        values=daily.get(field)
        return number(values[0]) if isinstance(values,list) and values else None
    return dict(temperature=temperature,feels=number(current.get('apparent_temperature')),
                humidity=number(current.get('relative_humidity_2m'),0,100),
                wind=number(current.get('wind_speed_10m'),0,150),
                code=code,condition=condition(code),day=current.get('is_day')==1,
                low=first('temperature_2m_min'),high=first('temperature_2m_max'),
                updated=datetime.now().strftime('%H:%M'),stale=False)

class WeatherService:
    """One lazy daemon, shared forecast per location; retain only active cities."""
    def __init__(self,fetch=fetch_weather):
        self.fetch=fetch;self.lock=threading.Lock();self.signal=threading.Event()
        self.stop=threading.Event();self.keys=frozenset();self.readings={};self.due={}
        self.thread=None
    def set_requests(self,keys):
        keys=frozenset(k for k in keys if k)
        with self.lock:
            if keys==self.keys or self.stop.is_set():return
            self.keys=keys
            self.readings={k:v for k,v in self.readings.items() if k in keys}
            self.due={k:v for k,v in self.due.items() if k in keys}
            if keys and self.thread is None:
                self.thread=threading.Thread(target=self._run,name='GlasBar-Weather',daemon=True)
                self.thread.start()
        self.signal.set()
    def reading(self,key):
        with self.lock:return self.readings.get(key)
    def _run(self):
        from .monitor import Sample,Reading
        while not self.stop.is_set():
            self.signal.clear()
            if self.stop.is_set():break
            now=time.monotonic()
            with self.lock:
                keys=tuple(sorted(self.keys,key=lambda k:self.due.get(k,0)))
                key=next((k for k in keys if self.due.get(k,0)<=now),None)
                delay=min((self.due.get(k,now)-now for k in keys),default=60)
                old=self.readings.get(key)
            if key is None:
                self.signal.wait(max(.1,min(60,delay)) if keys else None);continue
            try:
                values=self.fetch(key);error='';interval=UPDATE_SECONDS
            except Exception:
                values=dict(old.current.values,stale=True) if old and not old.current.error else {}
                error='' if values else 'Нет связи с сервисом погоды'
                interval=RETRY_SECONDS
            stamp=time.monotonic()
            with self.lock:
                if key in self.keys and not self.stop.is_set():
                    self.readings[key]=Reading(Sample(stamp,values,error))
                    self.due[key]=stamp+interval
    def close(self):self.stop.set();self.signal.set()
    def wait_closed(self,timeout=1.):
        if self.thread is None:return True
        self.thread.join(timeout)
        return not self.thread.is_alive()
