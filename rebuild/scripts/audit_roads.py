import bpy, json, math, os
# Usage: blender -b guanxin_stage46.blend -P scripts/audit_roads.py
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
d=json.load(open(os.path.join(ROOT,'data','stage2_data.json')))
def seg_dist(px,py,x1,y1,x2,y2):
    dx,dy=x2-x1,y2-y1; L2=dx*dx+dy*dy
    t=0 if L2==0 else max(0,min(1,((px-x1)*dx+(py-y1)*dy)/L2))
    return math.hypot(px-(x1+t*dx),py-(y1+t*dy))
def road_clearance(x,y):
    return min(seg_dist(x,y,r['pts'][i][0],r['pts'][i][1],r['pts'][i+1][0],r['pts'][i+1][1])-r['width']/2
               for r in d['roads'] for i in range(len(r['pts'])-1))
def components(ob):
    me=ob.data; parent=list(range(len(me.vertices)))
    def find(a):
        while parent[a]!=a: parent[a]=parent[parent[a]]; a=parent[a]
        return a
    for p in me.polygons:
        vs=list(p.vertices)
        for v in vs[1:]:
            ra,rb=find(vs[0]),find(v)
            if ra!=rb: parent[ra]=rb
    groups={}
    for i,v in enumerate(me.vertices):
        w=ob.matrix_world@v.co; groups.setdefault(find(i),[]).append((w.x,w.y))
    return [(sum(q[0] for q in g)/len(g),sum(q[1] for q in g)/len(g)) for g in groups.values()]
check=['shop_storefronts','shop_awnings2','tree_trunks','light_poles','utility_boxes','hydrants','youbike_docks','signal_poles','bus_shelter','starbucks_tables']
for name in check:
    ob=bpy.data.objects.get(name)
    if not ob: print(name,'MISSING'); continue
    cs=components(ob); bad=[(round(x),round(y),round(road_clearance(x,y),1)) for x,y in cs if road_clearance(x,y)<0]
    print('AUDIT',name,'items',len(cs),'on_road',len(bad),bad[:8])
# park equipment inside park
poly=[(141.42,372.2),(243.26,332.06),(199.21,214.19),(101.76,255.76)]
def inside(x,y):
    c=False
    for i in range(4):
        x1,y1=poly[i];x2,y2=poly[(i+1)%4]
        if (y1>y)!=(y2>y) and x<(x2-x1)*(y-y1)/(y2-y1)+x1: c=not c
    return c
bad=[]
for ob in bpy.data.objects:
    if ob.name.startswith('park_'):
        for x,y in components(ob):
            if not inside(x,y): bad.append((ob.name,round(x),round(y)))
print('AUDIT park_items_outside',len(bad),bad[:8])
# signal poles only (tall components), arms overhang road by design
ob=bpy.data.objects['signal_poles']; me=ob.data
parent=list(range(len(me.vertices)))
def find(a):
    while parent[a]!=a: parent[a]=parent[parent[a]]; a=parent[a]
    return a
for p in me.polygons:
    vs=list(p.vertices)
    for v in vs[1:]:
        ra,rb=find(vs[0]),find(v)
        if ra!=rb: parent[ra]=rb
groups={}
for i,v in enumerate(me.vertices):
    w=ob.matrix_world@v.co; groups.setdefault(find(i),[]).append((w.x,w.y,w.z))
poles=[g for g in groups.values() if max(q[2] for q in g)-min(q[2] for q in g)>3]
bad=[(round(sum(q[0] for q in g)/len(g)),round(sum(q[1] for q in g)/len(g))) for g in poles if road_clearance(sum(q[0] for q in g)/len(g),sum(q[1] for q in g)/len(g))<0]
print('AUDIT signal_pole_shafts',len(poles),'on_road',len(bad),bad)
