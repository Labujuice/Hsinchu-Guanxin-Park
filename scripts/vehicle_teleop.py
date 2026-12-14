#!/usr/bin/env python3
"""Keyboard teleop for Guanxin vehicles. W/S throttle (S brakes/reverses), A/D steer,
C toggle camera topic print, Q/E turret (M4), Esc quit. Publishes gz.msgs.Twist."""
import sys, time
try:
    from gz.transport13 import Node
    from gz.msgs10.twist_pb2 import Twist
    from gz.msgs10.double_pb2 import Double
except ImportError:
    from gz.transport import Node
    from gz.msgs.twist_pb2 import Twist
    from gz.msgs.double_pb2 import Double

SPECS={'model_y_juniper':(55.8,0.445),'corolla_2015':(52.8,0.464),'gr_yaris':(63.9,0.450),'m4_sherman':(11.0,0.9)}

def main():
    name=sys.argv[1] if len(sys.argv)>1 else 'gr_yaris'
    max_v,max_w=SPECS[name]
    node=Node()
    pub=node.advertise(f'/model/{name}/cmd_vel',Twist)
    turret_pub=node.advertise(f'/model/{name}/turret_cmd',Double)
    v=w=turret=0.0
    print(f'{name}: W/S 前進/煞車倒車  A/D 轉向  Q/E 砲塔  C 切換視角  Esc 離開')
    print(f'視角 topic: /model/{name}/driver_cam（車內，含後視鏡模型） /model/{name}/chase_cam（第三人稱）')
    import termios,tty,select
    fd=sys.stdin.fileno(); old=termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        while True:
            if select.select([sys.stdin],[],[],0.05)[0]:
                ch=sys.stdin.read(1).lower()
                if ch=='\x1b': break
                elif ch=='w': v=min(max_v,v+1.0)
                elif ch=='s': v=max(-max_v*0.35,v-1.0)  # brake by opposing throttle, then reverse
                elif ch=='a': w=min(max_w,w+0.08)
                elif ch=='d': w=max(-max_w,w-0.08)
                elif ch=='q': turret+=0.15
                elif ch=='e': turret-=0.15
                elif ch==' ': v=w=0.0
            msg=Twist(); msg.linear.x=v; msg.angular.z=w
            pub.publish(msg)
            t=Double(); t.data=turret; turret_pub.publish(t)
            time.sleep(0.05)
    finally:
        termios.tcsetattr(fd,termios.TCSADRAIN,old)
        msg=Twist(); pub.publish(msg)

if __name__=='__main__':
    main()
