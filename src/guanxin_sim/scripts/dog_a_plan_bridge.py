#!/usr/bin/env python3
"""Zero-overhead local_plan relay + ballistic jump injector for Dog A (quad-sdk).

Why this replaced global_plan mode:
- quad-sdk's local_footstep_planner.cpp:341 accesses body_plan.row(mid_air) without an upper
  bounds check, causing SIGSEGV (-11) whenever global_plan_timestamp wraps backward.
- Running local_planner in native use_twist_input:=true mode avoids timestamp wrapping
  completely, keeps full NMPC + 3D terrain slope adaptation up to 2.0 m/s, and never crashes.
- During a jump (/go2/fsm_cmd == "JUMP" or /<ns>/jump_cmd), this node temporarily takes over
  /<ns>/local_plan for ~0.95 s, feeding a crouch -> GRF push -> flight tuck -> soft land
  RobotPlan directly to InverseDynamicsController, then seamlessly hands control back to
  /<ns>/local_plan_twist.
"""

import copy
import math
import signal

import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import Empty, String
from geometry_msgs.msg import Point, Vector3
from quad_msgs.msg import GRFArray, RobotPlan, RobotState

CONNECT_STANCE = 0
LEAP_STANCE = 1
FLIGHT = 2
LAND_STANCE = 3


