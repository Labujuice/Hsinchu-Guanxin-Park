import os
import re

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    ExecuteProcess,
    GroupAction,
    IncludeLaunchDescription,
    OpaqueFunction,
    RegisterEventHandler,
    SetEnvironmentVariable,
    Shutdown,
    TimerAction,
)
from launch.event_handlers import OnProcessExit
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node, PushRosNamespace
import xacro
import yaml


def _join_paths(parts):
    seen = []
    for p in parts:
        if p and p not in seen:
            seen.append(p)
    return ':'.join(seen)


def _rewrite_dog_b_sdf(sdf_path: str, model_name: str) -> str:
    with open(sdf_path, 'r', encoding='utf-8') as f:
        xml = f.read()
    if '<model name="go2">' not in xml:
        raise RuntimeError(f'Expected <model name="go2"> in {sdf_path}')
    xml = xml.replace('<model name="go2">', f'<model name="{model_name}">', 1)
    xml = re.sub(r'/model/go2/', f'/model/{model_name}/', xml)
    # Raise foot friction to match guanxin_city ground/hills without overriding ODE min_depth
    # (overriding foot kp/min_depth caused phantom standing drift in Gazebo Harmonic ODE).
    xml = xml.replace('<mu>1.0</mu><mu2>1.0</mu2>', '<mu>1.2</mu><mu2>1.2</mu2>')
    # Tune PD from 300/12 -> 220/6.0: critically damped for rock-solid 2.0 m/s trots
    # (d=12 over-braked fast leg swings; d=2.5 under-damped bounce at sustained 2.0 m/s).
    xml = xml.replace(
        '<p_gain>300</p_gain><i_gain>0</i_gain><d_gain>12</d_gain>',
        '<p_gain>220</p_gain><i_gain>0</i_gain><d_gain>6.0</d_gain>',
    )
    return xml


