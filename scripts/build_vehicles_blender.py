#!/usr/bin/env python3
"""Procedural Blender vehicle builder: Model Y Juniper, 2015 Corolla, GR Yaris, M4 Sherman.
Exports per-vehicle GLB (body+interior) and wheel GLB into models/<name>/meshes/.
Run: blender -b -P scripts/build_vehicles_blender.py
"""
import bpy, math, os, json
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene

def mat(name,color,rough=0.6,metal=0.0):
    m=bpy.data.materials.new(name); m.use_nodes=True
    b=m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value=(*color,1)
    b.inputs['Roughness'].default_value=rough
    b.inputs['Metallic'].default_value=metal
    return m

def mesh_obj(name,verts,faces,material):
    me=bpy.data.meshes.new(name); me.from_pydata(verts,[],faces); me.update()
    ob=bpy.data.objects.new(name,me); scene.collection.objects.link(ob)
    me.materials.append(material); return ob

def box(cx,cy,cz,sx,sy,sz,yaw=0):
    c,sn=math.cos(yaw),math.sin(yaw); verts=[]
    for dz in (-sz/2,sz/2):
        for dx,dy in ((-sx/2,-sy/2),(sx/2,-sy/2),(sx/2,sy/2),(-sx/2,sy/2)):
            verts.append((cx+dx*c-dy*sn,cy+dx*sn+dy*c,cz+dz))
    faces=[(3,2,1,0),(5,6,7,4),(1,5,4,0),(2,6,5,1),(3,7,6,2),(0,4,7,3)]
    return verts,faces

def merge(items):
    v=[];f=[]
    for vv,ff in items:
        o=len(v); v+=vv; f+=[tuple(i+o for i in face) for face in ff]
    return v,f

def emit(name,items,material):
    if items:
        v,f=merge(items); return mesh_obj(name,v,f,material)

def loft(sections):
    """sections: list of (x, [(y,z),...]) same point count, CCW seen from +X. Returns verts,faces with caps."""
    verts=[];faces=[];n=len(sections[0][1])
    for x,pts in sections:
        verts+=[(x,y,z) for y,z in pts]
    for i in range(len(sections)-1):
        for j in range(n):
            a=i*n+j; b=i*n+(j+1)%n; c=(i+1)*n+(j+1)%n; d=(i+1)*n+j
            faces.append((a,b,c,d))
    faces.append(tuple(range(n-1,-1,-1)))
    base=(len(sections)-1)*n
    faces.append(tuple(base+i for i in range(n)))
    return verts,faces

def body_sections(L,W,H,style):
    """Car body loft along X (front +X). Cross-section: 8 pts rounded rectangle-ish."""
    def sec(x,w,h,z0):
        hw=w/2
        return (x,[(-hw*0.82,z0),(-hw,z0+h*0.35),(-hw*0.96,z0+h*0.8),(-hw*0.6,z0+h),
                   (hw*0.6,z0+h),(hw*0.96,z0+h*0.8),(hw,z0+h*0.35),(hw*0.82,z0)])
    if style=='suv':   # Model Y: tall, fastback
        return [sec(L*0.50,W*0.86,H*0.42,0.28),sec(L*0.38,W*0.98,H*0.55,0.22),
                sec(L*0.10,W,H*0.62,0.20),sec(-L*0.25,W,H*0.66,0.20),
                sec(-L*0.45,W*0.96,H*0.60,0.24),sec(-L*0.50,W*0.88,H*0.52,0.30)]
    if style=='sedan': # Corolla: lower trunk
        return [sec(L*0.50,W*0.84,H*0.40,0.26),sec(L*0.36,W*0.97,H*0.52,0.20),
                sec(L*0.05,W,H*0.58,0.18),sec(-L*0.28,W,H*0.60,0.18),
                sec(-L*0.46,W*0.95,H*0.56,0.22),sec(-L*0.50,W*0.86,H*0.48,0.28)]
    # hatch GR Yaris: wide fenders, short
    return [sec(L*0.50,W*0.88,H*0.42,0.24),sec(L*0.34,W,H*0.56,0.18),
            sec(0,W*0.99,H*0.62,0.16),sec(-L*0.30,W,H*0.64,0.16),
            sec(-L*0.48,W*0.94,H*0.56,0.22),sec(-L*0.50,W*0.86,H*0.48,0.28)]

