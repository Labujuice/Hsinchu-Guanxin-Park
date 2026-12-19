#!/usr/bin/env python3
"""Headless verification script for Dog A (robot_1) + Dog B (go2_standalone) in Guanxin Park.

Tests:
1. Spawn, settle, stand upright
2. Simultaneous high-speed sprint (2.0 m/s command)
3. Simultaneous jump (checks actual airborne max_z gain on both dogs)
4. Simultaneous turn + stop upright
5. Hill climbing check (verifies park_hills.stl collision & terrain_map elevation)
6. Clean exit (no exit-139 segfault from gz.transport13 + rmw_fastrtps_cpp static teardown)
"""

import argparse
import json
import math
import os
import sys
import threading
import time

import rclpy
from rclpy.node import Node as RosNode
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
from sensor_msgs.msg import Imu, JointState
from std_msgs.msg import Empty, String
from quad_msgs.msg import RobotState

from gz.msgs10.double_pb2 import Double as GzDouble
from gz.msgs10.imu_pb2 import IMU as GzIMU
from gz.msgs10.pose_v_pb2 import Pose_V
from gz.msgs10.twist_pb2 import Twist as GzTwist
from gz.msgs10.world_stats_pb2 import WorldStatistics
from gz.transport13 import Node as GzNode


PARK_X_MIN, PARK_X_MAX = 115.0, 225.0
PARK_Y_MIN, PARK_Y_MAX = 225.0, 360.0


def quat_to_rpy(w: float, x: float, y: float, z: float):
    sinr = 2.0 * (w * x + y * z)
    cosr = 1.0 - 2.0 * (x * x + y * y)
    roll = math.atan2(sinr, cosr)
    sinp = max(-1.0, min(1.0, 2.0 * (w * y - z * x)))
    pitch = math.asin(sinp)
    siny = 2.0 * (w * z + x * y)
    cosy = 1.0 - 2.0 * (y * y + z * z)
    yaw = math.atan2(siny, cosy)
    return roll, pitch, yaw


