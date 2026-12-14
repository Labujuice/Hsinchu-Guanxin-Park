import bpy, json, math, os
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA=os.path.join(ROOT,'data','stage2_data.json')
OUTDIR=ROOT
os.makedirs(OUTDIR+'/src/guanxin_sim/models/guanxin_city/meshes',exist_ok=True)
d=json.load(open(DATA))

bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene
scene.unit_settings.system='METRIC'; scene.unit_settings.scale_length=1.0

def mat(name,color):
    m=bpy.data.materials.new(name); m.use_nodes=True
    bsdf=m.node_tree.nodes['Principled BSDF']
    bsdf.inputs['Base Color'].default_value=(*color,1)
    bsdf.inputs['Roughness'].default_value=0.95
    return m
M={'asphalt':mat('asphalt',(0.05,0.05,0.06)),'sidewalk':mat('sidewalk',(0.62,0.62,0.60)),
   'ground':mat('ground',(0.42,0.48,0.38)),'park':mat('park',(0.35,0.62,0.35)),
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
    if len(pts)>=3: items.append(([(x,y,0.05) for x,y in pts],[tuple(range(len(pts)))]))
v,f=merge(items); mesh_obj('parks',v,f,M['park'])
# buildings extruded: walls + roof, height from levels or estimate
def area(pts):
    return abs(sum(pts[i][0]*pts[(i+1)%len(pts)][1]-pts[(i+1)%len(pts)][0]*pts[i][1] for i in range(len(pts))))/2
walls=[];roofs=[];towers=[];manifest=[]
for it in d['buildings']:
    pts=it['pts']
    if pts[0]==pts[-1]: pts=pts[:-1]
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
    roofs.append(([(x,y,h) for x,y in pts],[tuple(range(n))]))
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
sw=[ribbon(r['pts'],r['width']/2+2.5,0.12) for r in d['roads'] if r['width']>=8]
v,f=merge(sw); mesh_obj('sidewalks',v,f,M['sidewalk'])
# asphalt
asp=[ribbon(r['pts'],r['width']/2,0.16) for r in d['roads']]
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
    faces=[(0,1,2,3),(4,7,6,5),(0,4,5,1),(1,5,6,2),(2,6,7,3),(3,7,4,0)]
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

# Stage 4: elevated railway viaduct + pillars + rails
deck=[];pillars=[];rails=[]
for pts in d45['rail']:
    deck.append(ribbon(pts,4.5,8.0))
    rails.append(ribbon(pts,0.75,8.25))
    acc=0
    for i in range(len(pts)-1):
        x1,y1=pts[i];x2,y2=pts[i+1];L=math.hypot(x2-x1,y2-y1);acc+=L
        if acc>25:
            acc=0; pillars.append(cyl(x2,y2,4.0,1.1,8.0))
emit('rail_viaduct',deck,'concrete'); emit('rail_pillars',pillars,'concrete'); emit('rail_track',rails,'rail')
# station platforms + canopy
plat=[];canopy=[];posts=[]
for pts in d45['platforms']:
    p=pts[:-1] if pts[0]==pts[-1] else pts
    if len(p)<3: continue
    cx=sum(q[0] for q in p)/len(p);cy=sum(q[1] for q in p)/len(p)
    plat.append(([(x,y,1.1) for x,y in p],[tuple(range(len(p)))]))
    canopy.append(box(cx,cy,5.2,70,7,0.3,math.radians(12)))
    for dx in range(-30,35,10): posts.append(cyl(cx+dx,cy,3.1,0.18,4.2))
emit('station_platforms',plat,'concrete'); emit('station_canopy',canopy,'glass'); emit('station_posts',posts,'pole')

# Stage 4: Guanxin Park facilities (center approx 165,309)
paths=[box(165,309,0.22,95,4,0.08,math.radians(28)),box(165,309,0.22,4,80,0.08,math.radians(28))]
emit('park_paths',paths,'path')
play=[box(140,335,1.2,14,10,2.4,0.5),box(150,322,0.7,10,3,0.25,0.5),cone(185,285,0,7,3.2),cyl(120,290,1.6,4.5,0.25)]
emit('park_playground',play,'slide')
emit('park_pavilion',[cone(195,340,3.0,5,2.2),cyl(195,340,1.5,0.25,3.0)],'concrete')

# Stage 4: shop sign boards + awnings at POIs (colored, no brand text)
sign_cols=[(0.85,0.25,0.20),(0.15,0.45,0.80),(0.10,0.65,0.35),(0.95,0.70,0.12),(0.55,0.30,0.75)]
sign_mats=[mat(f'sign{i}',c) for i,c in enumerate(sign_cols)]
sign_items=[[] for _ in sign_cols]; awnings=[]
shop_kinds={'convenience','cafe','fast_food','restaurant','bakery','chemist','supermarket','bank','beverages','bar','photo'}
for i,p in enumerate(d45['pois']):
    if p['kind'] not in shop_kinds: continue
    yaw=random.uniform(0,3.14)
    sign_items[i%len(sign_cols)].append(box(p['x'],p['y'],4.2,6,0.35,1.1,yaw))
    awnings.append(box(p['x'],p['y'],3.1,6.5,1.6,0.12,yaw))
for i,items in enumerate(sign_items):
    if items:
        v,f=merge(items); mesh_obj(f'shop_signs_{i}',v,f,sign_mats[i])
emit('shop_awnings',awnings,'white')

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
            poles.append(cyl(px,py,4.5,0.14,9.0,6))
            lamps.append(box(px-nx*side*1.4,py-ny*side*1.4,9.0,2.6,0.35,0.18,math.atan2(ny,nx)))
            # street tree offset opposite, sparser
            if random.random()<0.55:
                tx,ty=x1+dx*t-nx*side*(r['width']/2+1.8),y1+dy*t-ny*side*(r['width']/2+1.8)
                trees_t.append(cyl(tx,ty,1.4,0.18,2.8,6)); trees_c.append(cone(tx,ty,2.6,2.0,3.6,7))
            t+=30
        acc=t-L
# park trees
for _ in range(46):
    tx,ty=165+random.uniform(-48,48),309+random.uniform(-42,42)
    trees_t.append(cyl(tx,ty,1.6,0.22,3.2,6)); trees_c.append(cone(tx,ty,3.0,2.6,4.4,7))
emit('light_poles',poles,'pole'); emit('light_heads',lamps,'lamp')
emit('tree_trunks',trees_t,'trunk'); emit('tree_canopies',trees_c,'canopy')

# Stage 5: traffic signals at key intersections
signals=[(0,0,0.9),(-250,111,0.9),(478,-182,0.9),(280,523,0.9),(150,285,0.9),(95,180,0.9)]
sig_p=[];sig_r=[];sig_a=[];sig_g=[]
for x,y,_ in signals:
    for sx,sy in [(12,12),(-12,-12)]:
        sig_p.append(cyl(x+sx,y+sy,3.0,0.16,6.0,6))
        sig_p.append(box(x+sx*0.55,y+sy,6.0,abs(sx)*0.9,0.22,0.22))
        hx,hy=x+sx*0.25,y+sy
        sig_r.append(cyl(hx-0.45,hy,5.55,0.17,0.2,8)); sig_a.append(cyl(hx,hy,5.55,0.17,0.2,8)); sig_g.append(cyl(hx+0.45,hy,5.55,0.17,0.2,8))
emit('signal_poles',sig_p,'pole'); emit('signal_red',sig_r,'red'); emit('signal_amber',sig_a,'amber'); emit('signal_green',sig_g,'green')

# Stage 5: crosswalks at key intersections
cw=[]
for x,y,_ in signals:
    for k in range(-3,4):
        cw.append(box(x+k*1.6,y+14,0.21,0.8,4.5,0.03))
        cw.append(box(x+k*1.6,y-14,0.21,0.8,4.5,0.03))
emit('crosswalks',cw,'white')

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
    for k in range(14): docks.append(box(cx+k*1.1,cy,0.5,0.18,0.7,1.0,0.5))
emit('youbike_docks',docks,'pole')
util=[];hyd=[]
for _ in range(36):
    p=random.choice(d45['pois']); util.append(box(p['x']+random.uniform(-6,6),p['y']+random.uniform(-6,6),0.65,1.3,0.8,1.3,random.uniform(0,3)))
for x,y,_ in signals: hyd.append(cyl(x+9,y-9,0.4,0.22,0.8,8))
emit('utility_boxes',util,'green'); emit('hydrants',hyd,'red')
emit('bus_shelter',[box(419,532,2.6,9,2.2,0.18,0.2),cyl(415,532,1.3,0.12,2.6,6),cyl(423,533,1.3,0.12,2.6,6)],'glass')
print('STAGE45 pois',len(d45['pois']),'lights',len(poles),'trees',len(trees_t),'cars',sum(len(c) for c in car_items))

# stats
tris=sum(len(o.data.polygons) for o in scene.objects if o.type=='MESH')
print('OBJECTS',len(scene.objects),'POLYGONS',tris,'ROADS',len(d['roads']))

bpy.ops.wm.save_as_mainfile(filepath=OUTDIR+'/guanxin_stage45.blend')
bpy.ops.export_scene.gltf(filepath=OUTDIR+'/src/guanxin_sim/models/guanxin_city/meshes/visual.glb',export_format='GLB',export_yup=True,export_apply=True)

# top-down ortho render (workbench, headless-safe)
cam=bpy.data.cameras.new('top'); cam.type='ORTHO'; cam.ortho_scale=1350; cam.clip_end=3000
co=bpy.data.objects.new('top',cam); scene.collection.objects.link(co)
co.location=(170,300,1200); co.rotation_euler=(0,0,0)
scene.camera=co
scene.render.engine='BLENDER_WORKBENCH'
scene.display.shading.light='FLAT'; scene.display.shading.color_type='MATERIAL'
scene.render.resolution_x=1400; scene.render.resolution_y=1400
scene.render.filepath=OUTDIR+'/stage45_god_view.png'
bpy.ops.render.render(write_still=True)
print('DONE')