def cabin_sections(L,W,H,style):
    def sec(x,w,h,z0):
        hw=w/2
        return (x,[(-hw,z0),(-hw*0.92,z0+h*0.55),(-hw*0.55,z0+h),(hw*0.55,z0+h),(hw*0.92,z0+h*0.55),(hw,z0)])
    if style=='suv':
        return [sec(L*0.22,W*0.80,H*0.30,H*0.58),sec(L*0.02,W*0.84,H*0.42,H*0.58),
                sec(-L*0.28,W*0.82,H*0.40,H*0.60),sec(-L*0.46,W*0.72,H*0.22,H*0.62)]
    if style=='sedan':
        return [sec(L*0.20,W*0.78,H*0.28,H*0.54),sec(-L*0.02,W*0.82,H*0.44,H*0.54),
                sec(-L*0.24,W*0.80,H*0.42,H*0.56),sec(-L*0.40,W*0.70,H*0.20,H*0.58)]
    return [sec(L*0.18,W*0.76,H*0.26,H*0.56),sec(-L*0.04,W*0.80,H*0.42,H*0.56),
            sec(-L*0.26,W*0.78,H*0.40,H*0.58),sec(-L*0.44,W*0.68,H*0.20,H*0.60)]

def interior(L,W,H):
    """Shared interior: dash, wheel, seats, mirrors. Returns dict material->items."""
    dark=[];seat=[];mirror=[]
    dash_y=0; dash_x=L*0.16; dash_z=H*0.62
    dark.append(box(dash_x,0,dash_z,0.35,W*0.78,0.22))
    dark.append(box(dash_x-0.05,0,dash_z+0.16,0.06,0.34,0.20))  # center screen
    # steering wheel: torus approximated by 12 boxes, left seat
    wx,wy,wz=L*0.06,-W*0.20,H*0.66
    for i in range(12):
        a=2*math.pi*i/12
        dark.append(box(wx,wy+0.19*math.cos(a),wz+0.19*math.sin(a),0.04,0.07,0.07))
    dark.append(box(wx+0.12,wy,wz-0.05,0.28,0.06,0.06))
    for sy in (-W*0.20,W*0.20):
        seat.append(box(-L*0.08,sy,H*0.34,0.52,0.52,0.14))
        seat.append(box(-L*0.30,sy,H*0.58,0.16,0.52,0.62))
        seat.append(box(-L*0.32,sy,H*0.92,0.14,0.30,0.18))
    seat.append(box(-L*0.34,0,H*0.36,0.45,W*0.72,0.16))
    # mirrors: left/right + rearview
    for sy in (-W*0.52,W*0.52):
        mirror.append(box(L*0.14,sy,H*0.72,0.16,0.05,0.11))
        dark.append(box(L*0.14,sy*0.94,H*0.70,0.05,0.12,0.04))
    mirror.append(box(L*0.12,0,H*0.94,0.04,0.30,0.10))
    return dark,seat,mirror


def detail_car(name,spec,paint,glass,dark,lightm,tailm):
    L,W,H=spec['L'],spec['W'],spec['H']; style=spec['style']
    chrome=mat('chrome',(0.85,0.87,0.90),0.15,0.9)
    # wheel arch dark discs + arch trim
    arches=[]
    for fx in (spec['wheelbase']/2,-spec['wheelbase']/2):
        for fy in (-W/2-0.005,W/2+0.005):
            n=20; r=spec['wheel_r']+0.09
            verts=[(fx+r*math.cos(math.pi*i/n),fy,spec['wheel_r']+r*math.sin(math.pi*i/n)) for i in range(n+1)]
            verts.append((fx,fy,spec['wheel_r']))
            faces=[(n,i,i+1) for i in range(n)] if fy>0 else [(n,i+1,i) for i in range(n)]
            arches.append((verts,faces))
    emit('wheel_arches',arches,dark)
    # rocker panel + beltline trim + door handles
    trim=[]
    for fy in (-W/2-0.01,W/2+0.01):
        trim.append(box(0,fy,0.24,L*0.62,0.03,0.14))
        trim.append(box(-L*0.02,fy,H*0.60,L*0.58,0.02,0.035))
        for hx in (L*0.10,-L*0.22):
            trim.append(box(hx,fy,H*0.55,0.16,0.03,0.035))
    emit('trim',trim,chrome if style!='hatch' else dark)
    # bumpers / lower intake
    emit('front_bumper',[box(L*0.49,0,H*0.22,0.10,W*0.80,H*0.20)],dark)
    emit('rear_bumper',[box(-L*0.49,0,H*0.24,0.10,W*0.82,H*0.22)],dark)
    if style=='suv':  # Juniper full-width light bars front+rear
        emit('lightbar_f',[box(L*0.505,0,H*0.52,0.04,W*0.78,0.07)],lightm)
        emit('lightbar_r',[box(-L*0.505,0,H*0.58,0.04,W*0.80,0.07)],tailm)
        emit('flush_handles',[box(L*0.08,-W/2-0.01,H*0.56,0.18,0.02,0.03),box(L*0.08,W/2+0.01,H*0.56,0.18,0.02,0.03)],chrome)
    if style=='sedan':  # Corolla chrome grille bar + swept lamps
        emit('grille_chrome',[box(L*0.505,0,H*0.44,0.04,W*0.58,0.06)],chrome)
        emit('foglamps',[box(L*0.50,-W*0.34,H*0.24,0.05,0.22,0.10),box(L*0.50,W*0.34,H*0.24,0.05,0.22,0.10)],lightm)
    if style=='hatch':  # GR wide rear fenders + triple exhaust look + roof carbon
        fenders=[]
        for fy in (-W/2-0.03,W/2+0.03):
            fenders.append(box(-spec['wheelbase']/2,fy,spec['wheel_r']+0.18,1.05,0.10,0.55))
            fenders.append(box(spec['wheelbase']/2,fy,spec['wheel_r']+0.15,0.95,0.08,0.48))
        emit('wide_fenders',fenders,paint)
        emit('carbon_roof',[box(-L*0.08,0,H*0.985,L*0.36,W*0.48,0.03)],dark)
        emit('exhausts',[box(-L*0.51,-0.28,0.22,0.08,0.14,0.14),box(-L*0.51,0.28,0.22,0.08,0.14,0.14)],chrome)
        emit('gr_badge',[box(L*0.51,W*0.18,H*0.42,0.03,0.16,0.08)],tailm)

