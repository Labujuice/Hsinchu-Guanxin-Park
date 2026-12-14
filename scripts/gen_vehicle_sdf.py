#!/usr/bin/env python3
"""Generate model.config/model.sdf for each vehicle (Ackermann cars, tracked M4)."""
import os, json
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPECS=json.load(open(os.path.join(ROOT,'models','vehicle_specs.json')))

def wheel_link(name,x,y,z,r,w):
    return f'''    <link name="{name}">
      <pose>{x:.3f} {y:.3f} {z:.3f} 0 0 0</pose>
      <inertial><mass>12</mass><inertia><ixx>0.6</ixx><iyy>0.6</iyy><izz>0.6</izz></inertia></inertial>
      <visual name="v"><geometry><mesh><uri>model://{{MODEL}}/meshes/wheel.glb</uri></mesh></geometry></visual>
      <collision name="c"><geometry><cylinder><radius>{r}</radius><length>{w}</length></cylinder></geometry>
        <surface><friction><ode><mu>1.2</mu><mu2>1.2</mu2></ode></friction></surface></collision>
    </link>'''

def car_sdf(name,s):
    wb,tr,r,w=s['wheelbase'],s['track'],s['wheel_r'],s['wheel_w']
    fx,rx=wb/2,-wb/2; fy=tr/2
    mass={'model_y_juniper':1995,'corolla_2015':1320,'gr_yaris':1280}[name]
    links='';joints=''
    for side,sgn in [('left',1),('right',-1)]:
        links+=f'''    <link name="steer_{side}"><pose>{fx:.3f} {sgn*fy:.3f} {r:.3f} 0 0 0</pose>
      <inertial><mass>2</mass><inertia><ixx>0.05</ixx><iyy>0.05</iyy><izz>0.05</izz></inertia></inertial></link>
'''
        joints+=f'''    <joint name="steer_{side}_joint" type="revolute">
      <parent>chassis</parent><child>steer_{side}</child><axis><xyz>0 0 1</xyz>
      <limit><lower>{-s['max_steer']}</lower><upper>{s['max_steer']}</upper><effort>100000</effort><velocity>2</velocity></limit></axis></joint>
'''
        links+=wheel_link(f'wheel_front_{side}',0,0,0,r,w).replace('{MODEL}',name)
        joints+=f'''    <joint name="wheel_front_{side}_joint" type="revolute">
      <parent>steer_{side}</parent><child>wheel_front_{side}</child><axis><xyz>0 1 0</xyz></axis></joint>
'''
        links+=wheel_link(f'wheel_rear_{side}',rx,sgn*fy,r,r,w).replace('{MODEL}',name)
        joints+=f'''    <joint name="wheel_rear_{side}_joint" type="revolute">
      <parent>chassis</parent><child>wheel_rear_{side}</child><axis><xyz>0 1 0</xyz></axis></joint>
'''
    return f'''<?xml version="1.0"?>
<sdf version="1.10">
  <model name="{name}">
    <link name="chassis">
      <pose>0 0 0 0 0 0</pose>
      <inertial><pose>0 0 {s['H']/2:.2f} 0 0 0</pose><mass>{mass}</mass>
        <inertia><ixx>{mass*0.35:.0f}</ixx><iyy>{mass*1.1:.0f}</iyy><izz>{mass*1.25:.0f}</izz></inertia></inertial>
      <visual name="body"><geometry><mesh><uri>model://{name}/meshes/body.glb</uri></mesh></geometry></visual>
      <collision name="body_col"><pose>0 0 {s['H']/2:.2f} 0 0 0</pose>
        <geometry><box><size>{s['L']*0.96:.2f} {s['W']*0.94:.2f} {s['H']*0.85:.2f}</size></box></geometry></collision>
      <sensor name="driver_cam" type="camera">
        <pose>{s['L']*0.02:.2f} {-s['W']*0.20:.2f} {s['H']*0.78:.2f} 0 0 0</pose>
        <camera><horizontal_fov>1.9</horizontal_fov><image><width>1280</width><height>720</height></image></camera>
        <always_on>true</always_on><update_rate>30</update_rate>
        <topic>/model/{name}/driver_cam</topic>
      </sensor>
      <sensor name="chase_cam" type="camera">
        <pose>{-s['L']*1.35:.2f} 0 {s['H']*1.9:.2f} 0 0.32 0</pose>
        <camera><horizontal_fov>1.4</horizontal_fov><image><width>1280</width><height>720</height></image></camera>
        <always_on>true</always_on><update_rate>30</update_rate>
        <topic>/model/{name}/chase_cam</topic>
      </sensor>
    </link>
{links}{joints}
    <plugin filename="gz-sim-ackermann-steering-system" name="gz::sim::systems::AckermannSteering">
      <left_joint>wheel_front_left_joint</left_joint>
      <left_joint>wheel_rear_left_joint</left_joint>
      <right_joint>wheel_front_right_joint</right_joint>
      <right_joint>wheel_rear_right_joint</right_joint>
      <left_steering_joint>steer_left_joint</left_steering_joint>
      <right_steering_joint>steer_right_joint</right_steering_joint>
      <wheel_base>{wb:.3f}</wheel_base>
      <wheel_separation>{tr:.3f}</wheel_separation>
      <steering_limit>{s['max_steer']}</steering_limit>
      <steer_p_gain>20</steer_p_gain>
      <min_velocity>-{s['max_speed']*0.35:.1f}</min_velocity>
      <max_velocity>{s['max_speed']}</max_velocity>
      <min_acceleration>-{s['accel']*1.6:.1f}</min_acceleration>
      <max_acceleration>{s['accel']}</max_acceleration>
      <topic>/model/{name}/cmd_vel</topic>
    </plugin>
    <plugin filename="gz-sim-track-controller-system" name="gz::sim::systems::TrackController">
      <link>left_track</link><min_velocity>-6</min_velocity><max_velocity>10.8</max_velocity>
      <min_acceleration>-3</min_acceleration><max_acceleration>2</max_acceleration>
    </plugin>
    <plugin filename="gz-sim-track-controller-system" name="gz::sim::systems::TrackController">
      <link>right_track</link><min_velocity>-6</min_velocity><max_velocity>10.8</max_velocity>
      <min_acceleration>-3</min_acceleration><max_acceleration>2</max_acceleration>
    </plugin>
  </model>
</sdf>
'''

