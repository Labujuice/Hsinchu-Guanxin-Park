#!/usr/bin/env python3
"""Tesla One-Pedal Drive dual-dog teleop for Guanxin Park.

Uses a lightweight Tkinter control window by default (when DISPLAY is set) for TRUE
X11 KeyPress/KeyRelease events with auto-repeat debouncing — zero repeat-delay lag!
Falls back to --terminal mode when headless.

Controls:
- W/S (or Up/Down) : Hold to accelerate fast (up to 2.0 m/s forward / -1.0 m/s rev)
                     Release to regen-decelerate smoothly (slower than accel)
- A/D              : Strafe left / right (one-pedal)
- Q/E (or L/R)     : Turn left / right (one-pedal)
- SPACE            : Instant emergency brake (zero velocity, stays upright)
- J                : Jump (active target: Dog A, Dog B, or BOTH)
- TAB              : Switch target (BOTH -> DOG_A -> DOG_B)
- X                : Stand   |  C : A sit / B crouch  |  V : B lie down
- G                : Toggle Dog B gait (TROT / WALK)
- P / ESC          : Limp kill-switch (Dog A ESTOP, Dog B zeroed)
"""

import argparse
import math
import os
import select
import sys
import termios
import threading
import time
import tty

import rclpy
from rclpy.node import Node as RosNode
from geometry_msgs.msg import Twist
from std_msgs.msg import Empty, String

from gz.msgs10.double_pb2 import Double as GzDouble
from gz.msgs10.pose_v_pb2 import Pose_V
from gz.msgs10.twist_pb2 import Twist as GzTwist
from gz.transport13 import Node as GzNode


TARGETS = ('BOTH', 'DOG_A', 'DOG_B')

# Tesla One-Pedal Drive dynamics (fast accel, gentle regen decel)
MAX_FWD = 2.0       # m/s
MAX_REV = -1.0      # m/s
MAX_STRAFE = 0.6    # m/s
MAX_YAW = 1.2       # rad/s

ACCEL_LIN = 2.6     # m/s^2 (0 -> 2.0 m/s in ~0.77 s)
REGEN_LIN = 0.75    # m/s^2 (2.0 -> 0 m/s in ~2.67 s)
ACCEL_LAT = 2.0     # m/s^2
REGEN_LAT = 0.80    # m/s^2
ACCEL_YAW = 2.8     # rad/s^2
REGEN_YAW = 1.00    # rad/s^2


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


def step_axis(val: float, cmd_dir: int, max_pos: float, max_neg: float,
              accel: float, regen: float, dt: float) -> float:
    if cmd_dir > 0:
        # Pressing opposite direction uses stronger braking + accel
        rate = accel if val >= 0.0 else (accel + regen)
        return min(max_pos, val + rate * dt)
    if cmd_dir < 0:
        rate = accel if val <= 0.0 else (accel + regen)
        return max(max_neg, val - rate * dt)
    # Released: smooth Tesla-style regen deceleration toward zero
    if val > 0.0:
        return max(0.0, val - regen * dt)
    if val < 0.0:
        return min(0.0, val + regen * dt)
    return 0.0


