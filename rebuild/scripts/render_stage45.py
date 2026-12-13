import bpy, math, mathutils
s=bpy.context.scene
s.render.engine='CYCLES'; s.cycles.samples=6; s.cycles.device='CPU'
w=bpy.data.worlds.new('w'); w.use_nodes=True
w.node_tree.nodes['Background'].inputs[0].default_value=(0.82,0.88,0.94,1)
w.node_tree.nodes['Background'].inputs[1].default_value=0.85
s.world=w
sun=bpy.data.lights.new('sun','SUN'); sun.energy=3.2; sun.angle=0.5
so=bpy.data.objects.new('sun',sun); s.collection.objects.link(so)
so.rotation_euler=(math.radians(48),0,math.radians(-35))
cam=bpy.data.cameras.new('cam'); cam.clip_end=4000
co=bpy.data.objects.new('cam',cam); s.collection.objects.link(co); s.camera=co
import os; out=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))+'/'
s.render.resolution_x=1400; s.render.resolution_y=1400
cam.type='ORTHO'; cam.ortho_scale=1180; co.location=(150,310,1200); co.rotation_euler=(0,0,0)
s.render.filepath=out+'stage45_god_view.png'; bpy.ops.render.render(write_still=True)
cam.type='PERSP'; cam.lens=30
co.location=(-380,-380,380)
d=mathutils.Vector((230,390,0))-co.location; co.rotation_euler=d.to_track_quat('-Z','Y').to_euler()
s.render.filepath=out+'stage45_oblique.png'; bpy.ops.render.render(write_still=True)
# street level on Guanxin Rd looking NE toward park
s.render.resolution_x=1400; s.render.resolution_y=900; cam.lens=24
co.location=(38,120,3.2)
d=mathutils.Vector((150,320,8))-co.location; co.rotation_euler=d.to_track_quat('-Z','Y').to_euler()
s.render.filepath=out+'stage45_street.png'; bpy.ops.render.render(write_still=True)
# station view
co.location=(330,470,26)
d=mathutils.Vector((430,555,6))-co.location; co.rotation_euler=d.to_track_quat('-Z','Y').to_euler()
s.render.filepath=out+'stage45_station.png'; bpy.ops.render.render(write_still=True)
print('RENDERED ALL')
