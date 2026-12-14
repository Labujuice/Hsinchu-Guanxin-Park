import bpy, json, math, os
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA=os.path.join(ROOT,'data','stage2_data.json')
OUTDIR=ROOT
os.makedirs(OUTDIR+'/src/guanxin_sim/models/guanxin_city/meshes',exist_ok=True)
d=json.load(open(DATA))

# intersection detection: shared nodes + centerline crossings, clustered
def _seg_inter(p1,p2,p3,p4):
    d1=(p2[0]-p1[0],p2[1]-p1[1]); d2=(p4[0]-p3[0],p4[1]-p3[1])
    den=d1[0]*d2[1]-d1[1]*d2[0]
    if abs(den)<1e-9: return None
    t=((p3[0]-p1[0])*d2[1]-(p3[1]-p1[1])*d2[0])/den
    u=((p3[0]-p1[0])*d1[1]-(p3[1]-p1[1])*d1[0])/den
    if 0<=t<=1 and 0<=u<=1: return (p1[0]+t*d1[0],p1[1]+t*d1[1])
    return None
_raw=[]
for i,r1 in enumerate(d['roads']):
    for r2 in d['roads'][i+1:]:
        for a in range(len(r1['pts'])-1):
            for b in range(len(r2['pts'])-1):
                p=_seg_inter(r1['pts'][a],r1['pts'][a+1],r2['pts'][b],r2['pts'][b+1])
                if p: _raw.append((p[0],p[1],r1,r2))
INTER=[]
for x,y,r1,r2 in _raw:
    hit=None
    for it in INTER:
        if math.hypot(it[0]-x,it[1]-y)<14: hit=it; break
    if hit:
        hit[2].add(id(r1)); hit[2].add(id(r2))
        hit[3]=max(hit[3],r1['width'],r2['width'])
        hit[4]=hit[4] or (r1['width']>=10 and r2['width']>=10)
    else:
        INTER.append([x,y,{id(r1),id(r2)},max(r1['width'],r2['width']),r1['width']>=10 and r2['width']>=10])
print('INTERSECTIONS',len(INTER),'signal-grade',sum(1 for i in INTER if i[4]))


bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene
scene.unit_settings.system='METRIC'; scene.unit_settings.scale_length=1.0

def mat(name,color):
    m=bpy.data.materials.new(name); m.use_nodes=True
    bsdf=m.node_tree.nodes['Principled BSDF']
    bsdf.inputs['Base Color'].default_value=(*color,1)
    bsdf.inputs['Roughness'].default_value=0.95
    return m
M={'asphalt':mat('asphalt',(0.16,0.16,0.18)),'sidewalk':mat('sidewalk',(0.62,0.62,0.60)),
   'ground':mat('ground',(0.30,0.38,0.28)),'park':mat('park',(0.35,0.62,0.35)),
   'building':mat('building_wall',(0.72,0.70,0.66)),'roof':mat('roof',(0.45,0.44,0.43)),'tower':mat('tower_wall',(0.66,0.68,0.72)),'marking':mat('marking',(0.95,0.95,0.92)),
   'yellow':mat('marking_yellow',(0.95,0.75,0.15))}

def mesh_obj(name,verts,faces,material):
    me=bpy.data.meshes.new(name); me.from_pydata(verts,[],faces); me.update()
    ob=bpy.data.objects.new(name,me); scene.collection.objects.link(ob)
    me.materials.append(material); return ob

def ribbon(pts,half,z):
    verts=[];faces=[]
    for i,(x,y) in enumerate(pts):
        if i==0: dx,dy=pts[1][0]-x,pts[1][1]-y
        elif i==len(pts)-1: dx,dy=x-pts[i-1][0],y-pts[i-1][1]
        else: dx,dy=pts[i+1][0]-pts[i-1][0],pts[i+1][1]-pts[i-1][1]
        L=math.hypot(dx,dy) or 1; nx,ny=-dy/L,dx/L
        verts += [(x+nx*half,y+ny*half,z),(x-nx*half,y-ny*half,z)]
        if i>0:
            a=2*(i-1); faces.append((a,a+1,a+3,a+2))
    return verts,faces

def merge(items):
    verts=[];faces=[]
    for v,f in items:
        o=len(verts); verts+=v; faces+=[tuple(i+o for i in face) for face in f]
    return verts,faces

def tex_mat(name,base,win):
    import random as _r; _r.seed(7)
    img=bpy.data.images.new(name,256,256)
    px=[0.0]*(256*256*4)
    shades=[[tuple(max(0,min(1,(v+_r.randint(-18,25))/255)) for v in win) for _ in range(4)] for _ in range(4)]
    for y in range(256):
        for x in range(256):
            c,r=x//64,y//64; lx,ly=x%64,y%64
            col=shades[r][c] if 10<=lx<52 and 12<=ly<50 else tuple(v/255 for v in base)
            i=(y*256+x)*4; px[i],px[i+1],px[i+2],px[i+3]=col[0],col[1],col[2],1.0
    img.pixels=px; img.pack()
    m=bpy.data.materials.new(name); m.use_nodes=True
    bsdf=m.node_tree.nodes['Principled BSDF']; bsdf.inputs['Roughness'].default_value=0.9
    tex=m.node_tree.nodes.new('ShaderNodeTexImage'); tex.image=img
    m.node_tree.links.new(tex.outputs['Color'],bsdf.inputs['Base Color'])
    return m
M['building']=tex_mat('facade_light',(196,192,182),(70,90,110))
M['tower']=tex_mat('facade_tower',(176,182,192),(55,75,100))
# ground
mesh_obj('ground',[(-400,-340,0),(740,-340,0),(740,940,0),(-400,940,0)],[(0,1,2,3)],M['ground'])
# parks & building footprints (flat, stage3 will extrude)
items=[]
for it in d['parks']:
    pts=it['pts']
    if pts[0]==pts[-1]: pts=pts[:-1]
    _sa=sum(pts[i][0]*pts[(i+1)%len(pts)][1]-pts[(i+1)%len(pts)][0]*pts[i][1] for i in range(len(pts)))
    if _sa<0: pts=pts[::-1]  # normalize CCW so walls face outward, roof faces up in gz
    if len(pts)>=3: items.append(([(x,y,0.05) for x,y in pts],[tuple(range(len(pts)))]))
v,f=merge(items); mesh_obj('parks',v,f,M['park'])
# buildings extruded: walls + roof, height from levels or estimate
def area(pts):
    return abs(sum(pts[i][0]*pts[(i+1)%len(pts)][1]-pts[(i+1)%len(pts)][0]*pts[i][1] for i in range(len(pts))))/2
walls=[];roofs=[];towers=[];manifest=[]
for it in d['buildings']:
    pts=it['pts']
    if pts[0]==pts[-1]: pts=pts[:-1]
    _sa=sum(pts[i][0]*pts[(i+1)%len(pts)][1]-pts[(i+1)%len(pts)][0]*pts[i][1] for i in range(len(pts)))
    if _sa<0: pts=pts[::-1]  # normalize CCW so walls face outward, roof faces up in gz
    if len(pts)<3: continue
    if it['levels']:
        try: lv=float(it['levels']); src='osm_levels'
        except: lv=7; src='estimate'
    else:
        a=area(pts); lv=12 if a>900 else 7 if a>300 else 3; src='estimate'
    h=max(3.5,lv*3.2)
    manifest.append({'name':it['name'],'levels':lv,'height_m':round(h,1),'source':src,
      'bbox':[min(p[0] for p in pts),min(p[1] for p in pts),max(p[0] for p in pts),max(p[1] for p in pts)]})
    n=len(pts)
    verts=[(x,y,0) for x,y in pts]+[(x,y,h) for x,y in pts]
    wfaces=[(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)]
    (towers if lv>=12 else walls).append((verts,wfaces))
    from mathutils.geometry import tessellate_polygon as _tess
    from mathutils import Vector as _V
    _tris=_tess([[_V((x,y,0)) for x,y in pts]])
    roofs.append(([(x,y,h) for x,y in pts],[tuple(t) for t in _tris]))