class DualDogBackend(RosNode):
    def __init__(self, dog_a: str, dog_b: str, world_name: str, initial_target: str):
        super().__init__('dual_dog_teleop')
        self.dog_a = dog_a
        self.dog_b = dog_b
        self.world_name = world_name
        self.target_idx = TARGETS.index(initial_target)

        self.lock = threading.Lock()
        self._closed = False
        self.fsm_a = 'UNKNOWN'
        self.poses = {}
        self.prev_pose = {}
        self.actual_speed = {dog_a: 0.0, dog_b: 0.0}

        # Per-dog one-pedal velocities [vx, vy, wz]
        self.vel_a = [0.0, 0.0, 0.0]
        self.vel_b = [0.0, 0.0, 0.0]
        self.dog_b_posture = 0.32
        self.dog_b_gait = 0  # 0=trot, 1=walk
        self.held_keys = set()
        self.status_msg = 'Ready! Hold W to accelerate (2.0 m/s), release to regen brake, SPACE emergency stop, J jump.'
        self.is_regen = False
        self._last_step_t = time.monotonic()

        # ROS 2 (Dog A)
        self.pub_a_vel = self.create_publisher(Twist, '/cmd_vel', 10)
        self.pub_a_fsm = self.create_publisher(String, '/go2/fsm_cmd', 10)
        self.pub_a_jump = self.create_publisher(Empty, f'/{dog_a}/jump_cmd', 10)
        self.create_subscription(String, '/go2/fsm_state', self._on_fsm_a, 10)

        # gz transport (Dog B + unified pose)
        self.gz = GzNode()
        self._gz_pose_topic = f'/world/{world_name}/dynamic_pose/info'
        self.gz.subscribe(Pose_V, self._gz_pose_topic, self._on_pose_v)
        self.pub_b_vel = self.gz.advertise(f'/model/{dog_b}/cmd_vel', GzTwist)
        self.pub_b_posture = self.gz.advertise(f'/model/{dog_b}/posture', GzDouble)
        self.pub_b_gait = self.gz.advertise(f'/model/{dog_b}/gait', GzDouble)
        self.pub_b_jump = self.gz.advertise(f'/model/{dog_b}/jump', GzDouble)

    @property
    def target(self) -> str:
        return TARGETS[self.target_idx]

    def _on_fsm_a(self, msg: String):
        with self.lock:
            self.fsm_a = msg.data
            if self.fsm_a in ('ESTOP', 'SIT', 'SIT_DOWN', 'RECOVERY_STAND'):
                self.vel_a = [0.0, 0.0, 0.0]

    def _on_pose_v(self, msg: Pose_V):
        if self._closed:
            return
        now = time.monotonic()
        with self.lock:
            for p in msg.pose:
                if p.name in (self.dog_a, self.dog_b):
                    vals = (
                        p.position.x, p.position.y, p.position.z,
                        p.orientation.w, p.orientation.x, p.orientation.y, p.orientation.z,
                    )
                    if all(math.isfinite(v) for v in vals):
                        r, pt, y = quat_to_rpy(vals[3], vals[4], vals[5], vals[6])
                        prev = self.prev_pose.get(p.name)
                        if prev is not None and (now - prev[0]) >= 0.08:
                            dt = now - prev[0]
                            self.actual_speed[p.name] = math.hypot(vals[0] - prev[1], vals[1] - prev[2]) / dt
                            self.prev_pose[p.name] = (now, vals[0], vals[1])
                        elif prev is None:
                            self.prev_pose[p.name] = (now, vals[0], vals[1])
                        self.poses[p.name] = (vals[0], vals[1], vals[2], r, pt, y)

    def _send_fsm_a(self, cmd: str):
        m = String()
        m.data = cmd
        self.pub_a_fsm.publish(m)

    def _send_b_posture(self, height: float):
        if self.pub_b_posture is not None:
            m = GzDouble()
            m.data = float(height)
            self.pub_b_posture.publish(m)
            self.dog_b_posture = float(height)

    def _send_b_gait(self, gait: int):
        if self.pub_b_gait is not None:
            m = GzDouble()
            m.data = float(gait)
            self.pub_b_gait.publish(m)
            self.dog_b_gait = gait

    def trigger_jump(self):
        tgt = self.target
        if tgt in ('BOTH', 'DOG_A'):
            self.pub_a_jump.publish(Empty())
        if tgt in ('BOTH', 'DOG_B') and self.pub_b_jump is not None:
            m = GzDouble()
            m.data = 1.0
            self.pub_b_jump.publish(m)
        self.status_msg = f'JUMP! ({tgt})'

    def emergency_brake(self):
        """SPACE: instant stop to 0 while keeping both dogs standing upright."""
        with self.lock:
            self.vel_a = [0.0, 0.0, 0.0]
            self.vel_b = [0.0, 0.0, 0.0]
            fsm_a = self.fsm_a
        self.pub_a_vel.publish(Twist())
        if fsm_a not in ('ESTOP', 'SIT', 'SIT_DOWN'):
            self._send_fsm_a('BALANCE')
        if self.pub_b_vel is not None:
            self.pub_b_vel.publish(GzTwist())
        self.status_msg = 'EMERGENCY BRAKE (0 m/s, upright)'

    def estop_limp(self):
        """P/ESC: hardware-style ESTOP (Dog A drops to SAFETY)."""
        with self.lock:
            self.vel_a = [0.0, 0.0, 0.0]
            self.vel_b = [0.0, 0.0, 0.0]
        self.pub_a_vel.publish(Twist())
        if self.pub_b_vel is not None:
            self.pub_b_vel.publish(GzTwist())
        self._send_fsm_a('ESTOP')
        self.status_msg = 'ESTOP! (Dog A SAFETY limp, press X to recover)'

    def handle_discrete_key(self, key: str):
        k = key.lower()
        tgt = self.target
        use_a = tgt in ('BOTH', 'DOG_A')
        use_b = tgt in ('BOTH', 'DOG_B')

        if k == 'tab':
            self.target_idx = (self.target_idx + 1) % len(TARGETS)
            self.status_msg = f'Target switched -> {self.target}'
        elif k == 'space':
            self.emergency_brake()
        elif k in ('p', 'escape'):
            self.estop_limp()
        elif k == 'j':
            self.trigger_jump()
        elif k == 'x':
            if use_a:
                with self.lock:
                    self.vel_a = [0.0, 0.0, 0.0]
                self._send_fsm_a('STAND_UP')
            if use_b:
                self._send_b_posture(0.32)
            self.status_msg = f'STAND ({tgt})'
        elif k == 'c':
            if use_a:
                with self.lock:
                    self.vel_a = [0.0, 0.0, 0.0]
                self.pub_a_vel.publish(Twist())
                self._send_fsm_a('SIT_DOWN')
            if use_b:
                self._send_b_posture(0.20)
            self.status_msg = f'SIT / CROUCH ({tgt})'
        elif k == 'v':
            if use_b:
                with self.lock:
                    self.vel_b = [0.0, 0.0, 0.0]
                self._send_b_posture(-1.0)
                self.status_msg = 'Dog B LIE DOWN (-1.0)'
        elif k == 'g':
            new_gait = 1 - self.dog_b_gait
            self._send_b_gait(new_gait)
            self.status_msg = f'Dog B gait -> {"WALK" if new_gait == 1 else "TROT"}'

    def update_and_publish(self):
        if self._closed:
            return
        now = time.monotonic()
        dt = max(0.0, min(0.08, now - self._last_step_t))
        self._last_step_t = now

        keys = self.held_keys
        dx = (1 if ('w' in keys or 'up' in keys) else 0) - (1 if ('s' in keys or 'down' in keys) else 0)
        dy = (1 if 'a' in keys else 0) - (1 if 'd' in keys else 0)
        dw = (1 if ('q' in keys or 'left' in keys) else 0) - (1 if ('e' in keys or 'right' in keys) else 0)
        driving = (dx != 0 or dy != 0 or dw != 0)

        tgt = self.target
        use_a = tgt in ('BOTH', 'DOG_A')
        use_b = tgt in ('BOTH', 'DOG_B')

        with self.lock:
            fsm_a = self.fsm_a
            # Auto stand-up Dog A if user holds throttle while sitting
            if driving and use_a and fsm_a in ('SIT', 'SIT_DOWN'):
                self._send_fsm_a('STAND_UP')
                self.status_msg = 'Auto-sent STAND_UP to Dog A...'

            if use_a and fsm_a not in ('ESTOP', 'SIT', 'SIT_DOWN', 'RECOVERY_STAND'):
                self.vel_a[0] = step_axis(self.vel_a[0], dx, MAX_FWD, MAX_REV, ACCEL_LIN, REGEN_LIN, dt)
                self.vel_a[1] = step_axis(self.vel_a[1], dy, MAX_STRAFE, -MAX_STRAFE, ACCEL_LAT, REGEN_LAT, dt)
                self.vel_a[2] = step_axis(self.vel_a[2], dw, MAX_YAW, -MAX_YAW, ACCEL_YAW, REGEN_YAW, dt)
            elif not use_a and fsm_a not in ('ESTOP', 'SIT', 'SIT_DOWN', 'RECOVERY_STAND'):
                # Dog not currently targeted still coasts smoothly if desired; keep existing speed
                pass

            if use_b:
                self.vel_b[0] = step_axis(self.vel_b[0], dx, MAX_FWD, MAX_REV, ACCEL_LIN, REGEN_LIN, dt)
                self.vel_b[1] = step_axis(self.vel_b[1], dy, MAX_STRAFE, -MAX_STRAFE, ACCEL_LAT, REGEN_LAT, dt)
                self.vel_b[2] = step_axis(self.vel_b[2], dw, MAX_YAW, -MAX_YAW, ACCEL_YAW, REGEN_YAW, dt)

            va = list(self.vel_a)
            vb = list(self.vel_b)
            any_moving = (
                abs(va[0]) > 0.01 or abs(va[1]) > 0.01 or abs(va[2]) > 0.01
                or abs(vb[0]) > 0.01 or abs(vb[1]) > 0.01 or abs(vb[2]) > 0.01
            )
            self.is_regen = (not driving) and any_moving

        if fsm_a not in ('ESTOP', 'SIT', 'SIT_DOWN', 'RECOVERY_STAND'):
            ta = Twist()
            ta.linear.x = float(va[0])
            ta.linear.y = float(va[1])
            ta.angular.z = float(va[2])
            self.pub_a_vel.publish(ta)

        if self.pub_b_vel is not None:
            tb = GzTwist()
            tb.linear.x = float(vb[0])
            tb.linear.y = float(vb[1])
            tb.angular.z = float(vb[2])
            self.pub_b_vel.publish(tb)

    def close(self):
        self._closed = True
        try:
            self.pub_a_vel.publish(Twist())
        except Exception:
            pass
        try:
            if self.pub_b_vel is not None:
                self.pub_b_vel.publish(GzTwist())
        except Exception:
            pass
        try:
            self.gz.unsubscribe(self._gz_pose_topic)
        except Exception:
            pass
        self.pub_b_vel = None
        self.pub_b_posture = None
        self.pub_b_gait = None
        self.pub_b_jump = None
        self.gz = None
        self.destroy_node()


