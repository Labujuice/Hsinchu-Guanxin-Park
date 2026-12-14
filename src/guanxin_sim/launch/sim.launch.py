import os
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess, OpaqueFunction, SetEnvironmentVariable
from launch.substitutions import LaunchConfiguration


def launch_setup(context, *args, **kwargs):
    pkg_dir = get_package_share_directory('guanxin_sim')
    world_arg = LaunchConfiguration('world').perform(context).strip()
    run_arg = LaunchConfiguration('run').perform(context).strip().lower()

    if os.path.isabs(world_arg):
        world_path = world_arg
    else:
        world_path = os.path.join(pkg_dir, 'worlds', world_arg)

    if not os.path.exists(world_path):
        raise FileNotFoundError(f"World file not found: {world_path}")

    cmd = ['gz', 'sim']
    if run_arg in ['true', '1', 'yes', 'on']:
        cmd.append('-r')
    cmd.append(world_path)

    return [ExecuteProcess(cmd=cmd, output='screen')]


def generate_launch_description():
    pkg_dir = get_package_share_directory('guanxin_sim')
    models_path = os.path.join(pkg_dir, 'models')

    existing_resource_path = os.environ.get('GZ_SIM_RESOURCE_PATH', '')
    combined_resource_path = f"{models_path}:{existing_resource_path}" if existing_resource_path else models_path

    return LaunchDescription([
        SetEnvironmentVariable(name='GZ_SIM_RESOURCE_PATH', value=combined_resource_path),
        SetEnvironmentVariable(name='SDF_PATH', value=combined_resource_path),
        SetEnvironmentVariable(name='GZ_FILE_PATH', value=combined_resource_path),
        DeclareLaunchArgument(
            'world',
            default_value='guanxin.sdf',
            description='World filename inside share/guanxin_sim/worlds/ or absolute path',
        ),
        DeclareLaunchArgument(
            'run',
            default_value='true',
            description='Run simulation immediately (-r) instead of starting paused',
        ),
        OpaqueFunction(function=launch_setup),
    ])
