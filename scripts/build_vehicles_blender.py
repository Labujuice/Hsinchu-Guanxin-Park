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

def mesh_obj(name,verts,faces,material,smooth_upto=None):
    me=bpy.data.meshes.new(name); me.from_pydata(verts,[],faces); me.update()
    ob=bpy.data.objects.new(name,me); scene.collection.objects.link(ob)
    me.materials.append(material)
    for i,p in enumerate(me.polygons):
        p.use_smooth=(smooth_upto is None or i<smooth_upto)
    return ob

def box(cx,cy,cz,sx,sy,sz,yaw=0,pitch=0):
    c,sn=math.cos(yaw),math.sin(yaw); cp,sp=math.cos(pitch),math.sin(pitch); verts=[]
    for dz in (-sz/2,sz/2):
        for dx,dy in ((-sx/2,-sy/2),(sx/2,-sy/2),(sx/2,sy/2),(-sx/2,sy/2)):
            px,pz=dx*cp+dz*sp,-dx*sp+dz*cp
            verts.append((cx+px*c-dy*sn,cy+px*sn+dy*c,cz+pz))
    faces=[(3,2,1,0),(5,6,7,4),(1,5,4,0),(2,6,5,1),(3,7,6,2),(0,4,7,3)]
    return verts,faces

def merge(items):
    v=[];f=[]
    for vv,ff in items:
        o=len(v); v+=vv; f+=[tuple(i+o for i in face) for face in ff]
    return v,f

def emit(name,items,material):
    if items:
        v,f=merge(items); return mesh_obj(name,v,f,material,smooth_upto=0)

def loft(sections):
    """sections: list of (x, [(y,z),...]) same point count, CCW seen from +X. Returns verts,faces with caps."""
    verts=[];faces=[];n=len(sections[0][1])
    for x,pts in sections:
        verts+=[(x,y,z) for y,z in pts]
    for i in range(len(sections)-1):
        for j in range(n):
            a=i*n+j; b=i*n+(j+1)%n; c=(i+1)*n+(j+1)%n; d=(i+1)*n+j
            faces.append((a,b,c,d))
    # caps as centroid fans (n-gon caps triangulate badly on rounded sections)
    for si,flip in ((0,True),(len(sections)-1,False)):
        x,pts=sections[si]
        cy=sum(p[0] for p in pts)/n; cz=sum(p[1] for p in pts)/n
        ci=len(verts); verts.append((x,cy,cz)); base=si*n
        for j in range(n):
            a,b=base+j,base+(j+1)%n
            faces.append((ci,b,a) if flip else (ci,a,b))
    return verts,faces