VEHICLES={
 'model_y_juniper':dict(L=4.79,W=1.92,H=1.62,wheelbase=2.89,track=1.636,wheel_r=0.36,wheel_w=0.255,
   style='suv',color=(0.75,0.76,0.78),max_speed=55.8,accel=5.8,max_steer=0.445),
 'corolla_2015':dict(L=4.62,W=1.775,H=1.465,wheelbase=2.70,track=1.535,wheel_r=0.32,wheel_w=0.205,
   style='sedan',color=(0.55,0.08,0.08),max_speed=52.8,accel=2.8,max_steer=0.464),
 'gr_yaris':dict(L=3.995,W=1.805,H=1.455,wheelbase=2.56,track=1.536,wheel_r=0.33,wheel_w=0.225,
   style='hatch',color=(0.92,0.92,0.92),max_speed=63.9,accel=5.3,max_steer=0.450),
}

def build_car(name,spec):
    for ob in list(scene.objects): bpy.data.objects.remove(ob,do_unlink=True)
    paint=mat(name+'_paint',spec['color'],0.35,0.4)
    glass=mat('glass',(0.08,0.12,0.16),0.15,0.6)
    dark=mat('interior_dark',(0.10,0.10,0.11),0.9)
    seatm=mat('seat',(0.16,0.14,0.13),0.95)
    mirrorm=mat('mirror',(0.85,0.88,0.90),0.05,0.9)
    lightm=mat('headlight',(0.95,0.96,0.90),0.2)
    tailm=mat('taillight',(0.70,0.05,0.05),0.3)
    L,W,H=spec['L'],spec['W'],spec['H']
    v,f=loft(body_sections(L,W,H,spec['style'])); mesh_obj('body',v,f,paint)
    v,f=loft(cabin_sections(L,W,H,spec['style'])); mesh_obj('cabin_glass',v,f,glass)
    d,s,m=interior(L,W,H)
    emit('interior',d,dark); emit('seats',s,seatm); emit('mirrors',m,mirrorm)
    # lights, grille/bumper details, spoiler for GR
    lights=[box(L*0.495,-W*0.30,H*0.48,0.06,0.42,0.12),box(L*0.495,W*0.30,H*0.48,0.06,0.42,0.12)]
    emit('headlights',lights,lightm)
    tails=[box(-L*0.495,0,H*0.52,0.06,W*0.72,0.10)]
    emit('taillight',tails,tailm)
    if spec['style']=='hatch':
        emit('spoiler',[box(-L*0.47,0,H*0.98,0.34,W*0.80,0.06)],paint)
        emit('grille',[box(L*0.50,0,H*0.30,0.05,W*0.62,0.34)],dark)
    if spec['style']=='sedan':
        emit('grille',[box(L*0.50,0,H*0.36,0.05,W*0.55,0.18)],dark)
    detail_car(name,spec,paint,glass,dark,lightm,tailm)
    out=os.path.join(ROOT,'models',name,'meshes'); os.makedirs(out,exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=os.path.join(out,'body.glb'),export_format='GLB',export_yup=True,export_apply=True)
    # wheel
    for ob in list(scene.objects): bpy.data.objects.remove(ob,do_unlink=True)
    tire=mat('tire',(0.05,0.05,0.05),0.95); rim=mat('rim',(0.70,0.72,0.75),0.3,0.8)
    r,w=spec['wheel_r'],spec['wheel_w']; n=24
    verts=[];faces=[]
    for yy in (-w/2,w/2):
        verts+=[(r*math.cos(2*math.pi*i/n),yy,r*math.sin(2*math.pi*i/n)) for i in range(n)]
    faces=[(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)]
    faces+=[tuple(range(n)),tuple(range(2*n-1,n-1,-1))]
    mesh_obj('tire',verts,faces,tire)
    spokes=[]
    for i in range(5):
        a=2*math.pi*i/5
        spokes.append(box(r*0.45*math.cos(a),0,r*0.45*math.sin(a),r*0.85,w*0.9,0.09,-a))
    emit('rim',spokes,rim)
    bpy.ops.export_scene.gltf(filepath=os.path.join(out,'wheel.glb'),export_format='GLB',export_yup=True,export_apply=True)
    print('BUILT',name)