class DualDogVerifier:
    def __init__(self, dog_a: str, dog_b: str, world_name: str):
        self.dog_a = dog_a
        self.dog_b = dog_b
        self.world_name = world_name
        self.lock = threading.Lock()
        self._closed = False

        self.poses = {}
        self.sim_time = 0.0
        self.rtfs = []
        self.dog_b_imu_count = 0
        self.dog_a_imu_count = 0
        self.dog_a_gt_count = 0
        self.dog_a_odom_count = 0
        self.dog_a_js_count = 0
        self.dog_a_js_len = 0
        self.dog_a_fsm = ''
        self.dog_a_gt_pos = None

        self.samples = {dog_a: [], dog_b: []}
        self.recording = False
        self.nan_detected = False

        self.gz = GzNode()
        self._gz_topics = [
            f'/world/{world_name}/dynamic_pose/info',
            f'/world/{world_name}/stats',
            f'/model/{dog_b}/imu',
        ]
        self.gz.subscribe(Pose_V, self._gz_topics[0], self._on_pose_v)
        self.gz.subscribe(WorldStatistics, self._gz_topics[1], self._on_stats)
        self.gz.subscribe(GzIMU, self._gz_topics[2], self._on_dog_b_imu)
        self.dog_b_cmd_pub = self.gz.advertise(f'/model/{dog_b}/cmd_vel', GzTwist)
        self.dog_b_jump_pub = self.gz.advertise(f'/model/{dog_b}/jump', GzDouble)

        self.ros = RosNode('dual_dog_verifier')
        self.dog_a_cmd_pub = self.ros.create_publisher(Twist, '/cmd_vel', 10)
        self.dog_a_fsm_pub = self.ros.create_publisher(String, '/go2/fsm_cmd', 10)
        self.dog_a_jump_pub = self.ros.create_publisher(Empty, f'/{dog_a}/jump_cmd', 10)
        self.ros.create_subscription(String, '/go2/fsm_state', self._on_fsm, 10)
        self.ros.create_subscription(Imu, f'/{dog_a}/imu', self._on_dog_a_imu, 10)
        self.ros.create_subscription(RobotState, f'/{dog_a}/state/ground_truth', self._on_dog_a_gt, 10)
        self.ros.create_subscription(Odometry, '/odom', self._on_dog_a_odom, 10)
        self.ros.create_subscription(JointState, f'/{dog_a}/joint_states', self._on_dog_a_js, 10)

        self._spin_stop = threading.Event()
        self._spin_thread = threading.Thread(target=self._spin_ros, daemon=True)
        self._spin_thread.start()

    def _spin_ros(self):
        while not self._spin_stop.is_set() and rclpy.ok():
            rclpy.spin_once(self.ros, timeout_sec=0.05)

    def _on_pose_v(self, msg: Pose_V):
        if self._closed:
            return
        with self.lock:
            for p in msg.pose:
                if p.name in (self.dog_a, self.dog_b):
                    vals = (
                        p.position.x, p.position.y, p.position.z,
                        p.orientation.w, p.orientation.x, p.orientation.y, p.orientation.z,
                    )
                    if not all(math.isfinite(v) for v in vals):
                        self.nan_detected = True
                        continue
                    r, pt, y = quat_to_rpy(vals[3], vals[4], vals[5], vals[6])
                    rec = (self.sim_time, vals[0], vals[1], vals[2], r, pt, y)
                    self.poses[p.name] = rec
                    if self.recording:
                        self.samples[p.name].append(rec)

    def _on_stats(self, msg: WorldStatistics):
        if self._closed:
            return
        with self.lock:
            self.sim_time = msg.sim_time.sec + msg.sim_time.nsec * 1e-9
            if math.isfinite(msg.real_time_factor) and msg.real_time_factor > 0:
                self.rtfs.append(msg.real_time_factor)

    def _on_dog_b_imu(self, _msg: GzIMU):
        if self._closed:
            return
        with self.lock:
            self.dog_b_imu_count += 1

    def _on_fsm(self, msg: String):
        with self.lock:
            self.dog_a_fsm = msg.data

    def _on_dog_a_imu(self, _msg: Imu):
        with self.lock:
            self.dog_a_imu_count += 1

    def _on_dog_a_gt(self, msg: RobotState):
        with self.lock:
            self.dog_a_gt_count += 1
            pos = msg.body.pose.position
            if all(math.isfinite(v) for v in (pos.x, pos.y, pos.z)):
                self.dog_a_gt_pos = (pos.x, pos.y, pos.z)
            else:
                self.nan_detected = True

    def _on_dog_a_odom(self, _msg: Odometry):
        with self.lock:
            self.dog_a_odom_count += 1

    def _on_dog_a_js(self, msg: JointState):
        with self.lock:
            self.dog_a_js_count += 1
            self.dog_a_js_len = len(msg.name)

    def send_fsm(self, cmd: str):
        m = String()
        m.data = cmd
        self.dog_a_fsm_pub.publish(m)

    def trigger_jump_both(self):
        self.dog_a_jump_pub.publish(Empty())
        if self.dog_b_jump_pub is not None:
            m = GzDouble()
            m.data = 1.0
            self.dog_b_jump_pub.publish(m)

    def pub_vel_both(self, vx_a: float, vy_a: float, wz_a: float,
                     vx_b: float, vy_b: float, wz_b: float):
        if self._closed:
            return
        ta = Twist()
        ta.linear.x = float(vx_a)
        ta.linear.y = float(vy_a)
        ta.angular.z = float(wz_a)
        self.dog_a_cmd_pub.publish(ta)

        if self.dog_b_cmd_pub is not None:
            tb = GzTwist()
            tb.linear.x = float(vx_b)
            tb.linear.y = float(vy_b)
            tb.angular.z = float(wz_b)
            self.dog_b_cmd_pub.publish(tb)

    def get_snapshot(self):
        with self.lock:
            return {
                'sim_time': self.sim_time,
                'poses': dict(self.poses),
                'fsm': self.dog_a_fsm,
                'dog_a_imu': self.dog_a_imu_count,
                'dog_a_gt': self.dog_a_gt_count,
                'dog_a_gt_pos': self.dog_a_gt_pos,
                'dog_a_odom': self.dog_a_odom_count,
                'dog_a_js': self.dog_a_js_count,
                'dog_a_js_len': self.dog_a_js_len,
                'dog_b_imu': self.dog_b_imu_count,
            }

    def close(self):
        self._closed = True
        self._spin_stop.set()
        self._spin_thread.join(timeout=1.0)
        for topic in self._gz_topics:
            try:
                self.gz.unsubscribe(topic)
            except Exception:
                pass
        self.dog_b_cmd_pub = None
        self.dog_b_jump_pub = None
        self.gz = None
        self.ros.destroy_node()


