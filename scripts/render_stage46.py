import bpy, math, mathutils, os, sys
# Cycles CPU renders for Stage 4.5 (headless-safe, unlike Workbench).
# Usage: blender -b guanxin_stage46.blend -P scripts/render_stage46.py [-- park|shops|station|god ...]
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
want=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
s=bpy.context.scene
s.render.engine='CYCLES'; s.cycles.samples=6; s.cycles.device='CPU'
w=bpy.data.worlds.new('w'); w.use_nodes=True
w.node_tree.nodes['Background'].inputs[0].default_value=(0.82,0.88,0.94,1)
w.node_tree.nodes['Background'].inputs[1].default_value=0.85; s.world=w
sun=bpy.data.lights.new('sun','SUN'); sun.energy=3.2; sun.angle=0.5
so=bpy.data.objects.new('sun',sun); s.collection.objects.link(so)
so.rotation_euler=(math.radians(48),0,math.radians(-35))
cam=bpy.data.cameras.new('cam'); cam.clip_end=4000
co=bpy.data.objects.new('cam',cam); s.collection.objects.link(co); s.camera=co
def shot(key,name,loc,target,lens=26,res=(1400,950)):
    if want and key not in want: return
    cam.type='PERSP'; cam.lens=lens; s.render.resolution_x,s.render.resolution_y=res
    co.location=loc; d=mathutils.Vector(target)-co.location
    co.rotation_euler=d.to_track_quat('-Z','Y').to_euler()
    s.render.filepath=os.path.join(ROOT,name); bpy.ops.render.render(write_still=True)
shot('park','stage46_park.png',(85,235,28),(175,330,2))
shot('shops','stage46_shops.png',(82,205,3.5),(112,240,4.5),lens=22)
shot('station','stage46_station.png',(345,455,30),(432,548,9))
if not want or 'god' in want:
    s.render.resolution_x=s.render.resolution_y=1400
    cam.type='ORTHO'; cam.ortho_scale=1180; co.location=(150,310,1200); co.rotation_euler=(0,0,0)
    s.render.filepath=os.path.join(ROOT,'stage46_god_view.png'); bpy.ops.render.render(write_still=True)
print('RENDERED')