def run_gui(backend: DualDogBackend):
    import tkinter as tk

    root = tk.Tk()
    root.title('Guanxin Park - Tesla One-Pedal Dog Controller')
    root.geometry('540x470')
    root.configure(bg='#14171c')

    release_jobs = {}
    drive_keys = {'w', 's', 'a', 'd', 'q', 'e', 'up', 'down', 'left', 'right'}
    discrete_keys = {'tab', 'space', 'p', 'escape', 'j', 'x', 'c', 'v', 'g'}

    def on_press(ev):
        k = ev.keysym.lower()
        if k in release_jobs:
            root.after_cancel(release_jobs.pop(k))
        if k in drive_keys:
            backend.held_keys.add(k)
        elif k in discrete_keys:
            backend.handle_discrete_key(k)
        return 'break'

    def _finish_release(k):
        release_jobs.pop(k, None)
        backend.held_keys.discard(k)

    def on_release(ev):
        k = ev.keysym.lower()
        if k in drive_keys:
            if k in release_jobs:
                root.after_cancel(release_jobs[k])
            # Debounce X11 auto-repeat fake KeyRelease/KeyPress pairs
            release_jobs[k] = root.after(25, lambda key=k: _finish_release(key))
        return 'break'

    def on_focus_out(_ev):
        for job in release_jobs.values():
            root.after_cancel(job)
        release_jobs.clear()
        backend.held_keys.clear()

    root.bind_all('<KeyPress>', on_press)
    root.bind_all('<KeyRelease>', on_release)
    root.bind('<FocusOut>', on_focus_out)

    # UI elements
    hdr = tk.Label(
        root, text='GUANXIN PARK  •  ONE-PEDAL DRIVE',
        font=('DejaVu Sans', 13, 'bold'), fg='#f3f4f6', bg='#14171c',
    )
    hdr.pack(pady=(12, 4))

    target_lbl = tk.Label(
        root, text='TARGET: BOTH', font=('DejaVu Sans', 12, 'bold'),
        fg='#38bdf8', bg='#14171c',
    )
    target_lbl.pack()

    mode_lbl = tk.Label(
        root, text='IDLE', font=('DejaVu Sans Mono', 10, 'bold'),
        fg='#9ca3af', bg='#14171c',
    )
    mode_lbl.pack(pady=(2, 6))

    # Throttle / Regen Canvas Bar (-1.0 .. +2.0 m/s)
    bar_w, bar_h = 480, 28
    canvas = tk.Canvas(root, width=bar_w, height=bar_h, bg='#232832', highlightthickness=0)
    canvas.pack(pady=4)

    info_a = tk.Label(
        root, text='', font=('DejaVu Sans Mono', 10), fg='#e5e7eb',
        bg='#1e232b', justify='left', anchor='w', padx=12, pady=8, width=56,
    )
    info_a.pack(pady=6)

    info_b = tk.Label(
        root, text='', font=('DejaVu Sans Mono', 10), fg='#e5e7eb',
        bg='#1e232b', justify='left', anchor='w', padx=12, pady=8, width=56,
    )
    info_b.pack(pady=4)

    help_lbl = tk.Label(
        root,
        text=(
            'Hold W/S (or ↑/↓): Fast Accel (2.0 m/s)  |  Release: Regen Brake\n'
            'A/D: Strafe   Q/E (←/→): Turn   J: JUMP   TAB: Switch Dog\n'
            'SPACE: Emergency Brake (upright)   P/ESC: Limp ESTOP\n'
            'X: Stand   C: Sit/Crouch   V: B Lie   G: B Trot/Walk'
        ),
        font=('DejaVu Sans', 9), fg='#9ca3af', bg='#14171c', justify='center',
    )
    help_lbl.pack(pady=8)

    btn_frame = tk.Frame(root, bg='#14171c')
    btn_frame.pack(pady=4)
    for label, color, cmd in (
        ('TAB Switch', '#334155', lambda: backend.handle_discrete_key('tab')),
        ('X Stand', '#0284c7', lambda: backend.handle_discrete_key('x')),
        ('J JUMP', '#16a34a', lambda: backend.handle_discrete_key('j')),
        ('SPACE STOP', '#dc2626', backend.emergency_brake),
    ):
        tk.Button(
            btn_frame, text=label, bg=color, fg='white', relief='flat',
            font=('DejaVu Sans', 9, 'bold'), padx=10, pady=5, command=cmd,
            takefocus=0,
        ).pack(side='left', padx=5)

    status_lbl = tk.Label(
        root, text='', font=('DejaVu Sans', 9), fg='#fbbf24', bg='#14171c',
        wraplength=500,
    )
    status_lbl.pack(pady=(8, 4))

    def fmt_pose(name):
        p = backend.poses.get(name)
        spd = backend.actual_speed.get(name, 0.0)
        if not p:
            return 'pose: (waiting...)'
        return (
            f'pos=({p[0]:6.2f}, {p[1]:6.2f}, z={p[2]:.2f}m)  spd={spd:.2f} m/s\n'
            f'att: R={math.degrees(p[3]):+5.1f}°  P={math.degrees(p[4]):+5.1f}°  Y={math.degrees(p[5]):+6.1f}°'
        )

    def draw_bar(vx_disp: float, regen: bool):
        canvas.delete('all')
        zero_x = int(bar_w * (1.0 / 3.0))  # range -1.0 to +2.0
        canvas.create_line(zero_x, 0, zero_x, bar_h, fill='#6b7280', width=2)
        if vx_disp >= 0:
            x1 = zero_x + int((bar_w - zero_x) * min(1.0, vx_disp / MAX_FWD))
            color = '#f59e0b' if regen else '#22c55e'
            canvas.create_rectangle(zero_x, 3, x1, bar_h - 3, fill=color, outline='')
        else:
            x0 = zero_x - int(zero_x * min(1.0, vx_disp / MAX_REV))
            color = '#f59e0b' if regen else '#38bdf8'
            canvas.create_rectangle(x0, 3, zero_x, bar_h - 3, fill=color, outline='')
        canvas.create_text(
            bar_w // 2, bar_h // 2,
            text=f'cmd vx = {vx_disp:+.2f} m/s  {"[REGEN]" if regen else ""}',
            fill='#f9fafb', font=('DejaVu Sans Mono', 10, 'bold'),
        )

    def tick():
        if not rclpy.ok():
            root.destroy()
            return
        for _ in range(4):
            rclpy.spin_once(backend, timeout_sec=0.0)
        backend.update_and_publish()

        with backend.lock:
            fsm_a = backend.fsm_a
            va = list(backend.vel_a)
            vb = list(backend.vel_b)
            regen = backend.is_regen
            pa = fmt_pose(backend.dog_a)
            pb = fmt_pose(backend.dog_b)

        tgt = backend.target
        target_lbl.config(text=f'TARGET: {tgt}')
        if backend.held_keys:
            mode_lbl.config(text=f'THROTTLE ({",".join(sorted(backend.held_keys)).upper()})', fg='#22c55e')
        elif regen:
            mode_lbl.config(text='REGEN DECEL (ONE-PEDAL)', fg='#f59e0b')
        else:
            mode_lbl.config(text='STOPPED', fg='#9ca3af')

        bar_vx = vb[0] if tgt == 'DOG_B' else va[0]
        draw_bar(bar_vx, regen)

        gait_b = 'WALK' if backend.dog_b_gait == 1 else 'TROT'
        info_a.config(
            text=(
                f'Dog A ({backend.dog_a})  FSM={fsm_a}\n'
                f'cmd=({va[0]:+.2f}, {va[1]:+.2f}, wz={va[2]:+.2f})\n{pa}'
            )
        )
        info_b.config(
            text=(
                f'Dog B ({backend.dog_b})  gait={gait_b}  h={backend.dog_b_posture:+.2f}\n'
                f'cmd=({vb[0]:+.2f}, {vb[1]:+.2f}, wz={vb[2]:+.2f})\n{pb}'
            )
        )
        status_lbl.config(text=backend.status_msg)
        root.after(25, tick)

    root.protocol('WM_DELETE_WINDOW', root.destroy)
    root.after(25, tick)
    try:
        root.mainloop()
    finally:
        pass