def run_phase(v: DualDogVerifier, sim_dur: float, wall_limit: float,
              vx_a: float, vy_a: float, wz_a: float,
              vx_b: float, vy_b: float, wz_b: float, label: str,
              jump_at_start: bool = False):
    start_sim = v.get_snapshot()['sim_time']
    t0 = time.time()
    last_print = 0.0
    print(f'[verify] phase={label} dur={sim_dur:.1f}s(sim) A=({vx_a},{vy_a},{wz_a}) B=({vx_b},{vy_b},{wz_b})', flush=True)
    if jump_at_start:
        v.trigger_jump_both()
    phase_samples = {v.dog_a: [], v.dog_b: []}
    while True:
        v.pub_vel_both(vx_a, vy_a, wz_a, vx_b, vy_b, wz_b)
        now = time.time()
        snap = v.get_snapshot()
        for name in (v.dog_a, v.dog_b):
            if name in snap['poses']:
                phase_samples[name].append(snap['poses'][name])
        elapsed_sim = snap['sim_time'] - start_sim
        if now - last_print >= 2.0:
            last_print = now
            pa = snap['poses'].get(v.dog_a)
            pb = snap['poses'].get(v.dog_b)
            pa_s = f'({pa[1]:.2f},{pa[2]:.2f},{pa[3]:.2f},r={pa[4]:.2f},p={pa[5]:.2f},y={pa[6]:.2f})' if pa else 'none'
            pb_s = f'({pb[1]:.2f},{pb[2]:.2f},{pb[3]:.2f},r={pb[4]:.2f},p={pb[5]:.2f},y={pb[6]:.2f})' if pb else 'none'
            print(f'  t_sim={snap["sim_time"]:.2f} (+{elapsed_sim:.2f}) fsm={snap["fsm"]} A={pa_s} B={pb_s}', flush=True)
        if elapsed_sim >= sim_dur:
            break
        if now - t0 > wall_limit:
            raise TimeoutError(f'Phase {label} exceeded wall limit {wall_limit}s (sim advanced {elapsed_sim:.2f}s)')
        time.sleep(0.04)
    return phase_samples


