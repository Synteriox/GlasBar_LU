"""Deterministic, time-based hover interpolation; no background animation loop."""
from __future__ import annotations


def ease(t):
    t=max(0.0,min(1.0,t));return t*t*(3-2*t)


class HoverTransition:
    def __init__(self):self.reset()
    def reset(self):self.target=-1;self.start={};self.started=0.;self.duration=0.
    def values(self,now):
        t=1.0 if self.duration<=0 else max(0.,min(1.,(now-self.started)/self.duration))
        eased=ease(t);keys=set(self.start)
        if self.target>=0:keys.add(self.target)
        result={i:self.start.get(i,0.)+(float(i==self.target)-self.start.get(i,0.))*eased for i in keys}
        return {i:v for i,v in result.items() if v>0.0001},t<1
    def retarget(self,index,now,duration_ms):
        self.start=self.values(now)[0];self.target=index;self.started=now;self.duration=max(0.,duration_ms/1000)
        if self.start==({index:1.} if index>=0 else {}):self.duration=0.