for nm,items,mk in [('building_walls',walls,'building'),('tower_walls',towers,'tower'),('roofs',roofs,'roof')]:
    v,f=merge(items); ob=mesh_obj(nm,v,f,M[mk])
    if 'walls' in nm:
        uv=ob.data.uv_layers.new(name='UVMap')
        for poly in ob.data.polygons:
            vs=[v[i] for i in poly.vertices]
            w=max(1.0,math.hypot(vs[1][0]-vs[0][0],vs[1][1]-vs[0][1])); h=max(1.0,vs[2][2]-vs[0][2])
            uvs=[(0,0),(w/12,0),(w/12,h/12.8),(0,h/12.8)]
            for li,uvc in zip(poly.loop_indices,uvs): uv.data[li].uv=uvc
json.dump(manifest,open(os.path.join(ROOT,'data','building_manifest.json'),'w'),ensure_ascii=False,indent=1)
print('BUILDINGS',len(manifest),'ESTIMATED',sum(1 for m in manifest if m['source']=='estimate'))
# sidewalks: wider ribbon under asphalt, only named/major roads
sw=[ribbon(r['pts'],r['width']/2+2.5,0.10) for r in d['roads'] if r['width']>=8]
v,f=merge(sw); mesh_obj('sidewalks',v,f,M['sidewalk'])
# asphalt
asp=[ribbon(r['pts'],r['width']/2,0.14+r['width']*0.002) for r in d['roads']]
v,f=merge(asp); mesh_obj('roads_asphalt',v,f,M['asphalt'])
# center dashed markings on two-way major roads
marks=[]
for r in d['roads']:
    if r['width']<10 or r['oneway']: continue
    pts=r['pts']
    for i in range(len(pts)-1):
        x1,y1=pts[i];x2,y2=pts[i+1]; L=math.hypot(x2-x1,y2-y1)
        if L<6: continue
        dx,dy=(x2-x1)/L,(y2-y1)/L; nx,ny=-dy,dx
        t=2.0
        while t+3<L-1:
            cx,cy=x1+dx*t,y1+dy*t; ex,ey=x1+dx*(t+3),y1+dy*(t+3)
            if any(math.hypot(cx-ix,cy-iy)<13 for ix,iy,*_ in INTER): t+=7.0; continue
            marks.append(([(cx+nx*.15,cy+ny*.15,.2),(cx-nx*.15,cy-ny*.15,.2),(ex-nx*.15,ey-ny*.15,.2),(ex+nx*.15,ey+ny*.15,.2)],[(0,1,2,3)]))
            t+=7.0
v,f=merge(marks); mesh_obj('center_markings',v,f,M['yellow'])

# ---- Stage 4/5 additions ----
import random
random.seed(42)
d45=json.load(open(os.path.join(ROOT,'data','stage45_data.json')))
M['concrete']=mat('concrete',(0.66,0.66,0.64)); M['rail']=mat('rail_steel',(0.35,0.36,0.38))
M['trunk']=mat('trunk',(0.32,0.22,0.14)); M['canopy']=mat('canopy',(0.22,0.48,0.24))
M['pole']=mat('pole',(0.25,0.27,0.29)); M['lamp']=mat('lamp',(1.0,0.92,0.65))
M['red']=mat('sig_red',(0.85,0.12,0.10)); M['amber']=mat('sig_amber',(0.95,0.65,0.10)); M['green']=mat('sig_green',(0.10,0.75,0.25))
M['white']=mat('white',(0.94,0.94,0.94)); M['slide']=mat('slide',(0.90,0.45,0.15))
M['path']=mat('park_path',(0.80,0.74,0.62)); M['glass']=mat('glass',(0.45,0.62,0.72))

def box(cx,cy,cz,sx,sy,sz,yaw=0):
    c,sn=math.cos(yaw),math.sin(yaw); verts=[]
    for dz in (-sz/2,sz/2):
        for dx,dy in ((-sx/2,-sy/2),(sx/2,-sy/2),(sx/2,sy/2),(-sx/2,sy/2)):
            verts.append((cx+dx*c-dy*sn,cy+dx*sn+dy*c,cz+dz))
    faces=[(3,2,1,0),(5,6,7,4),(1,5,4,0),(2,6,5,1),(3,7,6,2),(0,4,7,3)]  # outward normals (was inside-out: hollow shells in gz)
    return verts,faces
def cyl(cx,cy,cz,r,h,n=8):
    verts=[(cx+r*math.cos(2*math.pi*i/n),cy+r*math.sin(2*math.pi*i/n),cz-h/2) for i in range(n)]+[(cx+r*math.cos(2*math.pi*i/n),cy+r*math.sin(2*math.pi*i/n),cz+h/2) for i in range(n)]
    faces=[(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)]+[tuple(range(n-1,-1,-1)),tuple(range(n,2*n))]
    return verts,faces
def cone(cx,cy,cz,r,h,n=8):
    verts=[(cx+r*math.cos(2*math.pi*i/n),cy+r*math.sin(2*math.pi*i/n),cz) for i in range(n)]+[(cx,cy,cz+h)]
    faces=[(i,(i+1)%n,n) for i in range(n)]+[tuple(range(n-1,-1,-1))]
    return verts,faces
def emit(name,items,mk):
    if not items: return
    v,f=merge(items); mesh_obj(name,v,f,M[mk])


def _seg_dist(px,py,x1,y1,x2,y2):
    dx,dy=x2-x1,y2-y1; L2=dx*dx+dy*dy
    t=0 if L2==0 else max(0,min(1,((px-x1)*dx+(py-y1)*dy)/L2))
    return math.hypot(px-(x1+t*dx),py-(y1+t*dy))
def on_road(x,y,margin=0.8):
    for r in d['roads']:
        pts=r['pts']
        for i in range(len(pts)-1):
            if _seg_dist(x,y,pts[i][0],pts[i][1],pts[i+1][0],pts[i+1][1])<r['width']/2+margin: return True
    return False
def in_poly(x,y,pts):
    c=False
    for i in range(len(pts)):
        x1,y1=pts[i];x2,y2=pts[(i+1)%len(pts)]
        if (y1>y)!=(y2>y) and x<(x2-x1)*(y-y1)/(y2-y1)+x1: c=not c
    return c
def in_building(x,y):
    return any(in_poly(x,y,b['pts']) for b in d['buildings'])
def clear_spot(x,y):
    return not on_road(x,y) and not in_building(x,y)

# ---- Detailed park / shops / railway (field-survey based) ----
M['ballast']=mat('ballast',(0.42,0.41,0.40)); M['sleeper']=mat('sleeper',(0.55,0.54,0.52))
M['steel']=mat('steel',(0.62,0.64,0.66)); M['sand']=mat('sand',(0.85,0.74,0.52))
M['grasshill']=mat('grass_hill',(0.38,0.66,0.34)); M['blackboard']=mat('blackboard',(0.16,0.20,0.18))
M['yellow_seat']=mat('yellow_seat',(0.95,0.78,0.12)); M['wood']=mat('wood',(0.55,0.38,0.24))
M['pu_path']=mat('pu_path',(0.25,0.45,0.70)); M['train_silver']=mat('train_silver',(0.78,0.80,0.82))
M['train_blue']=mat('train_blue',(0.10,0.30,0.70)); M['darkglass']=mat('dark_glass',(0.12,0.16,0.20)); M['sign_board']=mat('sign_board',(0.96,0.96,0.94))

def offset_pts(pts,off):
    out=[]
    for i,(x,y) in enumerate(pts):
        if i==0: dx,dy=pts[1][0]-x,pts[1][1]-y
        elif i==len(pts)-1: dx,dy=x-pts[i-1][0],y-pts[i-1][1]
        else: dx,dy=pts[i+1][0]-pts[i-1][0],pts[i+1][1]-pts[i-1][1]
        L=math.hypot(dx,dy) or 1; out.append([x-dy/L*off,y+dx/L*off])
    return out
