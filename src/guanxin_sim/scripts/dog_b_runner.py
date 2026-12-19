#!/usr/bin/env python3
"""Wrapper around dog_for_gazebo's standalone Go2 gait_controller.py.

Without modifying the external/dog_for_gazebo submodule, this script:
1. Remaps /model/go2/ topics to /model/<model_name>/ so Dog B coexists with Dog A.
2. Drives control from Gazebo /clock (simulation time) so gait phase, jump timing,
   and cmd_vel watchdog stay accurate when RTF < 1.0.
3. Upgrades stability, speed (up to 2.0 m/s), and jumping via:
   - Phase-integrated speed-adaptive trot cadence (no phase jumps or foot drag)
   - Internal acceleration ramping (prevents step-command pitch flips)
   - Closed-loop roll/pitch PD + yaw-rate damping
   - Stride clamping in both trot and walk modes (prevents IK saturation flips)
   - Symmetric crouch -> explosive extend -> tuck -> soft-land jump sequence
"""

import argparse
import importlib.util
import math
import os
import signal
import sys
import threading
import time

from gz.msgs10.clock_pb2 import Clock
from gz.msgs10.double_pb2 import Double
from gz.msgs10.imu_pb2 import IMU
from gz.msgs10.pose_v_pb2 import Pose_V
from gz.msgs10.twist_pb2 import Twist
from gz.transport13 import Node

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from park_hills import sample_terrain  # noqa: E402


class _RemappedNode:
    """Thin proxy over gz.transport13.Node that rewrites /model/go2/ topics."""

    def __init__(self, inner: Node, model_name: str):
        self._inner = inner
        self._src_prefix = '/model/go2/'
        self._dst_prefix = f'/model/{model_name}/'

    def _remap(self, topic: str) -> str:
        if topic.startswith(self._src_prefix):
            return self._dst_prefix + topic[len(self._src_prefix):]
        return topic

    def advertise(self, topic, msg_type):
        return self._inner.advertise(self._remap(topic), msg_type)

    def subscribe(self, msg_type, topic, callback):
        return self._inner.subscribe(msg_type, self._remap(topic), callback)


def _load_gait_module(script_path: str):
    spec = importlib.util.spec_from_file_location('go2_gait_controller', script_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f'Failed to load module from {script_path}')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _slew(cur: float, tgt: float, max_delta: float) -> float:
    d = tgt - cur
    if d > max_delta:
        return cur + max_delta
    if d < -max_delta:
        return cur - max_delta
    return tgt


