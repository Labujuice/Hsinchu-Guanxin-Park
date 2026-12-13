import bpy, math, os
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Output names follow the open .blend, so this renders Stage 2 or 3 alike:
#   blender -b guanxin_stage2.blend -P scripts/render_stage3.py
PREFIX=os.path.splitext(os.path.basename(bpy.data.filepath))[0].replace('guanxin_','') or 'stage3'
s=bpy.context.scene
s.render.engine='CYCLES'; s.cycles.samples=4; s.cycles.device='CPU'
w=bpy.data.worlds.new('w'); w.use_nodes=True
w.node_tree.nodes['Background'].inputs[0].default_value=(0.85,0.9,0.95,1)
w.node_tree.nodes['Background'].inputs[1].default_value=0.8
s.world=w
sun=bpy.data.lights.new('sun','SUN'); sun.energy=3; sun.angle=0.5
so=bpy.data.objects.new('sun',sun); s.collection.objects.link(so)
so.rotation_euler=(math.radians(50),0,math.radians(-35))
cam=bpy.data.cameras.new('cam'); cam.clip_end=4000
co=bpy.data.objects.new('cam',cam); s.collection.objects.link(co); s.camera=co
s.render.resolution_x=1400; s.render.resolution_y=1400
# god view
cam.type='ORTHO'; cam.ortho_scale=1180
co.location=(150,310,1200); co.rotation_euler=(0,0,0)
s.render.filepath=os.path.join(ROOT,PREFIX+'_god_view.png')
bpy.ops.render.render(write_still=True)
# oblique from SW looking NE along Guanxin Rd
cam.type='PERSP'; cam.lens=28
co.location=(-420,-420,420)
import mathutils
target=mathutils.Vector((220,380,0)); d=target-co.location
co.rotation_euler=d.to_track_quat('-Z','Y').to_euler()
s.render.filepath=os.path.join(ROOT,PREFIX+'_oblique.png')
bpy.ops.render.render(write_still=True)
print('RENDERED BOTH')