def seg_boxes(pts,off,cz,sy,sz,step=None):
    items=[];acc=0
    for i in range(len(pts)-1):
        x1,y1=pts[i];x2,y2=pts[i+1];L=math.hypot(x2-x1,y2-y1)
        if L==0: continue
        dx,dy=(x2-x1)/L,(y2-y1)/L;nx,ny=-dy,dx;yaw=math.atan2(dy,dx)
        if step:
            t=acc
            while t<L:
                items.append(box(x1+dx*t+nx*off,y1+dy*t+ny*off,cz,sy[0],sy[1],sz,yaw)); t+=step
            acc=t-L
        else:
            items.append(box((x1+x2)/2+nx*off,(y1+y2)/2+ny*off,cz,L+0.3,sy,sz,yaw))
    return items

# Railway: 11m deck, I-beams, ballast, sleepers, rails, piers 30m, catenary portals 50m
deck=[];beams=[];ballast=[];sleepers=[];rail_lines=[];piers=[];caps=[];edge=[];cat_p=[];cat_w=[]
for pts in d45['rail']:
    deck.append(ribbon(pts,5.5,7.15))
    ballast.append(ribbon(pts,4.7,7.32))
    for off in (-3.675,-1.225,1.225,3.675): beams+=seg_boxes(pts,off,6.0,0.55,2.3)
    for off in (-5.35,5.35): edge+=seg_boxes(pts,off,7.75,0.3,0.9)
    for tc in (-2,2):
        sleepers+=seg_boxes(pts,tc,7.42,(0.28,2.2),0.14,step=2.8)
        for g in (-0.5335,0.5335): rail_lines.append(ribbon(offset_pts(pts,tc+g),0.045,7.56))
        cat_w.append(ribbon(offset_pts(pts,tc),0.03,12.75))
        cat_w.append(ribbon(offset_pts(pts,tc),0.025,13.55))
    # piers every 30m
    acc=15
    for i in range(len(pts)-1):
        x1,y1=pts[i];x2,y2=pts[i+1];L=math.hypot(x2-x1,y2-y1)
        if L==0: continue
        dx,dy=(x2-x1)/L,(y2-y1)/L;yaw=math.atan2(dy,dx);t=acc
        while t<L:
            px,py=x1+dx*t,y1+dy*t
            if math.hypot(px-422,py-535)<70:
                for s in (-3,3): piers.append(cyl(px-dy*s,py+dx*s,3.2,1.0,6.4,10))
            else:
                piers.append(box(px,py,3.2,2.3,2.7,6.4,yaw))
            caps.append(box(px,py,6.65,1.6,10.6,0.7,yaw))
            t+=30
        acc=t-L
    # catenary portals every 50m
    acc=25
    for i in range(len(pts)-1):
        x1,y1=pts[i];x2,y2=pts[i+1];L=math.hypot(x2-x1,y2-y1)
        if L==0: continue
        dx,dy=(x2-x1)/L,(y2-y1)/L;yaw=math.atan2(dy,dx);t=acc
        while t<L:
            px,py=x1+dx*t,y1+dy*t
            for s in (-5.2,5.2): cat_p.append(cyl(px-dy*s,py+dx*s,10.6,0.16,6.9,6))
            cat_p.append(box(px,py,13.9,0.28,11.2,0.35,yaw))
            for tc in (-2,2): cat_p.append(cyl(px-dy*tc,py+dx*tc,13.15,0.03,0.8,4))
            t+=50
        acc=t-L
emit('rail_deck',deck,'concrete'); emit('rail_ibeams',beams,'concrete'); emit('rail_ballast',ballast,'ballast')
emit('rail_sleepers',sleepers,'sleeper'); emit('rail_steel',rail_lines,'steel'); emit('rail_piers',piers,'concrete')
emit('rail_caps',caps,'concrete'); emit('rail_edge_walls',edge,'concrete')
emit('catenary_poles',cat_p,'pole'); emit('catenary_wires',cat_w,'darkglass')

# Station: side platforms 100m, canopy, stairs/elevator, ground hall, signs, EMU600
# rail direction near station approx yaw 12deg
syaw=math.radians(12); sc,ss=math.cos(syaw),math.sin(syaw)
def sp(dx,dy): return (422+dx*sc-dy*ss,535+dx*ss+dy*sc)
plat=[];canopy=[];posts=[];stairs=[]
for side in (-5.9,5.9):
    cx,cy=sp(0,side); plat.append(box(cx,cy,7.55,100,2.6,0.5,syaw))
    canopy.append(box(cx,cy,11.6,72,3.4,0.22,syaw))
    for dx in range(-34,38,12):
        px,py=sp(dx,side); posts.append(cyl(px,py,9.6,0.14,3.9,6))
    ex,ey=sp(-6,side); stairs.append(box(ex,ey,4.6,7,3.2,9.2,syaw))  # stair/elevator tower
    ex2,ey2=sp(10,side); stairs.append(box(ex2,ey2,4.6,4,3.2,9.2,syaw))
emit('station_platforms',plat,'concrete'); emit('station_canopy',canopy,'steel')
emit('station_posts',posts,'pole'); emit('station_stairs',stairs,'glass')
hx,hy=sp(-4,-11)
emit('station_hall',[box(hx,hy,2.6,34,9,5.2,syaw)],'white')
emit('station_hall_glass',[box(*sp(-4,-15.6),2.2,30,0.3,3.6,syaw)],'glass')
# EMU600 4 cars on south track (offset -2)
train=[];stripe=[];twin=[];panto=[]
for k in range(4):
    cx,cy=sp(-31+k*20.6,-2)
    train.append(box(cx,cy,9.35,20.0,2.85,3.1,syaw))
    stripe.append(box(cx,cy,8.55,20.05,2.9,0.55,syaw))
    twin.append(box(cx,cy,10.05,19.6,2.9,0.85,syaw))
    if k in (1,2):
        px,py=sp(-31+k*20.6,-2); panto.append(box(px,py,11.35,1.8,1.2,0.18,syaw))
emit('emu600_body',train,'train_silver'); emit('emu600_stripe',stripe,'train_blue')
emit('emu600_windows',twin,'darkglass'); emit('emu600_pantograph',panto,'pole')

# Text signs helper
FONT=None
try: FONT=bpy.data.fonts.load('/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc')
except Exception as e: print('font load fail',e)
def text_sign(name,text,x,y,z,size,yaw,color):
    cu=bpy.data.curves.new(name,'FONT'); cu.body=text; cu.size=size; cu.extrude=0.04; cu.resolution_u=1; cu.bevel_depth=0
    cu.align_x='CENTER'; cu.align_y='CENTER'
    if FONT: cu.font=FONT
    ob=bpy.data.objects.new(name,cu); scene.collection.objects.link(ob)
    # local X = width dir, local Y = world up, local Z = facing dir (yaw is width-axis angle)
    import mathutils
    wx,wy=math.cos(yaw),math.sin(yaw)
    m=mathutils.Matrix(((wx,0,wy,x),(wy,0,-wx,y),(0,1,0,z),(0,0,0,1)))
    ob.matrix_world=m
    m=mat(name+'_mat',color); cu.materials.append(m)
    # sign backing board (lightbox) behind text
    if not name.startswith('mcdonalds'):
        bw=max(2.2,len(text)*size*0.98)
        bx,by=x-math.sin(yaw)*0.18,y+math.cos(yaw)*0.18
        v,f=box(bx,by,z,bw,0.20,size*1.45,yaw)
        board=mesh_obj(name+'_board',v,f,M.get('sign_board') or mat('sign_board',(0.96,0.96,0.94)))
    bpy.context.view_layer.objects.active=ob; ob.select_set(True)
    bpy.ops.object.convert(target='MESH'); ob.select_set(False)
    return ob
text_sign('station_sign','新莊車站',*sp(-4,-16.2),5.6,2.2,syaw,(0.08,0.25,0.55))
for side in (-5.9,5.9):
    px,py=sp(18,side); text_sign(f'platform_sign_{side}','新莊',px,py,10.6,1.1,syaw,(0.08,0.25,0.55))