def densify(sections,steps=4):
    out=[]
    def cr(p0,p1,p2,p3,t):
        return tuple(0.5*((2*p1[k])+(-p0[k]+p2[k])*t+(2*p0[k]-5*p1[k]+4*p2[k]-p3[k])*t*t+(-p0[k]+3*p1[k]-3*p2[k]+p3[k])*t*t*t) for k in range(len(p1)))
    flat=[(x,)+tuple(c for pt in pts for c in pt) for x,pts in sections]
    for i in range(len(flat)-1):
        p0=flat[max(i-1,0)];p1=flat[i];p2=flat[i+1];p3=flat[min(i+2,len(flat)-1)]
        for j in range(steps):
            v=cr(p0,p1,p2,p3,j/steps)
            pts=[(v[1+2*k],v[2+2*k]) for k in range((len(v)-1)//2)]
            out.append((v[0],pts))
    out.append(sections[-1])
    return out

def body_sections(L,W,H,style):
    """Car body loft along X (front +X). Cross-section: 8 pts rounded rectangle-ish."""
    def sec(x,w,h,z0):
        hw=w/2; pts=[]
        for i in range(14):
            a=math.pi*i/13  # 0..pi over the top, right to left
            # superellipse exponent for rounded-rectangle car section
            cy=math.cos(a); sz=math.sin(a)
            y=hw*(abs(cy)**0.65)*(1 if cy>=0 else -1)
            z=z0+h*(max(sz,0)**0.8)
            pts.append((y,max(z,z0+0.02)))
        pts.append((hw*0.8,z0)); pts.append((-hw*0.8,z0))
        return (x,pts)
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
        hw=w/2; pts=[]
        for i in range(12):
            a=math.pi*i/11; cy=math.cos(a); sz=math.sin(a)
            y=hw*(abs(cy)**0.7)*(1 if cy>=0 else -1)
            pts.append((y,z0+h*(max(sz,0)**0.85)))
        pts.append((hw*0.85,z0)); pts.append((-hw*0.85,z0))
        return (x,pts)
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
    dark.append(box(dash_x-0.05,0,dash_z+0.10,0.06,0.34,0.16))  # center screen
    # steering wheel: torus approximated by 12 boxes, left seat
    wx,wy,wz=L*0.06,-W*0.20,H*0.66
    for i in range(12):
        a=2*math.pi*i/12
        dark.append(box(wx,wy+0.19*math.cos(a),wz+0.19*math.sin(a),0.04,0.07,0.07))
    dark.append(box(wx+0.12,wy,wz-0.05,0.28,0.06,0.06))
    for sy in (-W*0.20,W*0.20):
        seat.append(box(-L*0.08,sy,H*0.34,0.52,0.52,0.14))
        seat.append(box(-L*0.28,sy,H*0.52,0.16,0.52,0.50))
        seat.append(box(-L*0.30,sy,H*0.79,0.13,0.28,0.14))
    seat.append(box(-L*0.34,0,H*0.36,0.45,W*0.72,0.16))
    # mirrors: left/right + rearview
    for sy in (-W*0.53,W*0.53):
        dark.append(box(L*0.15,sy,H*0.71,0.20,0.07,0.13))       # mirror housing
        mirror.append(box(L*0.15-0.11,sy,H*0.71,0.02,0.06,0.11)) # mirror glass (rear face)
        dark.append(box(L*0.16,sy*0.92,H*0.68,0.06,0.16,0.05))   # stalk
    mirror.append(box(L*0.07,0,H*0.85,0.03,0.28,0.09))          # rearview, inside glass
    return dark,seat,mirror



def beam(p1,p2,t):
    import mathutils
    a=mathutils.Vector(p1); b=mathutils.Vector(p2); d=(b-a); ln=d.length; d.normalize()
    up=mathutils.Vector((0,0,1)) if abs(d.z)<0.9 else mathutils.Vector((0,1,0))
    u=d.cross(up); u.normalize(); v=d.cross(u); v.normalize()
    verts=[]
    for p in (a,b):
        for su,sv in ((-1,-1),(1,-1),(1,1),(-1,1)):
            q=p+u*(su*t/2)+v*(sv*t/2); verts.append(tuple(q))
    faces=[(3,2,1,0),(5,6,7,4),(1,5,4,0),(2,6,5,1),(3,7,6,2),(0,4,7,3)]
    return verts,faces

def quad(p1,p2,p3,p4):
    return [p1,p2,p3,p4],[(0,1,2,3)]

def greenhouse(spec,paint,glass,dark,glass_roof=False):
    L,W,H=spec['L'],spec['W'],spec['H']
    belt=H*0.60; roof=H*0.98; yw=W*0.405; yr=W*0.33
    ax,bx,cx=L*0.20,-L*0.10,-L*0.38
    axr,cxr=L*0.03,-L*0.27
    pillars=[];panels=[]
    for sgn in (-1,1):
        yb,yrt=sgn*yw,sgn*yr
        pillars.append(beam((ax,yb,belt),(axr,yrt,roof),0.09))   # A
        pillars.append(beam((bx,yb,belt),(bx,yrt,roof),0.07))    # B
        pillars.append(beam((cx,yb,belt),(cxr,yrt,roof),0.11))   # C
        pillars.append(beam((axr,yrt,roof),(cxr,yrt,roof),0.08)) # roof rail
        pillars.append(beam((ax,yb,belt),(cx,yb,belt),0.07))     # belt rail
        # side glass: front + rear, inset slightly
        yi=sgn*(yw-0.015); yri=sgn*(yr-0.01)
        panels.append(quad((ax-0.04,yi,belt+0.03),(bx+0.04,yi,belt+0.03),(bx+0.04,yri,roof-0.03),(axr-0.02,yri,roof-0.03)))
        panels.append(quad((bx-0.04,yi,belt+0.03),(cx+0.05,yi,belt+0.03),(cxr+0.03,yri,roof-0.03),(bx-0.04,yri,roof-0.03)))
    pillars.append(beam((axr,-yr,roof),(axr,yr,roof),0.09))
    pillars.append(beam((cxr,-yr,roof),(cxr,yr,roof),0.09))
    pillars.append(beam((ax,-yw,belt),(ax,yw,belt),0.08))
    emit('greenhouse_frame',pillars,dark if glass_roof else paint)
    black=[beam((bx,sgn*(yw+0.005),belt),(bx,sgn*(yr+0.005),roof),0.075) for sgn in (-1,1)]
    emit('b_pillars_black',black,dark)
    # roof panel + windshield + rear glass
    emit('roof_panel',[box((axr+cxr)/2,0,roof+0.015,abs(axr-cxr)+0.06,yr*2,0.045)],glass if glass_roof else paint)
    panels.append(quad((ax,-yw,belt),(ax,yw,belt),(axr,yr,roof),(axr,-yr,roof)))
    panels.append(quad((cx,yw,belt),(cx,-yw,belt),(cxr,-yr,roof),(cxr,yr,roof)))
    emit('glass_panels',panels,glass)

def detail_car(name,spec,paint,glass,dark,lightm,tailm):
    L,W,H=spec['L'],spec['W'],spec['H']; style=spec['style']
    chrome=mat('chrome',(0.85,0.87,0.90),0.15,0.9)
    # wheel arch dark discs + arch trim
    arches=[]
    for fx in (spec['wheelbase']/2,-spec['wheelbase']/2):
        for fy in (-W/2-0.005,W/2+0.005):
            n=20; r0=spec['wheel_r']+0.03; r1=spec['wheel_r']+0.12
            verts=[(fx+r*math.cos(math.pi*i/n),fy,spec['wheel_r']+r*math.sin(math.pi*i/n))
                   for r in (r0,r1) for i in range(n+1)]
            faces=[(i,i+1,n+2+i,n+1+i) for i in range(n)] if fy>0 else \
                  [(i,n+1+i,n+2+i,i+1) for i in range(n)]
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
    shut=[]
    for fy in (-W/2-0.002,W/2+0.002):
        for dx in (L*0.13,-L*0.16):
            shut.append(box(dx,fy,H*0.40,0.018,0.012,H*0.36))
    emit('door_shutlines',shut,dark)
    # bumpers / lower intake
    emit('front_bumper',[box(L*0.49,0,H*0.22,0.10,W*0.80,H*0.20)],dark)
    emit('rear_bumper',[box(-L*0.49,0,H*0.24,0.10,W*0.82,H*0.22)],dark)

    # window frame: beltline chrome + B-pillar following cabin side + roof rail
    frames=[]
    for fy in (-W*0.415,W*0.415):
        frames.append(box(-L*0.08,fy,H*0.615,L*0.52,0.025,0.04))
    emit('window_frames',frames,chrome)
    # hood crease lines
    creases=[]
    for fy in (-W*0.26,W*0.26):
        creases.append(box(L*0.33,fy,H*0.585,L*0.30,0.02,0.015))
    emit('hood_creases',creases,dark)
    # swept headlight housings angled
    housings=[box(L*0.485,-W*0.32,H*0.50,0.16,0.44,0.13,0.35),box(L*0.485,W*0.32,H*0.50,0.16,0.44,0.13,-0.35)]
    emit('headlight_housings',housings,dark)
    if style=='suv':  # Juniper full-width light bars front+rear
        emit('nose_panel',[box(L*0.500,0,H*0.40,0.05,W*0.66,H*0.24)],paint)
        emit('lightbar_f',[box(L*0.505,0,H*0.52,0.04,W*0.78,0.07)],lightm)
        emit('lightbar_r',[box(-L*0.505,0,H*0.58,0.04,W*0.80,0.07)],tailm)
        emit('flush_handles',[box(L*0.08,-W/2-0.01,H*0.56,0.18,0.02,0.03),box(L*0.08,W/2+0.01,H*0.56,0.18,0.02,0.03)],chrome)
    if style=='sedan':  # Corolla chrome grille bar + swept lamps
        emit('grille_chrome',[box(L*0.505,0,H*0.44,0.04,W*0.58,0.06)],chrome)
        emit('foglamps',[box(L*0.50,-W*0.34,H*0.24,0.05,0.22,0.10),box(L*0.50,W*0.34,H*0.24,0.05,0.22,0.10)],lightm)
    if style=='hatch':  # GR wide rear fenders + triple exhaust look + roof carbon
        fenders=[]
        for fy in (-W/2-0.02,W/2+0.02):
            fenders.append(box(-spec['wheelbase']/2,fy,spec['wheel_r']+0.30,1.02,0.09,0.18))
            fenders.append(box(spec['wheelbase']/2,fy,spec['wheel_r']+0.29,0.92,0.08,0.17))
        emit('wide_fenders',fenders,paint)
        emit('carbon_roof',[box(-L*0.09,0,H*0.978,L*0.24,W*0.34,0.02)],dark)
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
    v,f=loft(densify(body_sections(L,W,H,spec['style']))); mesh_obj('body',v,f,paint,smooth_upto=len(f)-2)
    greenhouse(spec,paint,glass,dark,glass_roof=(spec['style']=='suv'))
    d,s,m=interior(L,W,H)
    emit('interior',d,dark); emit('seats',s,seatm); emit('mirrors',m,mirrorm)
    # lights, grille/bumper details, spoiler for GR
    lights=[box(L*0.495,-W*0.30,H*0.48,0.06,0.42,0.12),box(L*0.495,W*0.30,H*0.48,0.06,0.42,0.12)]
    emit('headlights',lights,lightm)
    tails=[box(-L*0.495,0,H*0.52,0.06,W*0.72,0.10)]
    emit('taillight',tails,tailm)
    if spec['style']=='hatch':
        emit('spoiler',[box(-L*0.46,0,H*0.965,0.30,W*0.78,0.05),
                        box(-L*0.44,-W*0.26,H*0.89,0.10,0.06,H*0.12),
                        box(-L*0.44,W*0.26,H*0.89,0.10,0.06,H*0.12)],paint)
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
    verts=[];faces=[]; rr=r*0.60
    for yy,rad in ((-w/2,r),(w/2,r),(-w/2,rr),(w/2,rr)):
        verts+=[(rad*math.cos(2*math.pi*i/n),yy,rad*math.sin(2*math.pi*i/n)) for i in range(n)]
    faces=[(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)]                       # tread
    faces+=[(2*n+i,2*n+(i+1)%n,(i+1)%n,i) for i in range(n)]                  # sidewall -Y
    faces+=[(n+i,n+(i+1)%n,3*n+(i+1)%n,3*n+i) for i in range(n)]              # sidewall +Y
    mesh_obj('tire',verts,faces,tire,smooth_upto=n)
    spokes=[]
    for sy in (-w*0.42,w*0.42):
        for i in range(5):
            a=2*math.pi*i/5
            spokes.append(box(rr*0.5*math.cos(a),sy,rr*0.5*math.sin(a),rr*0.95,0.035,0.10,pitch=-a))
        spokes.append(box(0,sy,0,0.16,0.04,0.16))                             # hub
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
    v,f=loft(hull); mesh_obj('hull',v,f,olive,smooth_upto=0)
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
    v,f=loft(tur); mesh_obj('turret',v,f,olive,smooth_upto=0)
    barrel=[box(2.6,0,0.45,3.4,0.16,0.16),box(1.15,0,0.45,0.5,0.42,0.42),
            box(-0.3,-0.35,0.92,0.55,0.55,0.14),box(0.35,0.45,0.95,0.4,0.4,0.18),
            box(0.9,0.35,0.85,0.7,0.12,0.12)]
    emit('cannon',barrel,olive)
    bpy.ops.export_scene.gltf(filepath=os.path.join(out,'turret.glb'),export_format='GLB',export_yup=True,export_apply=True)
    print('BUILT',name)

for n,s in VEHICLES.items():
    if n=='model_y_juniper':
        print('SKIP model_y_juniper: built by scripts/build_model_y_juniper.py')
        continue
    build_car(n,s)
build_tank()
json.dump(VEHICLES,open(os.path.join(ROOT,'models','vehicle_specs.json'),'w'),indent=1)
