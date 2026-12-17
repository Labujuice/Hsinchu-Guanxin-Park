#!/usr/bin/env python3
"""Generate ASCII STL collision mesh for Guanxin Park hills and sync model.sdf."""

import os
import re
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO_ROOT, 'src', 'guanxin_sim', 'scripts'))

from park_hills import PARK_HILLS  # noqa: E402

MESH_PATH = os.path.join(
    REPO_ROOT, 'src', 'guanxin_sim', 'models', 'guanxin_city', 'meshes', 'park_hills.stl'
)
SDF_PATH = os.path.join(
    REPO_ROOT, 'src', 'guanxin_sim', 'models', 'guanxin_city', 'model.sdf'
)
BEGIN_MARK = '<!-- PARK_COLLISIONS_BEGIN -->'
END_MARK = '<!-- PARK_COLLISIONS_END -->'


def _write_facet(fh, normal, a, b, c):
    fh.write(f'  facet normal {normal[0]:.6f} {normal[1]:.6f} {normal[2]:.6f}\n')
    fh.write('    outer loop\n')
    for v in (a, b, c):
        fh.write(f'      vertex {v[0]:.6f} {v[1]:.6f} {v[2]:.6f}\n')
    fh.write('    endloop\n')
    fh.write('  endfacet\n')


def write_stl():
    os.makedirs(os.path.dirname(MESH_PATH), exist_ok=True)
    with open(MESH_PATH, 'w', encoding='utf-8') as fh:
        fh.write('solid park_hills\n')
        for hill in PARK_HILLS:
            cx, cy = hill['cx'], hill['cy']
            base_center = (cx, cy, 0.0)
            for v0, v1, apex, _e0, _e1, _det, normal in hill['faces']:
                # Side triangle (outward normal points up/out)
                _write_facet(fh, normal, v0, v1, apex)
                # Bottom cap triangle (normal -Z)
                _write_facet(fh, (0.0, 0.0, -1.0), v1, v0, base_center)
        fh.write('endsolid park_hills\n')
    print(f'[gen_park_collisions] Wrote {MESH_PATH} ({len(PARK_HILLS)} hills)')


def sync_sdf():
    with open(SDF_PATH, 'r', encoding='utf-8') as fh:
        txt = fh.read()
    block = (
        f'{BEGIN_MARK}\n'
        '      <collision name="park_hills">\n'
        '        <geometry><mesh><uri>model://guanxin_city/meshes/park_hills.stl</uri><scale>1 1 1</scale></mesh></geometry>\n'
        '        <surface>\n'
        '          <friction><ode><mu>1.2</mu><mu2>1.2</mu2></ode></friction>\n'
        '          <bounce>\n'
        '            <restitution_coefficient>0.0</restitution_coefficient>\n'
        '            <threshold>100000.0</threshold>\n'
        '          </bounce>\n'
        '          <contact><ode>\n'
        '            <kp>250000.0</kp>\n'
        '            <kd>2500.0</kd>\n'
        '            <max_vel>0.01</max_vel>\n'
        '            <min_depth>0.003</min_depth>\n'
        '          </ode></contact>\n'
        '        </surface>\n'
        '      </collision>\n'
        f'      {END_MARK}'
    )
    if BEGIN_MARK in txt and END_MARK in txt:
        new_txt = re.sub(
            re.escape(BEGIN_MARK) + r'.*?' + re.escape(END_MARK),
            block,
            txt,
            flags=re.DOTALL,
        )
    else:
        anchor = '<!-- INFILL_COLLISIONS_END -->'
        if anchor not in txt:
            raise RuntimeError(f'Anchor {anchor} not found in {SDF_PATH}')
        new_txt = txt.replace(anchor, f'{anchor}\n      {block}', 1)
    with open(SDF_PATH, 'w', encoding='utf-8') as fh:
        fh.write(new_txt)
    print(f'[gen_park_collisions] Updated {SDF_PATH}')


if __name__ == '__main__':
    write_stl()
    sync_sdf()