# Park detailed: OSM polygon (141,372)(243,332)(199,214)(102,256); long axis yaw 71deg, width axis -19deg
pyaw=math.radians(-19); pc,ps=math.cos(pyaw),math.sin(pyaw)
def pp(dx,dy):
    dx,dy=dx*0.78,dy*0.82
    return (172+dx*pc-dy*ps,293+dx*ps+dy*pc)
def pbox(dx,dy,cz,sx,sy,sz,extra=0):
    x,y=pp(dx,dy); return box(x,y,cz,sx,sy,sz,pyaw+extra)
emit('park_pu_path',[pbox(0,18,0.24,90,5,0.08),pbox(-30,0,0.24,5,70,0.08)],'pu_path')
emit('park_wood_deck',[pbox(-38,0,0.35,4,68,0.18),pbox(0,38,0.35,80,4,0.18)],'wood')
# hill + double wide slide + narrow slide + stone steps
hill=[cone(*pp(18,26),0,17,5.2,10)]
emit('park_hill',hill,'grasshill')
slides=[]
for dy in (22,28):
    x,y=pp(2,dy); slides.append(box(x,y,2.6,20,3.4,0.35,pyaw))  # sloped approx via stepped below
slides=[]
for k in range(6):
    slides.append(pbox(12-k*3.2,25,4.6-k*0.78,3.4,7.5,0.32))
    slides.append(pbox(12-k*3.2,33.5,4.6-k*0.78,3.4,2.2,0.32))
emit('park_wide_slide',slides,'slide')
steps=[]
for k in range(9):
    steps.append(pbox(24-k*1.6,18.5,0.5+k*0.55,2.2+0.3*(k%3),2.6,0.5,extra=0.15*(k%2)))
    steps.append(pbox(24-k*1.6,36,0.5+k*0.55,2.0,2.4,0.5))
emit('park_stone_steps',steps,'concrete')
# toddler hills + tunnel
emit('park_toddler_hills',[cone(*pp(-22,-24),0,8,2.6,9),cone(*pp(-6,-28),0,7,2.3,9)],'grasshill')
emit('park_tunnel',[pbox(-14,-26,1.1,7,4.5,2.2)],'yellow_seat')
emit('park_tunnel_opening',[pbox(-14,-28.4,1.0,3.2,0.25,1.8)],'darkglass')
tslides=[]
for k in range(4): tslides.append(pbox(-24-k*2.2,-20,2.0-k*0.45,2.4,2.6,0.28))
emit('park_toddler_slide',tslides,'slide')
# climbing wall + grid frame
climb=[]
for k in range(5): climb.append(pbox(34,8+k*0.01,1.2+k*0.75,0.35,9,1.5))
emit('park_climbing_wall',climb,'pu_path')
frame=[]
for k in range(6):
    frame.append(pbox(38,3+k*1.7,2.2,0.14,0.14,4.4))
for k in range(5):
    frame.append(pbox(38,7.2,0.6+k*0.95,0.14,9.5,0.14))
emit('park_climbing_frame',frame,'steel')
# sandbox + canopy + sand table
emit('park_sandbox',[pbox(-34,14,0.35,13,9,0.7)],'sand')
emit('park_sandbox_canopy',[pbox(-34,14,3.1,14,10,0.18)]+[cyl(*pp(-34+dx,14+dy),1.55,0.12,3.1,6) for dx in (-6,6) for dy in (-4,4)],'white')
# swings SE corner (dx 38, dy -34)
sw_p=[];sw_s=[]
for dx in (30,46):
    for dy in (-38,-30): sw_p.append(cyl(*pp(dx,dy),1.7,0.12,3.4,6))
sw_p.append(pbox(38,-34,3.45,17,0.22,0.22))
emit('park_swing_frame',sw_p,'pole')
emit('park_nest_swing',[cyl(*pp(34,-34),1.0,1.25,0.18,12)],'slide')
emit('park_swing_seats',[pbox(42,-34,0.95,0.55,0.4,0.1),pbox(45,-34,0.95,0.55,0.4,0.1)],'darkglass')
# blackboard wall + 4 yellow seats
emit('park_blackboard',[pbox(-2,12,1.7,15,0.4,3.2)],'blackboard')
emit('park_yellow_seats',[cyl(*pp(-8+k*4.2,7.5),0.45,0.85,0.9,12) for k in range(4)],'yellow_seat')
# pavilion + benches + fitness + portable toilet NW
emit('park_pavilion_roof',[cone(*pp(30,40),3.1,5.5,2.3,8)],'wood')
emit('park_pavilion_posts',[cyl(*pp(30+dx,40+dy),1.55,0.16,3.1,6) for dx in (-3.4,3.4) for dy in (-3.4,3.4)],'wood')
benches=[]
for dx,dy in [(-40,-8),(-18,34),(8,-36),(42,18),(-44,28)]:
    benches.append(pbox(dx,dy,0.55,2.4,0.65,0.14)); benches.append(pbox(dx,dy-0.42,0.95,2.4,0.12,0.7))
emit('park_benches',benches,'wood')
fit=[]
for k in range(4): fit.append(cyl(*pp(-42+k*2.6,40),1.1,0.09,2.2,6))
fit.append(pbox(-38,40,2.2,10.5,0.16,0.16))
emit('park_fitness',fit,'steel')
emit('park_portable_toilet',[pbox(-50,46,1.25,1.3,1.3,2.5),pbox(-48.4,46,1.25,1.3,1.3,2.5)],'pu_path')

# Shops: oriented storefront + sign text, brand colors
BRAND={'星巴克':(0.0,0.44,0.29),'麥當勞':(0.85,0.10,0.10),'摩斯漢堡':(0.75,0.10,0.12),'康是美':(0.95,0.45,0.10),
'屈臣氏':(0.0,0.55,0.60),'7-Eleven':(0.95,0.45,0.05),'全家便利商店':(0.05,0.45,0.25),'路易莎咖啡':(0.10,0.10,0.12),
'迷客夏':(0.45,0.65,0.30),'すき家':(0.85,0.15,0.15),'寶雅':(0.85,0.30,0.55)}
def nearest_road_yaw(x,y):
    best=None;bd=1e18
    for r in d['roads']:
        pts=r['pts']
        for i in range(len(pts)-1):
            mx,my=(pts[i][0]+pts[i+1][0])/2,(pts[i][1]+pts[i+1][1])/2
            dist=(mx-x)**2+(my-y)**2
            if dist<bd: bd=dist;best=(pts[i+1][0]-pts[i][0],pts[i+1][1]-pts[i][1],mx,my)
    dx,dy,mx,my=best
    return math.atan2(my-y,mx-x)  # facing direction toward road
def nearest_facade(x,y,maxd=25):
    best=None;bd=1e18
    for b in d['buildings']:
        pts=b['pts']
        for i in range(len(pts)):
            x1,y1=pts[i];x2,y2=pts[(i+1)%len(pts)]
            dx,dy=x2-x1,y2-y1;L2=dx*dx+dy*dy
            t=0 if L2==0 else max(0,min(1,((x-x1)*dx+(y-y1)*dy)/L2))
            px,py=x1+dx*t,y1+dy*t;dist=math.hypot(x-px,y-py)
            if dist<bd:
                L=math.sqrt(L2) or 1;ex,ey=dx/L,dy/L
                # outward normal: away from building centroid
                cx=sum(q[0] for q in pts)/len(pts);cy=sum(q[1] for q in pts)/len(pts)
                nx,ny=-ey,ex
                if (px+nx-cx)**2+(py+ny-cy)**2<(px-cx)**2+(py-cy)**2: nx,ny=-nx,-ny
                bd=dist;best=(px,py,math.atan2(ey,ex),nx,ny,dist)
    return best if bd<=maxd else None
