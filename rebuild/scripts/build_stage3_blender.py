import bpy, json, math, os
DATA='/home/hatch/workspace/goals/blender/hidden_files/stage2_data.json'
OUTDIR='/home/hatch/workspace/goals/blender/files/stage3'
os.makedirs(OUTDIR+'/models/guanxin_city/meshes',exist_ok=True)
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
    v,f=merge(items); mesh_obj(nm,v,f,M[mk])
json.dump(manifest,open(OUTDIR+'/building_manifest.json','w'),ensure_ascii=False,indent=1)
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

# stats
tris=sum(len(o.data.polygons) for o in scene.objects if o.type=='MESH')
print('OBJECTS',len(scene.objects),'POLYGONS',tris,'ROADS',len(d['roads']))

bpy.ops.wm.save_as_mainfile(filepath=OUTDIR+'/guanxin_stage3.blend')
bpy.ops.export_scene.gltf(filepath=OUTDIR+'/models/guanxin_city/meshes/visual.glb',export_format='GLB',export_yup=True,export_apply=True)

# top-down ortho render (workbench, headless-safe)
cam=bpy.data.cameras.new('top'); cam.type='ORTHO'; cam.ortho_scale=1350; cam.clip_end=3000
co=bpy.data.objects.new('top',cam); scene.collection.objects.link(co)
co.location=(170,300,1200); co.rotation_euler=(0,0,0)
scene.camera=co
scene.render.engine='BLENDER_WORKBENCH'
scene.display.shading.light='FLAT'; scene.display.shading.color_type='MATERIAL'
scene.render.resolution_x=1400; scene.render.resolution_y=1400
scene.render.filepath=OUTDIR+'/stage3_god_view.png'
bpy.ops.render.render(write_still=True)
print('DONE')