def tank_sdf():
    name='m4_sherman'
    return f'''<?xml version="1.0"?>
<sdf version="1.10">
  <model name="{name}">
    <link name="chassis">
      <inertial><pose>0 0 0.9 0 0 0</pose><mass>30000</mass>
        <inertia><ixx>18000</ixx><iyy>42000</iyy><izz>48000</izz></inertia></inertial>
      <visual name="hull"><geometry><mesh><uri>model://{name}/meshes/body.glb</uri></mesh></geometry></visual>
      <collision name="hull_col"><pose>0 0 0.85 0 0 0</pose>
        <geometry><box><size>5.7 2.55 1.7</size></box></geometry></collision>
      <sensor name="driver_cam" type="camera">
        <pose>1.9 -0.55 1.85 0 0 0</pose>
        <camera><horizontal_fov>1.7</horizontal_fov><image><width>1280</width><height>720</height></image></camera>
        <always_on>true</always_on><update_rate>30</update_rate><topic>/model/{name}/driver_cam</topic>
      </sensor>
      <sensor name="chase_cam" type="camera">
        <pose>-8.5 0 5.2 0 0.32 0</pose>
        <camera><horizontal_fov>1.4</horizontal_fov><image><width>1280</width><height>720</height></image></camera>
        <always_on>true</always_on><update_rate>30</update_rate><topic>/model/{name}/chase_cam</topic>
      </sensor>
    </link>
    <link name="left_track"><pose>0 1.05 0.42 0 0 0</pose>
      <inertial><mass>800</mass><inertia><ixx>300</ixx><iyy>900</iyy><izz>900</izz></inertia></inertial>
      <collision name="c"><geometry><box><size>5.4 0.55 0.84</size></box></geometry></collision></link>
    <link name="right_track"><pose>0 -1.05 0.42 0 0 0</pose>
      <inertial><mass>800</mass><inertia><ixx>300</ixx><iyy>900</iyy><izz>900</izz></inertia></inertial>
      <collision name="c"><geometry><box><size>5.4 0.55 0.84</size></box></geometry></collision></link>
    <joint name="left_track_joint" type="fixed"><parent>chassis</parent><child>left_track</child></joint>
    <joint name="right_track_joint" type="fixed"><parent>chassis</parent><child>right_track</child></joint>
    <link name="turret">
      <pose>0.2 0 1.55 0 0 0</pose>
      <inertial><mass>4500</mass><inertia><ixx>2600</ixx><iyy>3400</iyy><izz>3400</izz></inertia></inertial>
      <visual name="turret_v"><geometry><mesh><uri>model://{name}/meshes/turret.glb</uri></mesh></geometry></visual>
      <collision name="turret_col"><pose>0.3 0 0.45 0 0 0</pose>
        <geometry><box><size>4.6 1.9 0.9</size></box></geometry></collision>
    </link>
    <joint name="turret_joint" type="revolute">
      <parent>chassis</parent><child>turret</child><axis><xyz>0 0 1</xyz></axis>
    </joint>
    <plugin filename="gz-sim-joint-position-controller-system" name="gz::sim::systems::JointPositionController">
      <joint_name>turret_joint</joint_name>
      <topic>/model/{name}/turret_cmd</topic>
      <p_gain>80000</p_gain><i_gain>0</i_gain><d_gain>12000</d_gain>
      <cmd_max>60000</cmd_max><cmd_min>-60000</cmd_min>
    </plugin>
    <plugin filename="gz-sim-tracked-vehicle-system" name="gz::sim::systems::TrackedVehicle">
      <left_track>
        <link>left_track</link></left_track>
      <right_track>
        <link>right_track</link></right_track>
      <tracks_separation>2.1</tracks_separation>
      <tracks_height>0.84</tracks_height>
      <topic>/model/{name}/cmd_vel</topic>
    </plugin>
    <plugin filename="gz-sim-track-controller-system" name="gz::sim::systems::TrackController">
      <link>left_track</link><min_velocity>-6</min_velocity><max_velocity>10.8</max_velocity>
      <min_acceleration>-3</min_acceleration><max_acceleration>2</max_acceleration>
    </plugin>
    <plugin filename="gz-sim-track-controller-system" name="gz::sim::systems::TrackController">
      <link>right_track</link><min_velocity>-6</min_velocity><max_velocity>10.8</max_velocity>
      <min_acceleration>-3</min_acceleration><max_acceleration>2</max_acceleration>
    </plugin>
  </model>
</sdf>
'''

for name,s in SPECS.items():
    d=os.path.join(ROOT,'models',name); os.makedirs(d,exist_ok=True)
    open(os.path.join(d,'model.sdf'),'w').write(car_sdf(name,s))
    open(os.path.join(d,'model.config'),'w').write(
      f'<?xml version="1.0"?>\n<model><name>{name}</name><version>1.0</version><sdf version="1.10">model.sdf</sdf></model>\n')
    print('SDF',name)
d=os.path.join(ROOT,'models','m4_sherman')
open(os.path.join(d,'model.sdf'),'w').write(tank_sdf())
open(os.path.join(d,'model.config'),'w').write(
  '<?xml version="1.0"?>\n<model><name>m4_sherman</name><version>1.0</version><sdf version="1.10">model.sdf</sdf></model>\n')
print('SDF m4_sherman')