def _launch_setup(context, *args, **kwargs):
    guanxin_share = get_package_share_directory('guanxin_sim')
    quad_utils_share = get_package_share_directory('quad_utils')
    go2_desc_share = get_package_share_directory('go2_description')
    sensor_desc_share = get_package_share_directory('sensor_description')
    gazebo_plugins_prefix = get_package_share_directory('gazebo_plugins')
    gazebo_plugins_lib = os.path.normpath(os.path.join(gazebo_plugins_prefix, '..', '..', 'lib'))

    world_arg = LaunchConfiguration('world').perform(context).strip()
    world_name = LaunchConfiguration('world_name').perform(context).strip()
    gui = LaunchConfiguration('gui').perform(context).strip().lower() in ('true', '1', 'yes', 'on')
    run_sim = LaunchConfiguration('run').perform(context).strip().lower() in ('true', '1', 'yes', 'on')
    use_sim_time = LaunchConfiguration('use_sim_time').perform(context).strip().lower() in ('true', '1', 'yes', 'on')
    dog_a_name = LaunchConfiguration('dog_a_name').perform(context).strip()
    dog_b_name = LaunchConfiguration('dog_b_name').perform(context).strip()
    dog_a_x = LaunchConfiguration('dog_a_x').perform(context).strip()
    dog_a_y = LaunchConfiguration('dog_a_y').perform(context).strip()
    dog_a_z = LaunchConfiguration('dog_a_z').perform(context).strip()
    dog_b_x = LaunchConfiguration('dog_b_x').perform(context).strip()
    dog_b_y = LaunchConfiguration('dog_b_y').perform(context).strip()
    dog_b_z = LaunchConfiguration('dog_b_z').perform(context).strip()
    dog_b_sim_clock = LaunchConfiguration('dog_b_sim_clock').perform(context).strip().lower() in ('true', '1', 'yes', 'on')
    dog_src_root = LaunchConfiguration('dog_for_gazebo_src').perform(context).strip()

    world_path = world_arg if os.path.isabs(world_arg) else os.path.join(guanxin_share, 'worlds', world_arg)
    if not os.path.isfile(world_path):
        raise FileNotFoundError(f'World file not found: {world_path}')

    dog_b_sdf_path = os.path.join(dog_src_root, 'go2_sim', 'models', 'go2', 'model.sdf')
    dog_b_ctrl_path = os.path.join(dog_src_root, 'go2_sim', 'scripts', 'gait_controller.py')
    if not os.path.isfile(dog_b_sdf_path):
        raise FileNotFoundError(f'Dog B SDF not found: {dog_b_sdf_path}')
    if not os.path.isfile(dog_b_ctrl_path):
        raise FileNotFoundError(f'Dog B controller not found: {dog_b_ctrl_path}')

    # IMPORTANT: Include go2_description/models (Dog A), NOT go2_sim/models (Dog B),
    # to avoid the model://go2 resource path collision. Dog B is spawned via rewritten XML.
    resource_path = _join_paths([
        os.path.join(guanxin_share, 'models'),
        os.path.join(go2_desc_share, 'models'),
        os.path.join(sensor_desc_share, 'models'),
        *os.environ.get('GZ_SIM_RESOURCE_PATH', '').split(':'),
    ])
    plugin_path = _join_paths([
        gazebo_plugins_lib,
        *os.environ.get('GZ_SIM_SYSTEM_PLUGIN_PATH', '').split(':'),
    ])

    env_actions = [
        SetEnvironmentVariable(name='GZ_SIM_RESOURCE_PATH', value=resource_path),
        SetEnvironmentVariable(name='SDF_PATH', value=resource_path),
        SetEnvironmentVariable(name='GZ_FILE_PATH', value=resource_path),
        SetEnvironmentVariable(name='GZ_SIM_SYSTEM_PLUGIN_PATH', value=plugin_path),
    ]

    gz_cmd = ['gz', 'sim']
    if run_sim:
        gz_cmd.append('-r')
    if not gui:
        gz_cmd.append('-s')
    gz_cmd.append(world_path)
    gz_proc = ExecuteProcess(
        cmd=gz_cmd,
        output='screen',
        additional_env={
            'GZ_SIM_RESOURCE_PATH': resource_path,
            'GZ_SIM_SYSTEM_PLUGIN_PATH': plugin_path,
        },
    )
    shutdown_on_gz_exit = RegisterEventHandler(
        OnProcessExit(target_action=gz_proc, on_exit=[Shutdown(reason='gz sim exited')])
    )

    # Global /clock bridge and world->map identity TF
    clock_bridge = Node(
        package='ros_gz_bridge',
        executable='parameter_bridge',
        name='clock_bridge',
        arguments=['/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock'],
        output='screen',
    )
    world_to_map_tf = Node(
        package='tf2_ros',
        executable='static_transform_publisher',
        name='world_to_map_tf',
        arguments=['0', '0', '0', '0', '0', '0', 'world', 'map'],
        parameters=[{'use_sim_time': use_sim_time}],
    )
    terrain_map_script = os.path.join(guanxin_share, 'scripts', 'flat_terrain_map_pub.py')
    terrain_map_pub = ExecuteProcess(
        cmd=[
            'python3', terrain_map_script,
            '--ros-args',
            '-p', 'frame_id:=map',
            '-p', f'topic:=/{dog_a_name}/terrain_map',
            '-p', f'center_x:={dog_a_x}',
            '-p', f'center_y:={dog_a_y}',
            '-p', 'length_x:=140.0',
            '-p', 'length_y:=160.0',
            '-p', 'resolution:=0.5',
            '-p', 'elevation:=0.0',
            '-p', f'use_sim_time:={"true" if use_sim_time else "false"}',
        ],
        output='screen',
    )

    # ---- Dog A: quad-sdk Unitree Go2 ----
    go2_urdf_path = os.path.join(go2_desc_share, 'models', 'go2', 'urdf', 'go2.urdf.xacro')
    go2_sdf_path = os.path.join(go2_desc_share, 'models', 'go2', 'go2.sdf.xacro')
    go2_cfg_path = os.path.join(quad_utils_share, 'config', 'go2.yaml')
    dog_a_urdf = xacro.process_file(go2_urdf_path).toxml()
    dog_a_sdf = xacro.process_file(
        go2_sdf_path,
        mappings={
            'namespace': dog_a_name,
            'controller_config_path': go2_cfg_path,
        },
    ).toxml()

    with open(go2_cfg_path, 'r', encoding='utf-8') as f:
        robot_config = yaml.safe_load(f)
    root_params = robot_config.get('/**', {}).get('ros__parameters', {})
    toe_names = [
        root_params.get(f'leg_{i}', {}).get('frames', {}).get('toe', f'toe{i}')
        for i in range(4)
    ]

    spawn_dog_a = Node(
        package='ros_gz_sim',
        executable='create',
        name='spawn_dog_a',
        output='screen',
        arguments=[
            '-world', world_name,
            '-name', dog_a_name,
            '-string', dog_a_sdf,
            '-x', dog_a_x,
            '-y', dog_a_y,
            '-z', dog_a_z,
        ],
        additional_env={
            'GZ_SIM_RESOURCE_PATH': resource_path,
            'GZ_SIM_SYSTEM_PLUGIN_PATH': plugin_path,
        },
    )

    imu_gz_topic = f'/world/{world_name}/model/{dog_a_name}/model/imu/link/link/sensor/imu_sensor/imu'
    toe_args = []
    toe_remaps = []
    for toe in toe_names:
        gz_t = f'/world/{world_name}/model/{dog_a_name}/link/{toe}/sensor/{toe}_contact/contact'
        toe_args.append(f'{gz_t}@ros_gz_interfaces/msg/Contacts[gz.msgs.Contacts')
        toe_remaps.append((gz_t, f'/{dog_a_name}/gazebo/{toe}_contact_states'))

    dog_a_imu_bridge = Node(
        package='ros_gz_bridge',
        executable='parameter_bridge',
        name='imu_bridge',
        arguments=[f'{imu_gz_topic}@sensor_msgs/msg/Imu[gz.msgs.IMU'],
        remappings=[(imu_gz_topic, f'/{dog_a_name}/imu')],
        parameters=[{'use_sim_time': use_sim_time}],
    )
    dog_a_contact_bridge = Node(
        package='ros_gz_bridge',
        executable='parameter_bridge',
        name='contact_state_bridge',
        arguments=toe_args,
        remappings=toe_remaps,
        parameters=[{'use_sim_time': use_sim_time}],
    )
    dog_a_rsp = Node(
        package='robot_state_publisher',
        executable='robot_state_publisher',
        name='robot_state_publisher',
        parameters=[{
            'robot_description': dog_a_urdf,
            'use_sim_time': use_sim_time,
        }],
    )

    spawn_jsb = ExecuteProcess(
        cmd=[
            'ros2', 'run', 'controller_manager', 'spawner',
            'joint_state_broadcaster',
            '--controller-manager', f'/{dog_a_name}/controller_manager',
            '--controller-manager-timeout', '120',
            '--switch-timeout', '180',
        ],
        output='screen',
    )
    spawn_jc = ExecuteProcess(
        cmd=[
            'ros2', 'run', 'controller_manager', 'spawner',
            'joint_controller',
            '--controller-manager', f'/{dog_a_name}/controller_manager',
            '--controller-manager-timeout', '120',
            '--switch-timeout', '180',
        ],
        output='screen',
    )
    chain_jc = RegisterEventHandler(
        OnProcessExit(target_action=spawn_jsb, on_exit=[spawn_jc])
    )

    dog_a_driver = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(quad_utils_share, 'launch', 'robot_driver.py')),
        launch_arguments={
            'robot_type': 'go2',
            'controller': 'inverse_dynamics',
            'estimator': 'comp_filter',
            'mocap': 'false',
            'is_hardware': 'false',
            'namespace': dog_a_name,
            'robot_description': dog_a_urdf,
            'use_sim_time': 'true' if use_sim_time else 'false',
        }.items(),
    )
    # Launch local_planner + body_force_estimator directly (instead of planning.py) so we can run
    # native use_twist_input:=true (never resets global_plan_timestamp -> zero SIGSEGV, native
    # terrain slope tracking!) while remapping local_plan -> local_plan_twist for jump injection.
    local_planner_pkg = get_package_share_directory('local_planner')
    nmpc_controller_pkg = get_package_share_directory('nmpc_controller')
    body_force_pkg = get_package_share_directory('body_force_estimator')
    dog_a_local_planner = Node(
        package='local_planner',
        executable='local_planner_node',
        name='local_planner',
        remappings=[('local_plan', 'local_plan_twist')],
        parameters=[
            os.path.join(local_planner_pkg, 'config', 'local_planner.yaml'),
            os.path.join(nmpc_controller_pkg, 'config', 'nmpc_controller.yaml'),
            os.path.join(local_planner_pkg, 'config', 'local_planner_topics.yaml'),
            go2_cfg_path,
            {
                'namespace': dog_a_name,
                'robot_type': 'go2',
                'robot_description': dog_a_urdf,
                'local_planner.use_twist_input': True,
                'nmpc_controller.enable_adaptive_complexity': False,
                'use_sim_time': use_sim_time,
            },
        ],
    )
    dog_a_body_force = Node(
        package='body_force_estimator',
        executable='body_force_estimator_node',
        name='body_force_estimator',
        parameters=[
            os.path.join(body_force_pkg, 'config', 'body_force_estimator.yaml'),
            os.path.join(body_force_pkg, 'config', 'body_force_estimator_topics.yaml'),
            {'use_sim_time': use_sim_time},
        ],
    )
    dog_a_plan_bridge_script = os.path.join(guanxin_share, 'scripts', 'dog_a_plan_bridge.py')
    dog_a_plan_bridge = ExecuteProcess(
        cmd=[
            'python3', dog_a_plan_bridge_script,
            '--ros-args',
            '-p', f'namespace:={dog_a_name}',
            '-p', 'jump_grf_z:=115.0',
            '-p', f'use_sim_time:={"true" if use_sim_time else "false"}',
        ],
        output='screen',
    )

    dog_a_group = GroupAction([
        PushRosNamespace(dog_a_name),
        dog_a_rsp,
        dog_a_imu_bridge,
        dog_a_contact_bridge,
        dog_a_driver,
        dog_a_local_planner,
        dog_a_body_force,
    ])

    teleop_mapper = Node(
        package='go2_sim',
        executable='teleop_mapper',
        name='teleop_mapper',
        output='screen',
        parameters=[{
            'robot_namespace': dog_a_name,
            'use_sim_time': use_sim_time,
            'max_vx': 2.0,
            'max_vy': 0.6,
            'max_wz': 1.2,
            'turbo_scale': 1.0,
            'auto_recovery': True,
        }],
    )

    # ---- Dog B: Standalone Go2 (remapped to dog_b_name without modifying submodule) ----
    dog_b_sdf = _rewrite_dog_b_sdf(dog_b_sdf_path, dog_b_name)
    spawn_dog_b = Node(
        package='ros_gz_sim',
        executable='create',
        name='spawn_dog_b',
        output='screen',
        arguments=[
            '-world', world_name,
            '-name', dog_b_name,
            '-string', dog_b_sdf,
            '-x', dog_b_x,
            '-y', dog_b_y,
            '-z', dog_b_z,
        ],
    )
    dog_b_runner_script = os.path.join(guanxin_share, 'scripts', 'dog_b_runner.py')
    dog_b_cmd = [
        'python3', dog_b_runner_script,
        '--controller-script', dog_b_ctrl_path,
        '--model-name', dog_b_name,
        '--world-name', world_name,
    ]
    if dog_b_sim_clock:
        dog_b_cmd.append('--use-sim-clock')
    dog_b_ctrl = ExecuteProcess(cmd=dog_b_cmd, output='screen')

    # Wait briefly for gz sim server to come up before spawning both robots
    spawn_timer = TimerAction(
        period=3.0,
        actions=[
            spawn_dog_a,
            spawn_dog_b,
            TimerAction(period=1.5, actions=[chain_jc, spawn_jsb]),
            dog_b_ctrl,
        ],
    )

    extra_actions = []
    if gui:
        # Aim the Gazebo GUI camera at both dogs on Guanxin Park lawn instead of world origin (0, 0).
        move_camera_cmd = (
            "for i in $(seq 1 25); do "
            "if gz service -s /gui/move_to/pose "
            "--reqtype gz.msgs.GUICamera --reptype gz.msgs.Boolean --timeout 2000 "
            "--req 'pose: {position: {x: 165.5, y: 294.5, z: 3.2}, "
            "orientation: {x: 0.0, y: 0.2133, z: 0.0, w: 0.9770}}' 2>/dev/null | grep -q 'true'; "
            "then echo '[dogs_in_park] GUI camera positioned at Guanxin Park.'; exit 0; fi; "
            "sleep 1; done; "
            "echo '[dogs_in_park] Warning: timed out positioning GUI camera.'"
        )
        extra_actions.append(
            TimerAction(period=6.0, actions=[ExecuteProcess(cmd=['bash', '-c', move_camera_cmd], output='screen')])
        )

    return env_actions + [
        gz_proc,
        shutdown_on_gz_exit,
        clock_bridge,
        world_to_map_tf,
        terrain_map_pub,
        dog_a_group,
        dog_a_plan_bridge,
        teleop_mapper,
        spawn_timer,
    ] + extra_actions


