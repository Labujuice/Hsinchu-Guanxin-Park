#!/usr/bin/env python3
"""Publish a latched GridMap covering Guanxin Park (including hills) for quad-sdk local_planner.

Cell ordering matches grid_map_core Eigen column-major layout (verified against GridMapMath):
- dim[0]: column_index (size = ny, stride = nx * ny), y decreases from +length_y/2 to -length_y/2
- dim[1]: row_index    (size = nx, stride = nx),      x decreases from +length_x/2 to -length_x/2
- data[c * nx + r] = value at (x(r), y(c))
"""

import os
import signal
import sys

import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import Float32MultiArray, MultiArrayDimension
from grid_map_msgs.msg import GridMap

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from park_hills import sample_terrain  # noqa: E402


class ParkTerrainMapPublisher(Node):
    def __init__(self):
        super().__init__('flat_terrain_map_publisher')
        self.declare_parameter('frame_id', 'map')
        self.declare_parameter('topic', '/mapping/terrain_map')
        self.declare_parameter('center_x', 172.0)
        self.declare_parameter('center_y', 293.0)
        self.declare_parameter('length_x', 140.0)
        self.declare_parameter('length_y', 160.0)
        self.declare_parameter('resolution', 0.5)
        self.declare_parameter('elevation', 0.0)

        frame_id = self.get_parameter('frame_id').value
        topic = self.get_parameter('topic').value
        center_x = float(self.get_parameter('center_x').value)
        center_y = float(self.get_parameter('center_y').value)
        length_x = float(self.get_parameter('length_x').value)
        length_y = float(self.get_parameter('length_y').value)
        resolution = float(self.get_parameter('resolution').value)
        elevation = float(self.get_parameter('elevation').value)

        qos = QoSProfile(
            history=HistoryPolicy.KEEP_LAST,
            depth=1,
            reliability=ReliabilityPolicy.RELIABLE,
            durability=DurabilityPolicy.TRANSIENT_LOCAL,
        )
        self.pub = self.create_publisher(GridMap, topic, qos)
        self.msg = self._build_grid_map(
            frame_id, center_x, center_y, length_x, length_y, resolution, elevation
        )
        self.pub.publish(self.msg)
        nx = int(round(length_x / resolution))
        ny = int(round(length_y / resolution))
        self.get_logger().info(
            f'Published transient_local park GridMap (with hills) on {topic} '
            f'(frame={frame_id}, center=({center_x}, {center_y}), '
            f'size={length_x}x{length_y}m, res={resolution}m, cells={nx}x{ny})'
        )

    @staticmethod
    def _make_layer(nx: int, ny: int, data: list) -> Float32MultiArray:
        arr = Float32MultiArray()
        arr.layout.dim = [
            MultiArrayDimension(label='column_index', size=ny, stride=nx * ny),
            MultiArrayDimension(label='row_index', size=nx, stride=nx),
        ]
        arr.layout.data_offset = 0
        arr.data = data
        return arr

    def _build_grid_map(
        self,
        frame_id: str,
        center_x: float,
        center_y: float,
        length_x: float,
        length_y: float,
        resolution: float,
        elevation: float,
    ) -> GridMap:
        nx = int(round(length_x / resolution))
        ny = int(round(length_y / resolution))
        lx = nx * resolution
        ly = ny * resolution
        x_max = center_x + lx * 0.5
        y_max = center_y + ly * 0.5

        total = nx * ny
        z_arr = [0.0] * total
        nx_arr = [0.0] * total
        ny_arr = [0.0] * total
        nz_arr = [1.0] * total
        trav_arr = [1.0] * total

        for c in range(ny):
            y = y_max - (c + 0.5) * resolution
            col_off = c * nx
            for r in range(nx):
                x = x_max - (r + 0.5) * resolution
                z, n_x, n_y, n_z = sample_terrain(x, y, elevation)
                idx = col_off + r
                z_arr[idx] = float(z)
                nx_arr[idx] = float(n_x)
                ny_arr[idx] = float(n_y)
                nz_arr[idx] = float(n_z)

        msg = GridMap()
        msg.header.frame_id = frame_id
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.info.resolution = resolution
        msg.info.length_x = lx
        msg.info.length_y = ly
        msg.info.pose.position.x = center_x
        msg.info.pose.position.y = center_y
        msg.info.pose.position.z = 0.0
        msg.info.pose.orientation.w = 1.0
        msg.outer_start_index = 0
        msg.inner_start_index = 0
        msg.basic_layers = ['z_inpainted']

        layer_specs = [
            ('z_inpainted', z_arr),
            ('z_smooth', z_arr),
            ('normal_vectors_x', nx_arr),
            ('normal_vectors_y', ny_arr),
            ('normal_vectors_z', nz_arr),
            ('smooth_normal_vectors_x', nx_arr),
            ('smooth_normal_vectors_y', ny_arr),
            ('smooth_normal_vectors_z', nz_arr),
            ('traversability', trav_arr),
        ]
        msg.layers = [name for name, _ in layer_specs]
        msg.data = [self._make_layer(nx, ny, vals) for _, vals in layer_specs]
        return msg


def main():
    rclpy.init()
    node = ParkTerrainMapPublisher()
    stop = False

    def _handle_sig(_sig, _frame):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, _handle_sig)
    signal.signal(signal.SIGINT, _handle_sig)
    try:
        while rclpy.ok() and not stop:
            rclpy.spin_once(node, timeout_sec=0.5)
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