def run_terminal(backend: DualDogBackend):
    orig = termios.tcgetattr(sys.stdin)
    tty.setraw(sys.stdin.fileno(), when=termios.TCSADRAIN)
    last_seen = {}
    hold_window = 0.45  # OS repeat delay fallback
    last_ui = 0.0
    try:
        while rclpy.ok():
            for _ in range(4):
                rclpy.spin_once(backend, timeout_sec=0.0)
            fd = sys.stdin.fileno()
            rlist, _, _ = select.select([fd], [], [], 0.02)
            now = time.monotonic()
            if rlist:
                ch = os.read(fd, 1)
                if ch == b'\x03':
                    break
                if ch == b'\x1b':
                    r2, _, _ = select.select([fd], [], [], 0.01)
                    if r2:
                        seq = b''
                        while r2:
                            seq += os.read(fd, 1)
                            r2, _, _ = select.select([fd], [], [], 0.005)
                        arrow = {b'[A': 'up', b'[B': 'down', b'[C': 'right', b'[D': 'left'}.get(seq)
                        if arrow:
                            last_seen[arrow] = now
                    else:
                        backend.handle_discrete_key('escape')
                elif ch == b'\t':
                    backend.handle_discrete_key('tab')
                elif ch == b' ':
                    backend.handle_discrete_key('space')
                else:
                    k = ch.decode('utf-8', errors='ignore').lower()
                    if k in ('w', 's', 'a', 'd', 'q', 'e'):
                        last_seen[k] = now
                    elif k in ('j', 'x', 'c', 'v', 'g', 'p'):
                        backend.handle_discrete_key(k)

            backend.held_keys = {k for k, ts in last_seen.items() if now - ts <= hold_window}
            backend.update_and_publish()

            if now - last_ui >= 0.12:
                last_ui = now
                va, vb = backend.vel_a, backend.vel_b
                lines = [
                    '===================================================================',
                    f'  One-Pedal Terminal Fallback  |  Target: [{backend.target}]',
                    f'  Dog A ({backend.fsm_a:<8}) cmd=({va[0]:+.2f},{va[1]:+.2f},{va[2]:+.2f})',
                    f'  Dog B (g={backend.dog_b_gait})       cmd=({vb[0]:+.2f},{vb[1]:+.2f},{vb[2]:+.2f})',
                    '  Hold W/S/A/D/Q/E  |  SPACE: Brake  |  J: Jump  |  TAB: Switch',
                    f'  Status: {backend.status_msg}',
                    '===================================================================',
                ]
                sys.stdout.write('\033[H\033[J' + '\r\n'.join(lines) + '\r\n')
                sys.stdout.flush()
    finally:
        termios.tcsetattr(sys.stdin, termios.TCSADRAIN, orig)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--dog-a', default='robot_1')
    parser.add_argument('--dog-b', default='go2_standalone')
    parser.add_argument('--world-name', default='guanxin_world')
    parser.add_argument('--target', choices=TARGETS, default='BOTH')
    parser.add_argument('--terminal', action='store_true', default=False)
    args, ros_args = parser.parse_known_args()

    rclpy.init(args=ros_args)
    backend = DualDogBackend(args.dog_a, args.dog_b, args.world_name, args.target)
    use_gui = (not args.terminal) and bool(os.environ.get('DISPLAY'))
    try:
        if use_gui:
            run_gui(backend)
        else:
            run_terminal(backend)
    finally:
        try:
            backend.pub_a_vel.publish(Twist())
        except Exception:
            pass
        try:
            if backend.pub_b_vel is not None:
                backend.pub_b_vel.publish(GzTwist())
        except Exception:
            pass
        backend._closed = True
        sys.stdout.flush()
        sys.stderr.flush()
    # Avoid Jazzy rmw_fastrtps_cpp + gz.transport13 C++ static destructor SIGSEGV (139)
    os._exit(0)


if __name__ == '__main__':
    main()
