"""Pure desktop geometry and auto-hide state machine; no Windows dependency."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Rect:
    x:int;y:int;w:int;h:int
    @property
    def right(self):return self.x+self.w
    @property
    def bottom(self):return self.y+self.h
    def contains(self,x,y):return self.x<=x<self.right and self.y<=y<self.bottom


def clamp(value,lo,hi):return min(max(value,lo),max(lo,hi))


def dock_position(rect,work,edge='none'):
    a,b,c,d=work;x=clamp(rect.x,a,c-rect.w);y=clamp(rect.y,b,d-rect.h)
    if edge=='left':x=a
    elif edge=='right':x=max(a,c-rect.w)
    elif edge=='top':y=b
    elif edge=='bottom':y=max(b,d-rect.h)
    return x,y


def nearest_edge(rect,work,orientation='horizontal'):
    a,b,c,d=work;dist={'left':abs(rect.x-a),'right':abs(rect.right-c),'top':abs(rect.y-b),'bottom':abs(rect.bottom-d)}
    preferred=('top','bottom','left','right') if orientation=='horizontal' else ('left','right','top','bottom')
    return min(preferred,key=lambda e:dist[e])


def snap_position(rect,work,others,threshold=14,edges=True,panels=True,gap=8,orientation='horizontal'):
    """Snap independent axes; prefer screen edges on equal distance.

    Neighbours only participate if reasonably close in the perpendicular
    direction. Logical bar bounds exclude effects and hidden reveal strips.
    """
    a,b,c,d=work;xc=[];yc=[]
    if edges:
        xc.extend([(a,0,'left'),(max(a,c-rect.w),0,'right')]);yc.extend([(b,0,'top'),(max(b,d-rect.h),0,'bottom')])
    if panels:
        for q in others:
            if rect.bottom>=q.y-threshold-gap and rect.y<=q.bottom+threshold+gap:
                for x in (q.x,q.right-rect.w,q.x+(q.w-rect.w)//2,q.x-rect.w-gap,q.right+gap):xc.append((x,1,'none'))
            if rect.right>=q.x-threshold-gap and rect.x<=q.right+threshold+gap:
                for y in (q.y,q.bottom-rect.h,q.y+(q.h-rect.h)//2,q.y-rect.h-gap,q.bottom+gap):yc.append((y,1,'none'))
    def axis(value,candidates,lo,hi):
        hi=max(lo,hi);valid=[(pos,prio,edge) for pos,prio,edge in candidates if lo<=pos<=hi and abs(pos-value)<=threshold]
        if not valid:return clamp(value,lo,hi),'none'
        pos,_,edge=min(valid,key=lambda q:(abs(q[0]-value),q[1]));return pos,edge
    x,xe=axis(rect.x,xc,a,c-rect.w);y,ye=axis(rect.y,yc,b,d-rect.h)
    if edges:
        # Clamping a drag beyond the work area also pins to the actual edge.
        if xe=='none' and (rect.x<=a or rect.right>=c):xe='left' if x==a else 'right'
        if ye=='none' and (rect.y<=b or rect.bottom>=d):ye='top' if y==b else 'bottom'
    edge=ye if ye!='none' and (xe=='none' or orientation=='horizontal') else xe
    return x,y,edge


def reveal_rect(rect,work,edge,thickness=6):
    """A visible, in-work-area handle even at a taskbar or monitor boundary."""
    a,b,c,d=work;t=max(1,thickness)
    if edge in ('top','bottom'):
        width=min(max(36,min(130,rect.w)),max(1,c-a));height=min(t,max(1,d-b))
        x=clamp(rect.x+(rect.w-width)//2,a,c-width);y=b if edge=='top' else d-height
        return Rect(x,y,width,height)
    if edge in ('left','right'):
        height=min(max(36,min(130,rect.h)),max(1,d-b));width=min(t,max(1,c-a))
        y=clamp(rect.y+(rect.h-height)//2,b,d-height);x=a if edge=='left' else c-width
        return Rect(x,y,width,height)
    return None


class AutoHideState:
    def __init__(self):self.reset(0.)
    def reset(self,now):self.hidden=False;self.last_inside=now
    def reveal(self,now):self.reset(now)
    def tick(self,now,inside,enabled,blocked,delay_ms,over_tab=False):
        if not enabled or blocked:
            self.last_inside=now
            if self.hidden:self.hidden=False;return 'show'
            return None
        if self.hidden:
            if over_tab:self.reveal(now);return 'show'
            return None
        if inside:self.last_inside=now;return None
        if (now-self.last_inside)*1000>=delay_ms:self.hidden=True;return 'hide'
        return None


def widget_position(w,h,work,others,gap=10,margin=14):
    """Prefer a right-hand column, then the next free column on the same display."""
    a,t,c,d=work
    left,right=a+margin,max(a,c-w-margin)
    top,bottom=t+margin,max(t,d-h-margin)
    if right<left or bottom<top:return dock_position(Rect(right,top,w,h),work)
    xs=range(right,left-1,-(w+gap))
    for x in xs:
        # Candidate y coordinates follow the bottoms of existing panels, so
        # different widget heights still pack without overlaps.
        ys=sorted({top,*[r.bottom+gap for r in others if top<=r.bottom+gap<=bottom]})
        for y in ys:
            r=Rect(x,y,w,h)
            if not any(r.x<q.right+gap and r.right+gap>q.x and r.y<q.bottom+gap and r.bottom+gap>q.y for q in others):
                return x,y
    return dock_position(Rect(right,top+min(len(others)*24,max(0,bottom-top)),w,h),work)


def fit_widget_size(w,h,work):
    """Respect model bounds and the available logical monitor area."""
    from .model import WIDGET_MIN_WIDTH,WIDGET_MAX_WIDTH,WIDGET_MIN_HEIGHT,WIDGET_MAX_HEIGHT
    a,t,c,d=work
    return (clamp(int(w),WIDGET_MIN_WIDTH,min(WIDGET_MAX_WIDTH,c-a)),
            clamp(int(h),WIDGET_MIN_HEIGHT,min(WIDGET_MAX_HEIGHT,d-t)))


def resize_grip(w,h,radius,dock_edge='none'):
    """A small clickable corner inset far enough to survive rounded corners."""
    inset=max(3,round(radius*.30)+1);size=14
    west=dock_edge=='right';north=dock_edge=='bottom'
    direction=('n' if north else 's')+('w' if west else 'e')
    return Rect(inset if west else w-inset-size,
                inset if north else h-inset-size,size,size),direction


def free_resize_direction(direction,dock_edge):
    blocked={'left':'w','right':'e','top':'n','bottom':'s'}.get(dock_edge,'')
    return direction.replace(blocked,'') if blocked else direction


def resize_hit(x,y,w,h,radius,dock_edge='none',band=8):
    """Hit-test logical edges and the persistent grip, never effect margins."""
    if not (0<=x<w and 0<=y<h):return ''
    grip,direction=resize_grip(w,h,radius,dock_edge)
    if grip.contains(x,y):return direction
    horizontal='w' if x<band else ('e' if x>=w-band else '')
    vertical='n' if y<band else ('s' if y>=h-band else '')
    return free_resize_direction(vertical+horizontal,dock_edge)


def resize_widget_rect(origin,direction,dx,dy,work,dock_edge='none'):
    """Resize from the original mouse-down bounds; opposite edges remain fixed.
    The docking edge is immutable, and the gesture stays on its starting monitor.
    """
    from .model import WIDGET_MIN_WIDTH,WIDGET_MAX_WIDTH,WIDGET_MIN_HEIGHT,WIDGET_MAX_HEIGHT
    direction=free_resize_direction(direction,dock_edge)
    a,t,c,d=work;w,h=fit_widget_size(origin.w,origin.h,work)
    x,y=dock_position(Rect(origin.x,origin.y,w,h),work,dock_edge)
    origin=Rect(x,y,w,h)
    if 'w' in direction:
        w=clamp(origin.w-dx,WIDGET_MIN_WIDTH,min(WIDGET_MAX_WIDTH,origin.right-a));x=origin.right-w
    elif 'e' in direction:
        w=clamp(origin.w+dx,WIDGET_MIN_WIDTH,min(WIDGET_MAX_WIDTH,c-origin.x))
    if 'n' in direction:
        h=clamp(origin.h-dy,WIDGET_MIN_HEIGHT,min(WIDGET_MAX_HEIGHT,origin.bottom-t));y=origin.bottom-h
    elif 's' in direction:
        h=clamp(origin.h+dy,WIDGET_MIN_HEIGHT,min(WIDGET_MAX_HEIGHT,d-origin.y))
    x,y=dock_position(Rect(x,y,w,h),work,dock_edge)
    return Rect(x,y,w,h)


@dataclass(frozen=True)
class ResizeSession:
    origin:Rect
    direction:str
    pointer_x:int
    pointer_y:int
    work:tuple
    dock_edge:str='none'
    def target(self,x,y):
        return resize_widget_rect(self.origin,self.direction,x-self.pointer_x,y-self.pointer_y,self.work,self.dock_edge)


def settings_window_bounds(work,preferred_w=1120,preferred_h=820):
    """Client size and minimums adapt to the monitor, retaining title-bar space."""
    a,t,c,d=work
    available_w=max(1,c-a-32);available_h=max(1,d-t-66)
    min_w=min(900,available_w);min_h=min(600,available_h)
    w=clamp(preferred_w,min_w,available_w);h=clamp(preferred_h,min_h,available_h)
    return Rect(a+max(0,(c-a-w)//2),t+max(0,(d-t-h-32)//2),w,h),(min_w,min_h)
