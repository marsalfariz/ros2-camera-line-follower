from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    EmitEvent,
    ExecuteProcess,
    LogInfo,
    RegisterEventHandler,
)
from launch.conditions import IfCondition, UnlessCondition
from launch.event_handlers import OnProcessExit
from launch.events import Shutdown
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    world = LaunchConfiguration('world_file')
    headless = LaunchConfiguration('headless')
    verify = LaunchConfiguration('verify')
    evidence = LaunchConfiguration('evidence_dir')

    server_with_display = ExecuteProcess(
        cmd=['ign', 'gazebo', '-r', '-s', world],
        condition=UnlessCondition(headless),
        output='screen',
    )
    server_sim = ExecuteProcess(
        cmd=['ign', 'gazebo', '-r', '-s', '--headless-rendering', world],
        condition=IfCondition(headless),
        output='screen',
    )
    gui = ExecuteProcess(
        cmd=['ign', 'gazebo', '-g'],
        condition=UnlessCondition(headless),
        output='screen',
    )
    camera_view = Node(
        package='image_tools',
        executable='showimage',
        name='line_camera_view',
        remappings=[('image', '/camera/image')],
        parameters=[{'reliability': 'best_effort'}],
        arguments=['--ros-args', '--log-level', 'warn'],
        condition=UnlessCondition(headless),
        output='screen',
    )
    bridge = Node(
        package='ros_gz_bridge',
        executable='parameter_bridge',
        arguments=[
            '/camera/image@sensor_msgs/msg/Image[ignition.msgs.Image',
            '/odom@nav_msgs/msg/Odometry[ignition.msgs.Odometry',
            '/cmd_vel@geometry_msgs/msg/Twist]ignition.msgs.Twist',
        ],
        output='screen',
    )
    controller = Node(package='line_follower', executable='follow', output='screen')
    verifier = Node(
        package='line_follower',
        executable='verify',
        parameters=[{'evidence_dir': ParameterValue(evidence, value_type=str)}],
        condition=IfCondition(verify),
        output='screen',
    )
    required_processes = [server_with_display, server_sim, controller, bridge, verifier]
    shutdown_handlers = [
        RegisterEventHandler(OnProcessExit(
            target_action=process,
            on_exit=[EmitEvent(event=Shutdown(reason='Line follower process exited'))],
        ))
        for process in required_processes
    ]
    return LaunchDescription([
        DeclareLaunchArgument('world_file'),
        DeclareLaunchArgument('headless', default_value='false'),
        DeclareLaunchArgument('verify', default_value='false'),
        DeclareLaunchArgument('evidence_dir', default_value='.'),
        *shutdown_handlers,
        RegisterEventHandler(OnProcessExit(
            target_action=gui,
            on_exit=[LogInfo(msg='Gazebo viewer closed. The simulator server is separate.')],
        )),
        *required_processes,
        gui,
        camera_view,
    ])