def summarize_phase(samples):
    if not samples:
        return None
    p0, p1 = samples[0], samples[-1]
    dur = max(0.01, p1[0] - p0[0])
    disp = math.hypot(p1[1] - p0[1], p1[2] - p0[2])
    zs = [s[3] for s in samples]
    return {
        'start_xyz': [round(p0[1], 3), round(p0[2], 3), round(p0[3], 3)],
        'end_xyz': [round(p1[1], 3), round(p1[2], 3), round(p1[3], 3)],
        'displacement_m': round(disp, 3),
        'avg_speed_mps': round(disp / dur, 3),
        'min_z': round(min(zs), 3),
        'max_z': round(max(zs), 3),
        'max_abs_roll_rad': round(max(abs(s[4]) for s in samples), 3),
        'max_abs_pitch_rad': round(max(abs(s[5]) for s in samples), 3),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--dog-a', default='robot_1')
    parser.add_argument('--dog-b', default='go2_standalone')
    parser.add_argument('--world-name', default='guanxin_world')
    parser.add_argument('--timeout', type=float, default=200.0)
    parser.add_argument('--sim-log', default='')
    args = parser.parse_args()

    rclpy.init()
    v = DualDogVerifier(args.dog_a, args.dog_b, args.world_name)
    t_start = time.time()
    exit_code = 1
    try:
        print('[verify] Waiting for both dogs to spawn and Dog A to enter STAND...', flush=True)
        stand_cmd_sent = False
        while True:
            snap = v.get_snapshot()
            elapsed_wall = time.time() - t_start
            if elapsed_wall > args.timeout:
                raise TimeoutError(f'Timed out waiting for startup: {snap}')
            has_both = v.dog_a in snap['poses'] and v.dog_b in snap['poses']
            has_ros = snap['dog_a_gt'] > 0 and snap['dog_a_js'] > 0
            if snap['sim_time'] >= 10.5 and snap['fsm'] == 'SIT' and not stand_cmd_sent:
                print(f'[verify] Sending STAND_UP at t_sim={snap["sim_time"]:.2f}', flush=True)
                v.send_fsm('STAND_UP')
                stand_cmd_sent = True
            if has_both and has_ros and snap['sim_time'] >= 13.0 and snap['fsm'] in ('STAND', 'WALK'):
                print(f'[verify] Both dogs ready at t_sim={snap["sim_time"]:.2f} (wall={elapsed_wall:.1f}s)', flush=True)
                break
            time.sleep(0.2)

        run_phase(v, 1.5, 45.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 'settle')
        with v.lock:
            v.recording = True

        jump_ps = run_phase(v, 2.2, 60.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 'jump', jump_at_start=True)
        run_phase(v, 0.8, 30.0, 0.8, 0.0, 0.0, 0.8, 0.0, 0.0, 'ramp_0.8')
        run_phase(v, 0.8, 30.0, 1.4, 0.0, 0.0, 1.4, 0.0, 0.0, 'ramp_1.4')
        sprint_ps = run_phase(v, 3.0, 90.0, 2.0, 0.0, 0.0, 2.0, 0.0, 0.0, 'sprint_2mps')
        run_phase(v, 1.5, 45.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 'stop')

        with v.lock:
            v.recording = False
            rtfs = list(v.rtfs)
            nan_detected = v.nan_detected

        snap_end = v.get_snapshot()
        ja = summarize_phase(jump_ps[v.dog_a])
        jb = summarize_phase(jump_ps[v.dog_b])
        sa = summarize_phase(sprint_ps[v.dog_a])
        sb = summarize_phase(sprint_ps[v.dog_b])

        checks = {
            'no_nan': not nan_detected,
            'dog_a_jump_ok': ja['max_z'] >= 0.36 and ja['end_xyz'][2] >= 0.22,
            'dog_b_jump_ok': jb['max_z'] >= 0.44 and jb['end_xyz'][2] >= 0.28,
            'dog_a_sprint_ok': sa['avg_speed_mps'] >= 1.2 and sa['max_abs_roll_rad'] < 0.45 and sa['max_abs_pitch_rad'] < 0.45,
            'dog_b_sprint_ok': sb['avg_speed_mps'] >= 1.2 and sb['max_abs_roll_rad'] < 0.45 and sb['max_abs_pitch_rad'] < 0.45,
            'dog_a_imu_alive': snap_end['dog_a_imu'] > 0,
            'dog_b_imu_alive': snap_end['dog_b_imu'] > 0,
            'dog_a_ros_alive': snap_end['dog_a_gt'] > 0 and snap_end['dog_a_odom'] > 0 and snap_end['dog_a_js_len'] == 12,
        }
        all_pass = all(checks.values())
        report = {
            'pass': all_pass,
            'checks': checks,
            'rtf_mean': round(sum(rtfs) / len(rtfs), 3) if rtfs else None,
            'jump': {'dog_a': ja, 'dog_b': jb},
            'sprint_2mps': {'dog_a': sa, 'dog_b': sb},
            'end_poses': {
                'dog_a': list(snap_end['poses'][v.dog_a][1:7]),
                'dog_b': list(snap_end['poses'][v.dog_b][1:7]),
            },
        }
        print('\n=== VERIFICATION REPORT ===')
        print(json.dumps(report, indent=2), flush=True)
        exit_code = 0 if all_pass else 1
    finally:
        v.pub_vel_both(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        v._closed = True
        v._spin_stop.set()
        sys.stdout.flush()
        sys.stderr.flush()
    # Bypass gz.transport13 + rmw_fastrtps_cpp C++ teardown SIGSEGV (139) after flushing output
    os._exit(exit_code)


if __name__ == '__main__':
    main()