def generate_launch_description():
    default_dog_src = os.environ.get('DOG_FOR_GAZEBO_SRC', '/dog_ws/src/dog_for_gazebo')
    return LaunchDescription([
        DeclareLaunchArgument('world', default_value='guanxin.sdf'),
        DeclareLaunchArgument('world_name', default_value='guanxin_world'),
        DeclareLaunchArgument('gui', default_value='false'),
        DeclareLaunchArgument('run', default_value='true'),
        DeclareLaunchArgument('use_sim_time', default_value='true'),
        DeclareLaunchArgument('dog_a_name', default_value='robot_1'),
        DeclareLaunchArgument('dog_b_name', default_value='go2_standalone'),
        DeclareLaunchArgument('dog_a_x', default_value='172.0'),
        DeclareLaunchArgument('dog_a_y', default_value='293.0'),
        DeclareLaunchArgument('dog_a_z', default_value='0.40'),
        DeclareLaunchArgument('dog_b_x', default_value='172.0'),
        DeclareLaunchArgument('dog_b_y', default_value='296.0'),
        DeclareLaunchArgument('dog_b_z', default_value='0.42'),
        DeclareLaunchArgument('dog_b_sim_clock', default_value='true'),
        DeclareLaunchArgument('dog_for_gazebo_src', default_value=default_dog_src),
        OpaqueFunction(function=_launch_setup),
    ])