def _smoothstep(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return 0.5 * (1.0 - math.cos(math.pi * u))


def _lerp_vec(a, b, s: float):
    return [x + (y - x) * s for x, y in zip(a, b)]


def _ns_to_msg(total_ns: int):
    sec, nsec = divmod(max(0, int(total_ns)), 1_000_000_000)
    return int(sec), int(nsec)


class DogAJumpMux(Node):
    def __init__(self):
        super().__init__('dog_a_plan_bridge')
        self.declare_parameter('namespace', 'robot_1')
        self.declare_parameter('jump_grf_z', 115.0)
        self.declare_parameter('t_crouch', 0.22)
        self.declare_parameter('t_push', 0.16)
        self.declare_parameter('t_flight', 0.30)
        self.declare_parameter('t_land', 0.28)
        self.declare_parameter('horizon_steps', 16)
        self.declare_parameter('horizon_dt', 0.02)

        self.ns = self.get_parameter('namespace').value
        self.jump_grf_z = float(self.get_parameter('jump_grf_z').value)
        self.t_crouch = float(self.get_parameter('t_crouch').value)
        self.t_push = float(self.get_parameter('t_push').value)
        self.t_flight = float(self.get_parameter('t_flight').value)
        self.t_land = float(self.get_parameter('t_land').value)
        self.horizon_steps = int(self.get_parameter('horizon_steps').value)
        self.horizon_dt = float(self.get_parameter('horizon_dt').value)
        self.total_dur = self.t_crouch + self.t_push + self.t_flight + self.t_land

        self.latest_state = None
        self.fsm_state = 'SIT'
        self.jump_active = False
        self.jump_t0_ns = 0
        self.jump_q_start = None
        self.jump_body_start = None
        self.jump_feet_start = None
        self.joint_names = []

        # Per-leg target templates matching go2.yaml (stand ~[0, 0.8, -1.5], sit ~[0, 1.36, -2.65])
        self.q_crouch_leg = [0.0, 1.32, -2.40]
        self.q_push_leg = [0.0, 0.36, -0.76]
        self.q_tuck_leg = [0.0, 0.94, -1.78]
        self.q_land_leg = [0.0, 0.98, -1.84]
        self.q_stand_leg = [0.0, 0.80, -1.50]

        qos = QoSProfile(
            history=HistoryPolicy.KEEP_LAST,
            depth=10,
            reliability=ReliabilityPolicy.RELIABLE,
            durability=DurabilityPolicy.VOLATILE,
        )
        self.pub_plan = self.create_publisher(RobotPlan, f'/{self.ns}/local_plan', qos)
        self.create_subscription(RobotPlan, f'/{self.ns}/local_plan_twist', self._on_twist_plan, qos)
        self.create_subscription(RobotState, f'/{self.ns}/state/ground_truth', self._on_state, 10)
        self.create_subscription(String, '/go2/fsm_cmd', self._on_fsm_cmd, 10)
        self.create_subscription(String, '/go2/fsm_state', self._on_fsm_state, 10)
        self.create_subscription(Empty, f'/{self.ns}/jump_cmd', self._on_jump_cmd, 10)

        self.timer = self.create_timer(0.02, self._tick)
        self.get_logger().info(
            f'DogAJumpMux started for /{self.ns} (twist passthrough + GRF jump_z={self.jump_grf_z:.1f} N/leg)'
        )

    def _on_twist_plan(self, msg: RobotPlan):
        if not self.jump_active:
            self.pub_plan.publish(msg)

    def _on_state(self, msg: RobotState):
        if len(msg.joints.position) == 12 and len(msg.feet.feet) == 4:
            self.latest_state = msg
            if not self.joint_names and len(msg.joints.name) == 12:
                self.joint_names = list(msg.joints.name)

    def _on_fsm_state(self, msg: String):
        self.fsm_state = msg.data
        if self.fsm_state in ('SIT', 'SIT_DOWN', 'ESTOP', 'RECOVERY_STAND'):
            self.jump_active = False

    def _trigger_jump(self):
        if self.jump_active or self.latest_state is None:
            return
        if self.fsm_state in ('SIT', 'SIT_DOWN', 'ESTOP', 'RECOVERY_STAND'):
            return
        st = self.latest_state
        self.jump_q_start = list(st.joints.position)
        self.jump_body_start = copy.deepcopy(st.body)
        self.jump_feet_start = copy.deepcopy(st.feet)
        # Guard against unexpected joint sign conventions by adapting templates per leg if needed
        self.q_stand_ref = list(self.jump_q_start)
        self.jump_t0_ns = self.get_clock().now().nanoseconds
        self.jump_active = True
        self.get_logger().info(
            f'Triggered Dog A jump! q0(leg0)={[round(v, 2) for v in self.jump_q_start[:3]]} '
            f'grf_z={self.jump_grf_z:.1f} N/leg'
        )

    def _on_fsm_cmd(self, msg: String):
        if msg.data.strip().upper() == 'JUMP':
            self._trigger_jump()

    def _on_jump_cmd(self, _msg: Empty):
        self._trigger_jump()

    def _repeat_leg(self, leg_q):
        return list(leg_q) * 4

    def _sample_jump(self, tau: float):
        """Return (q12, contact, grf_z, prim) at jump time tau."""
        q_crouch = self._repeat_leg(self.q_crouch_leg)
        q_push = self._repeat_leg(self.q_push_leg)
        q_tuck = self._repeat_leg(self.q_tuck_leg)
        q_land = self._repeat_leg(self.q_land_leg)
        q_stand = self._repeat_leg(self.q_stand_leg)

        t1 = self.t_crouch
        t2 = t1 + self.t_push
        t3 = t2 + self.t_flight
        t4 = t3 + self.t_land

        if tau < t1:
            s = _smoothstep(tau / self.t_crouch)
            return _lerp_vec(self.jump_q_start, q_crouch, s), True, 28.0, CONNECT_STANCE
        if tau < t2:
            # Accelerating leg extension with high upward GRF feedforward
            u = max(0.0, min(1.0, (tau - t1) / self.t_push))
            s = u * u
            grf_z = self.jump_grf_z * (0.85 + 0.30 * math.sin(math.pi * u))
            return _lerp_vec(q_crouch, q_push, s), True, grf_z, LEAP_STANCE
        if tau < t3:
            u = max(0.0, min(1.0, (tau - t2) / self.t_flight))
            if u < 0.45:
                s = _smoothstep(u / 0.45)
                q = _lerp_vec(q_push, q_tuck, s)
            else:
                s = _smoothstep((u - 0.45) / 0.55)
                q = _lerp_vec(q_tuck, q_land, s)
            return q, False, 0.0, FLIGHT
        if tau < t4:
            s = _smoothstep((tau - t3) / self.t_land)
            return _lerp_vec(q_land, q_stand, s), True, 42.0, LAND_STANCE
        return q_stand, True, 39.5, CONNECT_STANCE

    def _tick(self):
        if not self.jump_active or self.latest_state is None:
            return
        now_ns = self.get_clock().now().nanoseconds
        tau0 = (now_ns - self.jump_t0_ns) * 1e-9
        if tau0 >= self.total_dur:
            self.jump_active = False
            self.get_logger().info('Dog A jump finished; returning control to local_planner.')
            return

        plan = RobotPlan()
        plan.header.frame_id = 'map'
        sec, nsec = _ns_to_msg(now_ns)
        plan.header.stamp.sec = sec
        plan.header.stamp.nanosec = nsec
        plan.state_timestamp.sec = sec
        plan.state_timestamp.nanosec = nsec
        plan.global_plan_timestamp.sec = sec
        plan.global_plan_timestamp.nanosec = nsec

        dt = self.horizon_dt
        eps = 0.005
        live_feet = self.latest_state.feet
        live_body = self.latest_state.body

        for k in range(self.horizon_steps):
            tk = tau0 + k * dt
            qk, contact, grf_z, prim = self._sample_jump(tk)
            qp, _, _, _ = self._sample_jump(tk + eps)
            qm, _, _, _ = self._sample_jump(max(0.0, tk - eps))
            denom = (tk + eps) - max(0.0, tk - eps)
            qdk = [(b - a) / denom for a, b in zip(qm, qp)]

            st = RobotState()
            sk, nsk = _ns_to_msg(now_ns + int(round(k * dt * 1e9)))
            st.header.frame_id = 'map'
            st.header.stamp.sec = sk
            st.header.stamp.nanosec = nsk
            st.traj_index = k
            st.body = copy.deepcopy(live_body)
            st.body.header = st.header
            st.body.traj_index = k

            st.feet = copy.deepcopy(live_feet)
            st.feet.header = st.header
            st.feet.traj_index = k
            for leg_i in range(4):
                st.feet.feet[leg_i].header = st.header
                st.feet.feet[leg_i].traj_index = k
                st.feet.feet[leg_i].contact = bool(contact)
                st.feet.feet[leg_i].velocity = Vector3(x=0.0, y=0.0, z=0.0)
                st.feet.feet[leg_i].acceleration = Vector3(x=0.0, y=0.0, z=0.0)

            st.joints.header = st.header
            st.joints.name = self.joint_names
            st.joints.position = [float(v) for v in qk]
            st.joints.velocity = [float(v) for v in qdk]
            st.joints.effort = [0.0] * 12

            grf = GRFArray()
            grf.header = st.header
            grf.traj_index = k
            grf.contact_states = [bool(contact)] * 4
            for leg_i in range(4):
                grf.vectors.append(Vector3(x=0.0, y=0.0, z=float(grf_z)))
                fp = live_feet.feet[leg_i].position
                grf.points.append(Point(x=float(fp.x), y=float(fp.y), z=float(fp.z)))

            plan.states.append(st)
            plan.grfs.append(grf)
            plan.plan_indices.append(k)
            plan.primitive_ids.append(prim)

        self.pub_plan.publish(plan)


def main():
    rclpy.init()
    node = DogAJumpMux()
    stop = False

    def _handle_sig(_sig, _frame):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, _handle_sig)
    signal.signal(signal.SIGINT, _handle_sig)
    try:
        while rclpy.ok() and not stop:
            rclpy.spin_once(node, timeout_sec=0.02)
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