shop_kinds={'convenience','cafe','fast_food','restaurant','bakery','chemist','supermarket','bank','beverages','bar','photo','clinic','pharmacy','post_office','electronics','bicycle'}
CLOSED={'Warm・窩','貳樓'}
fronts=[];awnings2=[];pole_signs=[]
count=0
for p in d45['pois']:
    if p['kind'] not in shop_kinds or p['name'] in CLOSED: continue
    fac=nearest_facade(p['x'],p['y'],30)
    if not fac:
        print('SHOP SKIPPED no building',p['name']); continue
    px,py,yaw,nx,ny,dist=fac
    fx,fy=px+nx*0.25,py+ny*0.25
    if on_road(fx,fy,0.2):
        print('SHOP SKIPPED facade on road',p['name']); continue
    fronts.append(box(fx,fy,1.7,7.5,0.3,3.4,yaw))
    awnings2.append(box(px+nx*1.0,py+ny*1.0,3.35,8,1.7,0.14,yaw))
    col=BRAND.get(p['name'],(0.16,0.16,0.18))
    if p['name'] in ('康是美',):
        pole_signs.append(cyl(px+nx*3,py+ny*3,4.5,0.18,9,8))
        text_sign(f"sign_{count}",p['name'][:8],px+nx*3,py+ny*3,8.6,1.5,yaw,col)
    else:
        text_sign(f"sign_{count}",p['name'][:8],px+nx*0.45,py+ny*0.45,4.6,1.5,yaw,col)
    count+=1
emit('sign_poles',pole_signs,'pole')
emit('shop_storefronts',fronts,'glass'); emit('shop_awnings2',awnings2,'white')
print('SHOP SIGNS',count)

# Extra surveyed shops: place sign along named road by house-number order (approx), odd/even side
BRAND.update({'麥當勞':(0.85,0.10,0.10),'全聯':(0.05,0.15,0.55),'美廉社':(0.75,0.10,0.55),'八方雲集':(0.90,0.70,0.05),
'Q Burger':(0.95,0.75,0.10),'郵局':(0.0,0.55,0.25),'中油青雲站':(0.85,0.15,0.15),'彩虹雪':(0.95,0.55,0.70),
'波波麗':(0.35,0.75,0.70),'拉亞漢堡':(0.90,0.20,0.10),'Laid Back':(0.15,0.55,0.30),'樂檸漢堡':(0.35,0.22,0.12)})
try:
    shops_extra=json.load(open(os.path.join(os.path.dirname(DATA),'shops_extra.json'))) if 'DATA' in dir() else []
except Exception:
    shops_extra=[]
def road_chain(name):
    segs=[r for r in d['roads'] if r['name']==name]
    if not segs: return None,10
    pts=[]
    for r in segs: pts+=r['pts']
    # principal axis sort
    cx=sum(p[0] for p in pts)/len(pts); cy=sum(p[1] for p in pts)/len(pts)
    # use farthest pair as axis
    a=max(pts,key=lambda p:(p[0]-cx)**2+(p[1]-cy)**2)
    b=max(pts,key=lambda p:(p[0]-a[0])**2+(p[1]-a[1])**2)
    ax,ay=b[0]-a[0],b[1]-a[1]; L=math.hypot(ax,ay) or 1; ax,ay=ax/L,ay/L
    pts=sorted(set((round(p[0],1),round(p[1],1)) for p in pts),key=lambda p:(p[0]-a[0])*ax+(p[1]-a[1])*ay)
    return (pts,ax,ay,L),max(r['width'] for r in segs)
extra_count=0
from collections import defaultdict as _dd
by_road=_dd(list)
for s in shops_extra: by_road[s['road']].append(s)
for road,shops in by_road.items():
    chain,width=road_chain(road)
    if not chain: continue
    pts,ax,ay,L=chain
    nos=[s['no'] for s in shops]; lo,hi=min(nos),max(nos)
    for s in shops:
        frac=0.06+0.88*((s['no']-lo)/max(1,hi-lo))
        # point along sorted pts by arc approx
        idx=min(len(pts)-2,int(frac*(len(pts)-1)))
        x,y=pts[idx]; nx,ny=-ay,ax
        side=1 if s['no']%2 else -1
        placed=False
        for shift in range(0,30,3):
            for sd in (side,-side):
                sx,sy=x+ax*shift+nx*sd*(width/2+3.5),y+ay*shift+ny*sd*(width/2+3.5)
                near_bld=any(min(_seg_dist(sx,sy,b['pts'][i][0],b['pts'][i][1],b['pts'][(i+1)%len(b['pts'])][0],b['pts'][(i+1)%len(b['pts'])][1]) for i in range(len(b['pts'])))<14 for b in d['buildings'])
                if clear_spot(sx,sy) and near_bld:
                    fac=nearest_facade(sx,sy,16)
                    if not fac: continue
                    px,py,yaw,nx,ny,dist=fac
                    col=BRAND.get(s['name'],(0.16,0.16,0.18))
                    text_sign(f"extra_sign_{extra_count}",s['name'][:8],px+nx*0.45,py+ny*0.45,4.4,1.25,yaw,col)
                    extra_count+=1; placed=True; break
            if placed: break
print('EXTRA SHOP SIGNS',extra_count)

# Starbucks outdoor tables + umbrellas; McDonald drive-through hint
sb=[p for p in d45['pois'] if p['name']=='星巴克']
if sb:
    x,y=sb[0]['x'],sb[0]['y']; tabs=[];umbs=[]
    for dx,dy in [(-7,-5),(-3,-7),(2,-7),(6,-5)]:
        tabs.append(cyl(x+dx,y+dy,0.75,0.55,0.08,10)); umbs.append(cone(x+dx,y+dy,2.0,1.5,0.7,8))
    emit('starbucks_tables',tabs,'white'); emit('starbucks_umbrellas',umbs,'canopy')
print('DETAIL DONE')



