import bpy, math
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
s.render.filepath='/home/hatch/workspace/goals/blender/files/stage3/stage3_god_view.png'
bpy.ops.render.render(write_still=True)
# oblique from SW looking NE along Guanxin Rd
cam.type='PERSP'; cam.lens=28
co.location=(-420,-420,420)
import mathutils
target=mathutils.Vector((220,380,0)); d=target-co.location
co.rotation_euler=d.to_track_quat('-Z','Y').to_euler()
s.render.filepath='/home/hatch/workspace/goals/blender/files/stage3/stage3_oblique.png'
bpy.ops.render.render(write_still=True)
print('RENDERED BOTH')