class StableGo2Controller:
    """Drop-in replacement loop reusing submodule constants and ik()."""

    def __init__(self, mod, node, model_name: str = 'go2_standalone', raw_node: Node = None, world_name: str = 'guanxin_world'):
        self._mod = mod
        self.node = node
        self._model_name = model_name
        self._lock = threading.Lock()
        self._world_pose = None  # (x, y, yaw)

        # Target & ramped velocity state
        self.cmd_vx = 0.0
        self.cmd_vy = 0.0
        self.cmd_yaw = 0.0
        self._cmd_dirty = False
        self._cmd_t = None
        self.vx = 0.0
        self.vy = 0.0
        self.yaw = 0.0

        self.height_target = 0.32
        self.height = 0.32
        self.gait = 0  # 0=trot, 1=walk
        self.roll = 0.0
        self.pitch = 0.0
        self.yaw_now = 0.0
        self.yaw_target = None
        self.roll_rate = 0.0
        self.pitch_rate = 0.0
        self.yaw_rate = 0.0
        self._roll_rate_f = 0.0
        self._pitch_rate_f = 0.0
        self._pitch_slow = 0.0

        self.jump_t = None
        self._jump_prev_height = 0.32
        self._phase = 0.0
        self._last_t = None

        self.cmd_timeout = float(os.environ.get('GO2_CMD_TIMEOUT', '0.5'))
        self.pubs = {
            f'{leg}_{j}': self.node.advertise(f'/model/go2/{leg}_{j}_cmd', Double)
            for leg in mod.LEGS
            for j in ('hip', 'thigh', 'calf')
        }
        self.node.subscribe(Twist, '/model/go2/cmd_vel', self._on_cmd)
        self.node.subscribe(Double, '/model/go2/posture', self._on_posture)
        self.node.subscribe(IMU, '/model/go2/imu', self._on_imu)
        self.node.subscribe(Double, '/model/go2/jump', self._on_jump)
        self.node.subscribe(Double, '/model/go2/gait', self._on_gait)
        if raw_node is not None and world_name:
            raw_node.subscribe(Pose_V, f'/world/{world_name}/dynamic_pose/info', self._on_world_pose)

    def _on_world_pose(self, m: Pose_V):
        for p in m.pose:
            if p.name == self._model_name:
                q = p.orientation
                yaw = math.atan2(
                    2.0 * (q.w * q.z + q.x * q.y),
                    1.0 - 2.0 * (q.y * q.y + q.z * q.z),
                )
                vals = (p.position.x, p.position.y, yaw)
                if all(math.isfinite(v) for v in vals):
                    self._world_pose = vals
                break

    def _on_cmd(self, m: Twist):
        vx, vy, yaw = m.linear.x, m.linear.y, m.angular.z
        if not (math.isfinite(vx) and math.isfinite(vy) and math.isfinite(yaw)):
            return
        with self._lock:
            self.cmd_vx = max(-1.5, min(2.2, vx))
            self.cmd_vy = max(-0.8, min(0.8, vy))
            self.cmd_yaw = max(-2.0, min(2.0, yaw))
            self._cmd_dirty = True

    def _on_posture(self, m: Double):
        if not math.isfinite(m.data):
            return
        with self._lock:
            self.height_target = 0.09 if m.data < 0 else max(0.09, min(0.39, m.data))

    def _on_jump(self, m: Double):
        if not math.isfinite(m.data):
            return
        with self._lock:
            if self.jump_t is None and m.data > 0:
                self.jump_t = -1.0

    def _on_gait(self, m: Double):
        if not math.isfinite(m.data):
            return
        with self._lock:
            self.gait = 1 if m.data >= 0.5 else 0

    def _on_imu(self, m: IMU):
        q = m.orientation
        self.roll = math.atan2(2.0 * (q.w * q.x + q.y * q.z), 1.0 - 2.0 * (q.x * q.x + q.y * q.y))
        self.pitch = math.asin(max(-1.0, min(1.0, 2.0 * (q.w * q.y - q.z * q.x))))
        self.yaw_now = math.atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))
        self.roll_rate = m.angular_velocity.x
        self.pitch_rate = m.angular_velocity.y
        self.yaw_rate = m.angular_velocity.z
        a = 0.15
        self._roll_rate_f = (1.0 - a) * self._roll_rate_f + a * self.roll_rate
        self._pitch_rate_f = (1.0 - a) * self._pitch_rate_f + a * self.pitch_rate

    def step(self, t: float):
        dt = 0.004 if self._last_t is None else max(0.0, min(0.03, t - self._last_t))
        self._last_t = t

        with self._lock:
            if self._cmd_dirty:
                self._cmd_t = t
                self._cmd_t_seen = True
                self._cmd_dirty = False
            if self._cmd_t is not None and self.cmd_timeout > 0 and (t - self._cmd_t) > self.cmd_timeout:
                self.cmd_vx = 0.0
                self.cmd_vy = 0.0
                self.cmd_yaw = 0.0
                self._cmd_t = None
            tgt_vx = self.cmd_vx
            tgt_vy = self.cmd_vy
            tgt_yaw = self.cmd_yaw
            walk = self.gait == 1

            jumping = False
            jump_phase = 0
            if self.jump_t is not None:
                if self.jump_t < 0:
                    self.jump_t = t
                    self._jump_prev_height = max(0.24, self.height_target)
                jt = t - self.jump_t
                if jt < 0.28:
                    h_goal, h_rate = 0.165, 0.85
                    jumping = True
                    jump_phase = 1
                elif jt < 0.49:
                    h_goal, h_rate = 0.385, 2.0
                    jumping = True
                    jump_phase = 2
                elif jt < 0.76:
                    h_goal, h_rate = 0.30, 0.9
                    jumping = True
                    jump_phase = 3
                elif jt < 1.15:
                    h_goal, h_rate = 0.32, 0.45
                    jumping = False
                elif jt < 1.60:
                    h_goal, h_rate = self._jump_prev_height, 0.35
                    jumping = False
                else:
                    h_goal, h_rate = self._jump_prev_height, 0.2
                    self.jump_t = None
            else:
                h_goal, h_rate = self.height_target, 0.22

        # Internal velocity ramping prevents torque spikes that pitch-flip the body
        max_dv = (2.8 if math.hypot(tgt_vx, tgt_vy) >= math.hypot(self.vx, self.vy) else 3.8) * dt
        self.vx = _slew(self.vx, tgt_vx, max_dv)
        self.vy = _slew(self.vy, tgt_vy, max_dv)
        self.yaw = _slew(self.yaw, tgt_yaw, 4.0 * dt)

        # In walk mode, keep speed conservative for high-lift stepping
        if walk:
            eff_vx = max(-0.55, min(0.65, self.vx))
            eff_vy = max(-0.35, min(0.35, self.vy))
            eff_yaw = max(-0.9, min(0.9, self.yaw))
        else:
            eff_vx, eff_vy, eff_yaw = self.vx, self.vy, self.yaw

        # Smooth height transition (slight crouch at high sprint speed prevents wheelie bounce)
        if not jumping and not walk:
            sprint_drop = 0.03 * min(1.0, max(0.0, (abs(self.vx) - 0.6) / 1.4))
            h_goal = max(0.10, h_goal - sprint_drop)
        self.height = _slew(self.height, h_goal, h_rate * dt)

        speed = math.hypot(eff_vx, eff_vy)
        moving = (not jumping) and (speed > 0.03 or abs(eff_yaw) > 0.03)
        if not moving:
            freq = 0.0
            duty = 0.5
            self._phase = 0.0
            self.yaw_target = None
        elif walk:
            freq = min(1.8, max(1.1, 1.1 + 0.8 * speed))
            duty = 0.72
            self._phase = (self._phase + freq * dt) % 1.0
        else:
            # Constant 3.4 Hz avoids cadence step-jumps while cruising up to ~2.0 m/s
            freq = 3.4
            duty = 0.50
            self._phase = (self._phase + freq * dt) % 1.0

        # Heading hold + mild yaw-rate damping kills diagonal trot yaw kicks at 2.0 m/s
        yaw_eff = eff_yaw - max(-0.4, min(0.4, 0.06 * self.yaw_rate))
        if moving and not walk:
            if abs(eff_yaw) > 0.03 or self.yaw_target is None:
                self.yaw_target = self.yaw_now
            else:
                err = (self.yaw_now - self.yaw_target + math.pi) % (2.0 * math.pi) - math.pi
                yaw_eff -= 0.7 * err

        # Terrain-aware 4-foot leveling & slope COM shift (exactly 0 on flat ground)
        wp = self._world_pose
        leg_dz = {leg: 0.0 for leg in self._mod.LEGS}
        slope_fx = 0.0
        slope_mag = 0.0
        if wp is not None:
            px, py, pyaw = wp
            cy, sy = math.cos(pyaw), math.sin(pyaw)
            g_legs = {}
            for leg, (hx, hy) in self._mod.LEGS.items():
                wx = px + hx * cy - hy * sy
                wy = py + hx * sy + hy * cy
                g_legs[leg] = sample_terrain(wx, wy, 0.0)[0]
            g_ctr = 0.25 * sum(g_legs.values())
            for leg, g_l in g_legs.items():
                leg_dz[leg] = max(-0.10, min(0.10, g_l - g_ctr))
            # slope_x > 0 when climbing uphill, < 0 when descending
            slope_x = ((g_legs['FL'] + g_legs['FR']) - (g_legs['RL'] + g_legs['RR'])) / (2.0 * 0.3868)
            slope_mag = min(1.0, abs(slope_x) / 0.28)
            if abs(slope_x) > 0.015:
                slope_fx = max(-0.09, min(0.09, -0.24 * slope_x))

        # Calm attitude feedback (zero impact on flat ground; firmer roll on slopes)
        roll_k = 0.20 if walk else (0.12 + 0.04 * slope_mag)
        pitch_k = 0.20 if walk else 0.15
        att_cap = 0.065
        roll_corr = max(-att_cap, min(att_cap, roll_k * self.roll))
        pitch_corr = max(-att_cap, min(att_cap, pitch_k * self.pitch))

        if freq > 0.0:
            stride_scale = 0.086 if not walk else 0.22
            lift_max = (0.12 if walk else (0.06 + 0.025 * slope_mag))
        else:
            stride_scale = 0.0
            lift_max = 0.0

        # Scale down stride slightly when crouching very low to avoid knee/body collision
        h_factor = min(1.0, max(0.45, (self.height - 0.08) / 0.22))
        splay = 0.15 if walk else (0.10 + 0.02 * slope_mag)
        phase_map = self._mod.WALK_PHASES[self._mod.WALK_PHASE_ORDER] if walk else self._mod.PHASE
        fwd_lean = 0.010 * max(-1.0, min(1.0, eff_vx / 2.0)) if (not jumping and not walk) else 0.0
        # Counteract knee-back nose-up reaction torque during explosive jump push & landing
        jump_trim = 0.018 if jump_phase == 2 else (0.010 if jump_phase == 3 else 0.0)

        for leg, (hx, hy) in self._mod.LEGS.items():
            if freq > 0.0:
                ph = (self._phase + phase_map[leg]) % 1.0
                if ph < duty:
                    sweep = 1.0 - 2.0 * ph / duty
                    lift = 0.0
                else:
                    s = (ph - duty) / (1.0 - duty)
                    sweep = -1.0 + 2.0 * (s - math.sin(2.0 * math.pi * s) / (2.0 * math.pi))
                    lift = lift_max * (1.0 - math.cos(2.0 * math.pi * s)) * 0.5
            else:
                sweep, lift = 0.0, 0.0

            # Foot target in hip frame (headroom above 0.172 avoids asymmetric yaw-hold clipping at 2.0 m/s)
            vx_amp = (eff_vx * stride_scale - yaw_eff * hy * (0.15 if not walk else 0.20)) * h_factor
            vy_amp = (eff_vy * stride_scale * 0.9 + yaw_eff * hx * (0.15 if not walk else 0.20)) * h_factor
            vx_amp = max(-0.195, min(0.195, vx_amp))
            vy_amp = max(-0.10, min(0.10, vy_amp))

            fx = vx_amp * sweep + slope_fx
            if walk and moving:
                fx += self._mod.WALK_FX_BIAS
            fy = vy_amp * sweep

            # Slight body pitch trim during high-speed acceleration stabilizes nose-up/down
            leg_h = (
                self.height - leg_dz[leg] - lift
                - roll_corr * (1.0 if hy > 0 else -1.0)
                + pitch_corr * (1.0 if hx > 0 else -1.0)
                - fwd_lean * (1.0 if hx > 0 else -1.0)
                - jump_trim * (1.0 if hx > 0 else -1.0)
            )
            leg_h = max(0.08, min(0.415, leg_h))

            hip = math.atan2(fy, max(self.height, 0.12)) + splay * (1.0 if hy > 0 else -1.0)
            hip = max(-0.95, min(0.95, hip))
            thigh, calf = self._mod.ik(fx, leg_h)
            thigh = max(-1.50, min(3.40, thigh))
            calf = max(-2.68, min(-0.85, calf))

            for j, val in (('hip', hip), ('thigh', thigh), ('calf', calf)):
                msg = Double()
                msg.data = val
                self.pubs[f'{leg}_{j}'].publish(msg)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        '--controller-script',
        required=True,
        help='Path to external/dog_for_gazebo/src/go2_sim/scripts/gait_controller.py',
    )
    parser.add_argument('--model-name', default='go2_standalone')
    parser.add_argument('--world-name', default='guanxin_world')
    parser.add_argument('--use-sim-clock', action='store_true', default=False)
    parser.add_argument('--clock-topic', default='/clock')
    parser.add_argument('--rate-hz', type=float, default=250.0)
    args = parser.parse_args()

    if not os.path.isfile(args.controller_script):
        raise FileNotFoundError(args.controller_script)

    mod = _load_gait_module(args.controller_script)
    shared_node = Node()
    remapped = _RemappedNode(shared_node, args.model_name)
    ctrl = StableGo2Controller(mod, remapped, model_name=args.model_name, raw_node=shared_node, world_name=args.world_name)

    stop_event = threading.Event()

    def _handle_sig(_sig, _frame):
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_sig)
    signal.signal(signal.SIGINT, _handle_sig)

    print(
        f'[dog_b_runner] started stable controller model={args.model_name} '
        f'use_sim_clock={args.use_sim_clock}',
        flush=True,
    )

    if not args.use_sim_clock:
        t0 = time.time()
        dt = 1.0 / max(args.rate_hz, 1.0)
        while not stop_event.is_set():
            ctrl.step(time.time() - t0)
            time.sleep(dt)
        return

    sim_lock = threading.Lock()
    sim_state = {'t0': None, 't': None}

    def _on_clock(msg: Clock):
        t = msg.sim.sec + msg.sim.nsec * 1e-9
        with sim_lock:
            if sim_state['t0'] is None:
                sim_state['t0'] = t
            sim_state['t'] = t - sim_state['t0']

    if not shared_node.subscribe(Clock, args.clock_topic, _on_clock):
        raise RuntimeError(f'Failed to subscribe to {args.clock_topic}')

    last_step_t = None
    min_sim_dt = 1.0 / max(args.rate_hz, 1.0)
    while not stop_event.is_set():
        with sim_lock:
            t = sim_state['t']
        if t is not None and (last_step_t is None or (t - last_step_t) >= min_sim_dt):
            ctrl.step(t)
            last_step_t = t
        else:
            time.sleep(0.002)

    try:
        shared_node.unsubscribe(args.clock_topic)
    except Exception:
        pass
    print(f'[dog_b_runner] stopped model={args.model_name}', flush=True)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