# Stage 5: street lights along major roads
poles=[];lamps=[];trees_t=[];trees_c=[]
for r in d['roads']:
    if r['width']<10: continue
    pts=r['pts'];acc=random.uniform(0,15)
    for i in range(len(pts)-1):
        x1,y1=pts[i];x2,y2=pts[i+1];L=math.hypot(x2-x1,y2-y1)
        if L==0: continue
        dx,dy=(x2-x1)/L,(y2-y1)/L;nx,ny=-dy,dx;t=acc
        while t<L:
            side=1 if int((x1+t*dx)//30)%2==0 else -1
            px,py=x1+dx*t+nx*side*(r['width']/2+1.6),y1+dy*t+ny*side*(r['width']/2+1.6)
            if clear_spot(px,py):
                poles.append(cyl(px,py,4.5,0.14,9.0,6))
                lamps.append(box(px-nx*side*1.4,py-ny*side*1.4,9.0,2.6,0.35,0.18,math.atan2(ny,nx)))
            # street tree offset opposite, sparser
            if random.random()<0.55:
                tx,ty=x1+dx*t-nx*side*(r['width']/2+1.8),y1+dy*t-ny*side*(r['width']/2+1.8)
                if clear_spot(tx,ty):
                    trees_t.append(cyl(tx,ty,1.4,0.18,2.8,6)); trees_c.append(cone(tx,ty,2.6,2.0,3.6,7))
            t+=30
        acc=t-L
# park trees: rejection-sample inside actual park polygons, >=4m from edge, off roads
placed=0; tries=0
park_polys=[]
for p in d['parks']:
    pts=p['pts'][:-1] if p['pts'][0]==p['pts'][-1] else p['pts']
    park_polys += [pts]*(6 if p.get('name')=='關新公園' else 1)
while placed<110 and tries<4000:
    tries+=1
    pts=random.choice(park_polys)
    xs=[q[0] for q in pts]; ys=[q[1] for q in pts]
    tx,ty=random.uniform(min(xs),max(xs)),random.uniform(min(ys),max(ys))
    if not in_poly(tx,ty,pts): continue
    if min(_seg_dist(tx,ty,pts[i][0],pts[i][1],pts[(i+1)%len(pts)][0],pts[(i+1)%len(pts)][1]) for i in range(len(pts)))<4: continue
    if on_road(tx,ty,0.3): continue
    trees_t.append(cyl(tx,ty,1.6,0.22,3.2,6)); trees_c.append(cone(tx,ty,3.0,2.6,4.4,7)); placed+=1
print('PARK TREES',placed)
emit('light_poles',poles,'pole'); emit('light_heads',lamps,'lamp')
emit('tree_trunks',trees_t,'trunk'); emit('tree_canopies',trees_c,'canopy')

# Stage 5: traffic signals at major intersections + crosswalks at all intersections
signals=[(it[0],it[1],0.9) for it in INTER if it[4]]
sig_p=[];sig_r=[];sig_a=[];sig_g=[]
for x,y,_ in signals:
    for sx,sy in [(12,12),(-12,-12),(-12,12),(12,-12)]:
        k=1.0
        while k<2.6 and not clear_spot(x+sx*k,y+sy*k): k+=0.15
        if k>=2.6: continue
        sx,sy=sx*k,sy*k
        sig_p.append(cyl(x+sx,y+sy,3.0,0.16,6.0,6))
        sig_p.append(box(x+sx*0.55,y+sy,6.0,abs(sx)*0.9,0.22,0.22))
        hx,hy=x+sx*0.25,y+sy
        sig_r.append(cyl(hx-0.45,hy,5.55,0.17,0.2,8)); sig_a.append(cyl(hx,hy,5.55,0.17,0.2,8)); sig_g.append(cyl(hx+0.45,hy,5.55,0.17,0.2,8))
emit('signal_poles',sig_p,'pole'); emit('signal_red',sig_r,'red'); emit('signal_amber',sig_a,'amber'); emit('signal_green',sig_g,'green')
print('SIGNALS at',len(signals),'intersections')
# crosswalks: on each arm of each intersection (roads >=8m), stripes across carriageway
cw=[]; cw_count=0
for ix,iy,rids,maxw,sig in INTER:
    if maxw<8: continue
    arms=set()
    for r in d['roads']:
        if r['width']<8: continue
        pts=r['pts']
        for i in range(len(pts)-1):
            if _seg_dist(ix,iy,pts[i][0],pts[i][1],pts[i+1][0],pts[i+1][1])>2: continue
            for (ax,ay) in (pts[i],pts[i+1]):
                dx,dy=ax-ix,ay-iy; L=math.hypot(dx,dy)
                if L<8: continue
                ang=round(math.degrees(math.atan2(dy,dx))/15)*15
                if ang in arms: continue
                arms.add(ang)
                ux,uy=dx/L,dy/L; nx,ny=-uy,ux
                dist=maxw/2+3.2
                cx,cy=ix+ux*dist,iy+uy*dist
                if on_road(cx,cy,-r['width']/2+1): pass
                n=max(3,int(r['width']/1.4))
                for k in range(n):
                    off=(k-(n-1)/2)*1.4
                    cw.append(box(cx+nx*off,cy+ny*off,0.24,2.8,0.55,0.03,math.atan2(uy,ux)))
                cw_count+=1
emit('crosswalks',cw,'white')
print('CROSSWALKS',cw_count,'arms')

# Stage 5: parked cars along Guanxin/Guangfu edges
car_cols=[(0.85,0.85,0.87),(0.15,0.15,0.17),(0.65,0.12,0.12),(0.15,0.30,0.65),(0.45,0.47,0.50)]
car_mats=[mat(f'car{i}',c) for i,c in enumerate(car_cols)]
car_items=[[] for _ in car_cols]; cabins=[]
for r in d['roads']:
    if r['name'] not in ('關新路','光復路一段','關新東路','關新北路'): continue
    pts=r['pts']
    for i in range(len(pts)-1):
        x1,y1=pts[i];x2,y2=pts[i+1];L=math.hypot(x2-x1,y2-y1)
        if L<12: continue
        dx,dy=(x2-x1)/L,(y2-y1)/L;nx,ny=-dy,dx;yaw=math.atan2(dy,dx);t=6
        while t<L-4:
            if random.random()<0.5:
                side=random.choice([-1,1])
                px,py=x1+dx*t+nx*side*(r['width']/2-1.4),y1+dy*t+ny*side*(r['width']/2-1.4)
                if any(math.hypot(px-ix,py-iy)<16 for ix,iy,*_ in INTER): t+=7.5; continue
                # no median parking: skip if another carriageway lies just beyond this edge
                if on_road(px+nx*side*7,py+ny*side*7,-2): t+=7.5; continue
                ci=random.randrange(len(car_cols))
                car_items[ci].append(box(px,py,0.55,4.5,1.85,0.75,yaw))
                cabins.append(box(px,py,1.12,2.3,1.7,0.55,yaw))
            t+=7.5
for i,items in enumerate(car_items):
    if items:
        v,f=merge(items); mesh_obj(f'parked_cars_{i}',v,f,car_mats[i])
emit('car_cabins',cabins,'glass')

# Stage 5: YouBike docks, utility boxes, hydrants, bus shelter
docks=[]
for cx,cy in [(43,170),(157,386)]:
    # shift dock row until every dock is off the carriageway
    for shift in range(0,40):
        cand=[(cx+k*1.1-shift*0.7,cy+shift*0.7) for k in range(14)]
        if all(clear_spot(x,y) for x,y in cand): break
    for x,y in cand: docks.append(box(x,y,0.5,0.18,0.7,1.0,0.5))
emit('youbike_docks',docks,'pole')
util=[];hyd=[]
for _ in range(36):
    for _try in range(20):
        p=random.choice(d45['pois']); ux,uy=p['x']+random.uniform(-8,8),p['y']+random.uniform(-8,8)
        if clear_spot(ux,uy): util.append(box(ux,uy,0.65,1.3,0.8,1.3,random.uniform(0,3))); break
for x,y,_ in signals:
    for ox,oy in [(9,-9),(-9,9),(9,9),(-9,-9)]:
        if clear_spot(x+ox,y+oy): hyd.append(cyl(x+ox,y+oy,0.4,0.22,0.8,8)); break
emit('utility_boxes',util,'green'); emit('hydrants',hyd,'red')
emit('bus_shelter',[box(419,532,2.6,9,2.2,0.18,0.2),cyl(415,532,1.3,0.12,2.6,6),cyl(423,533,1.3,0.12,2.6,6)],'glass')
print('STAGE45 pois',len(d45['pois']),'lights',len(poles),'trees',len(trees_t),'cars',sum(len(c) for c in car_items))


# ---- Street-view detail layer (2026-12-14 survey) ----
M['median_grass']=mat('median_grass',(0.35,0.62,0.32)); M['curb_red']=mat('curb_red',(0.80,0.12,0.10))
M['curb_yellow']=mat('curb_yellow',(0.95,0.78,0.10)); M['sign_board']=mat('sign_board',(0.96,0.96,0.94))
M['sign_dark']=mat('sign_dark',(0.14,0.14,0.16)); M['scooter']=mat('scooter',(0.20,0.20,0.24))
M['palm']=mat('palm',(0.25,0.55,0.28)); M['ac_unit']=mat('ac_unit',(0.82,0.83,0.84))
M['shutter']=mat('shutter',(0.55,0.58,0.62)); M['mirror_orange']=mat('mirror_orange',(0.95,0.45,0.08))
M['road_sign_green']=mat('road_sign_green',(0.05,0.45,0.28))

def road_pts(name):
    segs=[r for r in d['roads'] if r['name']==name]
    return segs
def along(pts,step,offset=0):
    out=[];acc=step/2
    for i in range(len(pts)-1):
        x1,y1=pts[i];x2,y2=pts[i+1];L=math.hypot(x2-x1,y2-y1)
        if L==0: continue
        dx,dy=(x2-x1)/L,(y2-y1)/L;nx,ny=-dy,dx;t=acc
        while t<L:
            out.append((x1+dx*t+nx*offset,y1+dy*t+ny*offset,math.atan2(dy,dx)))
            t+=step
        acc=t-L
    return out

# Guanxin Rd median: grass strip between the two one-way carriageways
gx=[r for r in d['roads'] if r['name']=='關新路' and len(r['pts'])>10]
median=[];median_base=[];median_curb=[];median_trees_t=[];median_trees_c=[]
if gx:
    main=max(gx,key=lambda r:len(r['pts']))
    # offset toward the other carriageway (west side): try both, pick side with road nearby
    side=7.6
    for cand in (7.6,-7.6):
        test=offset_pts(main['pts'],cand*2)
        if on_road(test[len(test)//2][0],test[len(test)//2][1],-2): side=cand; break
    mpts=offset_pts(main['pts'],side)
    median.append(ribbon(mpts,1.45,0.30))
    median_base.append(ribbon(mpts,3.6,0.20))
    for x,y,yaw in along(mpts,14):
        median_curb.append(box(x,y,0.22,2.6,3.1,0.28,yaw))
    for x,y,yaw in along(mpts,21):
        median_trees_t.append(cyl(x,y,1.2,0.14,2.4,6)); median_trees_c.append(cone(x,y,2.2,1.5,2.8,7))
emit('guanxin_median_base',median_base,'concrete'); emit('guanxin_median',median,'median_grass'); emit('guanxin_median_curb',median_curb,'concrete')
emit('median_tree_trunks',median_trees_t,'trunk'); emit('median_tree_canopies',median_trees_c,'canopy')

# Curb red lines near intersections, yellow lines along park-side roads
red_lines=[];yellow_lines=[]
for ix,iy,rids,maxw,sig in INTER:
    if maxw<10: continue
    for r in d['roads']:
        if r['width']<8: continue
        pts=r['pts']
        for i in range(len(pts)-1):
            if _seg_dist(ix,iy,pts[i][0],pts[i][1],pts[i+1][0],pts[i+1][1])>2: continue
            for ax,ay in (pts[i],pts[i+1]):
                dx,dy=ax-ix,ay-iy;L=math.hypot(dx,dy)
                if L<10: continue
                ux,uy=dx/L,dy/L;nx,ny=-uy,ux
                for sd in (-1,1):
                    cx,cy=ix+ux*9+nx*sd*(r['width']/2+0.25),iy+uy*9+ny*sd*(r['width']/2+0.25)
                    red_lines.append(box(cx,cy,0.26,11,0.28,0.05,math.atan2(uy,ux)))
for name in ('關新北路','關新二街','關新西街'):
    for r in road_pts(name):
        for sd in (-1,1):
            yellow_lines.append(ribbon(offset_pts(r['pts'],sd*(r['width']/2+0.25)),0.14,0.25))
emit('curb_red_lines',red_lines,'curb_red'); emit('curb_yellow_lines',yellow_lines,'curb_yellow')

# Parking bay markings + scooter rows along major roads
bay_lines=[];scooters=[];scooter_seats=[]
for r in d['roads']:
    if r['name'] not in ('關新路','關新東路','關新北路','關東路','新莊街','光復路一段'): continue
    for sd in (-1,1):
        for x,y,yaw in along(r['pts'],6.2,sd*(r['width']/2-1.1)):
            if any(math.hypot(x-ix,y-iy)<15 for ix,iy,*_ in INTER): continue
            if random.random()<0.75:
                bay_lines.append(box(x,y,0.24,0.16,2.2,0.03,yaw))
    # scooter rows on sidewalk edge
    for sd in (-1,1):
        for x,y,yaw in along(r['pts'],26,sd*(r['width']/2+2.0)):
            if any(math.hypot(x-ix,y-iy)<13 for ix,iy,*_ in INTER): continue
            if not clear_spot(x,y): continue
            for k in range(random.randint(2,5)):
                sx=x+math.cos(yaw)*k*0.85; sy=y+math.sin(yaw)*k*0.85
                if not clear_spot(sx,sy): continue
                scooters.append(box(sx,sy,0.55,0.55,1.75,0.75,yaw+math.pi/2))
                scooter_seats.append(box(sx,sy,0.98,0.42,0.95,0.16,yaw+math.pi/2))
emit('parking_bay_lines',bay_lines,'white'); emit('scooters',scooters,'scooter'); emit('scooter_seats',scooter_seats,'sign_dark')
print('SCOOTERS',len(scooters))

# Utility poles + transformers + wires on old streets
pole_items=[];wire_items=[];transformers=[]
for name in ('新莊街','關新西街'):
    for r in road_pts(name):
        prev=None
        for x,y,yaw in along(r['pts'],34,r['width']/2+1.2):
            if not clear_spot(x,y): prev=None; continue
            pole_items.append(cyl(x,y,4.5,0.22,9.0,8))
            pole_items.append(box(x,y,8.4,0.18,2.4,0.18,yaw))
            pole_items.append(box(x,y,0.5,0.55,0.55,1.0,yaw))  # yellow-black base approx
            if random.random()<0.45: transformers.append(cyl(x+0.7,y,7.3,0.55,1.5,10))
            if prev:
                mx,my=(x+prev[0])/2,(y+prev[1])/2; L=math.hypot(x-prev[0],y-prev[1])
                wyaw=math.atan2(y-prev[1],x-prev[0])
                for dz,off in ((8.7,0),(8.3,0.5),(7.9,-0.5)):
                    wire_items.append(box(mx-math.sin(wyaw)*off,my+math.cos(wyaw)*off,dz,L,0.045,0.045,wyaw))
            prev=(x,y)
emit('utility_poles',pole_items,'pole'); emit('utility_wires',wire_items,'sign_dark'); emit('transformers',transformers,'utility_green' if 'utility_green' in M else 'pole')
print('UTILITY POLES',len(pole_items)//3)

# Arcade columns along Guanxin East/North + Guangfu shop sides
columns=[]
for name in ('關新東路','關新北路','光復路一段'):
    for r in road_pts(name):
        for sd in (-1,1):
            for x,y,yaw in along(r['pts'],7.5,sd*(r['width']/2+3.4)):
                if clear_spot(x,y) and random.random()<0.8:
                    columns.append(box(x,y,2.1,0.55,0.55,4.2,yaw))
emit('arcade_columns',columns,'concrete')

# AC outdoor units + roller shutters on low old buildings (west / old street)
ac=[];shutters=[]
for b in d['buildings']:
    pts=b['pts']; cx=sum(p[0] for p in pts)/len(pts); cy=sum(p[1] for p in pts)/len(pts)
    if cx>60 and cy>120: continue  # old/west texture mainly
    lv=b.get('levels'); lv=int(lv) if str(lv).isdigit() else 9
    if lv>7: continue
    for k in range(random.randint(1,4)):
        ac.append(box(cx+random.uniform(-4,4),cy+random.uniform(-4,4),random.uniform(2.5,7),0.95,0.35,0.7,random.uniform(0,3)))
    if random.random()<0.6:
        shutters.append(box(cx,cy,1.5,3.6,0.18,3.0,random.uniform(0,3)))
emit('ac_units',ac,'ac_unit'); emit('roller_shutters',shutters,'shutter')

# Road name signs (green) + stop lines + lane arrows at signal intersections
name_signs=[];stop_lines=[];arrows=[]
for ix,iy,rids,maxw,sig in INTER:
    if not sig: continue
    for sx,sy in [(13,13),(-13,-13)]:
        if clear_spot(ix+sx,iy+sy):
            name_signs.append(cyl(ix+sx,iy+sy,1.6,0.07,3.2,6))
            name_signs.append(box(ix+sx,iy+sy,3.1,2.2,0.12,0.55,0.6))
    for r in d['roads']:
        if r['width']<10: continue
        pts=r['pts']
        for i in range(len(pts)-1):
            if _seg_dist(ix,iy,pts[i][0],pts[i][1],pts[i+1][0],pts[i+1][1])>2: continue
            for ax,ay in (pts[i],pts[i+1]):
                dx,dy=ax-ix,ay-iy;L=math.hypot(dx,dy)
                if L<12: continue
                ux,uy=dx/L,dy/L
                cx,cy=ix+ux*(maxw/2+6.5),iy+uy*(maxw/2+6.5)
                stop_lines.append(box(cx,cy,0.25,0.45,r['width']*0.42,0.03,math.atan2(uy,ux)))
                axx,ayy=ix+ux*(maxw/2+11),iy+uy*(maxw/2+11)
                arrows.append(box(axx,ayy,0.25,3.2,0.55,0.03,math.atan2(uy,ux)))
                arrows.append(box(axx-ux*1.4,ayy-uy*1.4,0.25,1.1,1.5,0.03,math.atan2(uy,ux)))
emit('road_name_signs',name_signs,'road_sign_green'); emit('stop_lines',stop_lines,'white'); emit('lane_arrows',arrows,'white')

# Bus stop signs on Guanxin Rd + convex mirrors on narrow streets
bus_signs=[]
for r in road_pts('關新路'):
    for x,y,yaw in along(r['pts'],150,r['width']/2+2.2):
        if clear_spot(x,y):
            bus_signs.append(cyl(x,y,1.5,0.07,3.0,6)); bus_signs.append(box(x,y,2.7,0.12,0.85,1.15,yaw))
emit('bus_stop_signs',bus_signs,'curb_yellow')
mirrors=[]
for name in ('關新西街','新莊街'):
    for r in road_pts(name):
        for x,y,yaw in along(r['pts'],85,r['width']/2+1.0):
            if clear_spot(x,y):
                mirrors.append(cyl(x,y,1.5,0.07,3.0,6)); mirrors.append(cyl(x,y,3.1,0.55,0.12,14))
emit('convex_mirrors',mirrors,'mirror_orange')

# Palm trees along Guanxin 2nd St park side
palm_t=[];palm_c=[]
for r in road_pts('關新二街'):
    for sd in (-1,1):
        for x,y,yaw in along(r['pts'],15,sd*(r['width']/2+4.5)):
            # park side only: inside park polygon
            if in_poly(x,y,[(141.42,372.2),(243.26,332.06),(199.21,214.19),(101.76,255.76)]):
                palm_t.append(cyl(x,y,2.6,0.20,5.2,7))
                for k in range(6):
                    ang=k*math.pi/3
                    palm_c.append(box(x+math.cos(ang)*1.5,y+math.sin(ang)*1.5,5.6,3.2,0.5,0.12,ang))
emit('palm_trunks',palm_t,'trunk'); emit('palm_fronds',palm_c,'palm')
print('PALMS',len(palm_t))

# Landmark sign structures: McDonald's pole, Poya vertical banner, Starbucks curved glass, PX Mart volume
lm=[]
mc=[p for p in d45['pois'] if '麥當勞' in p['name']]
# McDonald may not be in OSM POIs; use surveyed approx near Guanxin Rd south (108,205) fallback
mx,my=(mc[0]['x'],mc[0]['y']) if mc else (104,198)
lm.append(cyl(mx-9,my-6,5.5,0.28,11,8))
emit('mcdonalds_pole',lm,'pole')
text_sign('mcdonalds_M','M',mx-9,my-6,11.6,3.2,0.9,(0.95,0.78,0.10))
emit('mcdonalds_M_board',[box(mx-9,my-6,11.6,4.4,0.35,4.4,0.9)],'red')
sb=[p for p in d45['pois'] if p['name']=='星巴克']
if sb:
    x,y=sb[0]['x'],sb[0]['y']
    emit('starbucks_curved_glass',[cyl(x-4,y-4,2.6,7.5,5.2,18)],'glass')
    emit('starbucks_roof_rail',[cyl(x-4,y-4,5.5,7.7,0.35,18)],'steel')
print('STREET DETAIL DONE')


# Road hole fill: only sharp-bend vertices get a flat fan disc (full discs looked like black blobs in gz)
fill=[]
for r in d['roads']:
    z=0.145+r['width']*0.002
    pts=r['pts']
    for i in range(1,len(pts)-1):
        ax,ay=pts[i][0]-pts[i-1][0],pts[i][1]-pts[i-1][1]
        bx,by=pts[i+1][0]-pts[i][0],pts[i+1][1]-pts[i][1]
        la,lb=math.hypot(ax,ay),math.hypot(bx,by)
        if la<1e-6 or lb<1e-6: continue
        cosang=(ax*bx+ay*by)/(la*lb)
        if cosang<0.86:  # bend > ~30 degrees
            cx,cy=pts[i]; rad=r['width']/2; n=12
            verts=[(cx,cy,z)]+[(cx+rad*math.cos(2*math.pi*k/n),cy+rad*math.sin(2*math.pi*k/n),z) for k in range(n)]
            faces=[(0,1+k,1+(k+1)%n) for k in range(n)]  # CCW from above: normal +Z (was CW, black in gz)
            fill.append((verts,faces))
emit('road_hole_fill',fill,'asphalt')
print('HOLE FILL discs',len(fill))

# Infill townhouses where OSM footprints are missing (west old settlement etc.)
infill=[];infill_roofs=[];infill_cols=[];placed_pts=[]
for r in d['roads']:
    if r['width']<7: continue
    for x,y,yaw in along(r['pts'],24.0):
        for sd in (1,-1):
            nx,ny=-math.sin(yaw),math.cos(yaw)
            bx,by=x+nx*sd*(r['width']/2+9),y+ny*sd*(r['width']/2+9)
            if bx>180 or bx<-380 or by<-120 or by>700: continue
            if on_road(bx,by,4) or in_building(bx,by): continue
            if any(math.hypot(bx-sum(q[0] for q in b['pts'])/len(b['pts']),by-sum(q[1] for q in b['pts'])/len(b['pts']))<30 for b in d['buildings']): continue
            if any(in_poly(bx,by,pk['pts']) for pk in d['parks']): continue
            if any(math.hypot(bx-px,by-py)<22 for px,py in placed_pts): continue
            if any(math.hypot(bx-p['x'],by-p['y'])<8 for p in d45['pois']): continue
            h=random.choice([9.6,12.8,12.8,16.0])
            infill.append(box(bx,by,h/2,11,10,h,yaw))
            infill_roofs.append(box(bx,by,h+0.15,11.2,10.2,0.3,yaw))
            infill_cols.append((bx,by,h/2,11.0,10.0,h,yaw))
            placed_pts.append((bx,by))
emit('infill_buildings',infill,'building'); emit('infill_roofs',infill_roofs,'roof')
print('INFILL BUILDINGS',len(infill))

# Sync infill collision boxes into guanxin_city/model.sdf so physics matches visual
import re as _re
_sdf_path=os.path.join(OUTDIR,'src','guanxin_sim','models','guanxin_city','model.sdf')
_sdf_txt=open(_sdf_path,encoding='utf-8').read()
_begin='<!-- INFILL_COLLISIONS_BEGIN -->'
_end='<!-- INFILL_COLLISIONS_END -->'
if _begin not in _sdf_txt or _end not in _sdf_txt:
    raise RuntimeError(f'Missing infill collision markers in {_sdf_path}')
_col_lines=[
    f'      <collision name="infill_{i}"><pose>{bx:.2f} {by:.2f} {cz:.2f} 0 0 {yaw:.4f}</pose><geometry><box><size>{sx:.1f} {sy:.1f} {sz:.2f}</size></box></geometry></collision>'
    for i,(bx,by,cz,sx,sy,sz,yaw) in enumerate(infill_cols)
]
_block=_begin+'\n'+'\n'.join(_col_lines)+'\n      '+_end
_sdf_new=_re.sub(_re.escape(_begin)+r'.*?'+_re.escape(_end),_block,_sdf_txt,flags=_re.DOTALL)
open(_sdf_path,'w',encoding='utf-8').write(_sdf_new)
print('INFILL COLLISIONS WRITTEN',len(infill_cols))

# stats
tris=sum(len(o.data.polygons) for o in scene.objects if o.type=='MESH')
print('OBJECTS',len(scene.objects),'POLYGONS',tris,'ROADS',len(d['roads']))

bpy.ops.wm.save_as_mainfile(filepath=OUTDIR+'/guanxin_stage46.blend')
bpy.ops.export_scene.gltf(filepath=OUTDIR+'/src/guanxin_sim/models/guanxin_city/meshes/visual.glb',export_format='GLB',export_yup=True,export_apply=True)

print('DONE')
# No render here: BLENDER_WORKBENCH needs EGL and dies silently headless
# (verified clean-room 2026-12-14: .blend/GLB written, god-view PNG missing).
# Renders (Cycles CPU): blender -b guanxin_stage46.blend -P scripts/render_stage46.py