def build_tank():
    name='m4_sherman'
    for ob in list(scene.objects): bpy.data.objects.remove(ob,do_unlink=True)
    olive=mat('olive',(0.28,0.32,0.20),0.8); dark=mat('track_dark',(0.08,0.08,0.08),0.95)
    L,W=5.89,2.62
    hull=[(2.6,[(-1.0,0.45),(-1.25,0.9),(-1.1,1.45),(1.1,1.45),(1.25,0.9),(1.0,0.45)]),
          (1.2,[(-1.15,0.4),(-1.3,0.95),(-1.2,1.55),(1.2,1.55),(1.3,0.95),(1.15,0.4)]),
          (-2.2,[(-1.15,0.4),(-1.3,0.95),(-1.2,1.55),(1.2,1.55),(1.3,0.95),(1.15,0.4)]),
          (-2.9,[(-0.95,0.5),(-1.15,0.95),(-1.0,1.4),(1.0,1.4),(1.15,0.95),(0.95,0.5)])]
    v,f=loft(hull); mesh_obj('hull',v,f,olive)
    tracks=[box(0,-1.05,0.42,5.4,0.55,0.84),box(0,1.05,0.42,5.4,0.55,0.84)]
    emit('tracks',tracks,dark)
    wheels=[]
    for sy in (-1.34,1.34):
        for i in range(6):
            wheels.append(box(-2.2+i*0.88,sy,0.42,0.62,0.06,0.62))
    emit('road_wheels',wheels,olive)
    det=[box(1.9,-0.55,1.58,0.7,0.6,0.06),box(1.9,0.55,1.58,0.7,0.6,0.06),
         box(2.62,0.55,1.05,0.18,0.34,0.34),box(-2.85,0,1.0,0.12,1.6,0.5)]
    emit('hull_details',det,olive)
    emit('headlight_guards',[box(2.45,-0.95,1.35,0.25,0.2,0.2),box(2.45,0.95,1.35,0.25,0.2,0.2)],dark)
    out=os.path.join(ROOT,'models',name,'meshes'); os.makedirs(out,exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=os.path.join(out,'body.glb'),export_format='GLB',export_yup=True,export_apply=True)
    # turret (separate link, origin at turret ring center z=1.55)
    for ob in list(scene.objects): bpy.data.objects.remove(ob,do_unlink=True)
    tur=[(1.05,[(-0.55,0.0),(-0.85,0.35),(-0.6,0.75),(0.6,0.75),(0.85,0.35),(0.55,0.0)]),
         (0.2,[(-0.85,0.0),(-1.0,0.4),(-0.75,0.85),(0.75,0.85),(1.0,0.4),(0.85,0.0)]),
         (-1.15,[(-0.7,0.0),(-0.9,0.35),(-0.65,0.7),(0.65,0.7),(0.9,0.35),(0.7,0.0)])]
    v,f=loft(tur); mesh_obj('turret',v,f,olive)
    barrel=[box(2.6,0,0.45,3.4,0.16,0.16),box(1.15,0,0.45,0.5,0.42,0.42),
            box(-0.3,-0.35,0.92,0.55,0.55,0.14),box(0.35,0.45,0.95,0.4,0.4,0.18),
            box(0.9,0.35,0.85,0.7,0.12,0.12)]
    emit('cannon',barrel,olive)
    bpy.ops.export_scene.gltf(filepath=os.path.join(out,'turret.glb'),export_format='GLB',export_yup=True,export_apply=True)
    print('BUILT',name)

for n,s in VEHICLES.items(): build_car(n,s)
build_tank()
json.dump(VEHICLES,open(os.path.join(ROOT,'models','vehicle_specs.json'),'w'),indent=1)
