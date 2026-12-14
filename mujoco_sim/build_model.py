# -*- coding: utf-8 -*-
"""
生成 EdgeSolder 三台真实 UR5e 六轴工业机械臂具身焊接工作站 MuJoCo 物理模型
包含:
  - Google DeepMind mujoco_menagerie 官方 Universal Robots UR5e 高精度三维 CAD 网格 (.obj)
  - 程序化高清 PCB 电路板与芯片丝印贴图
  - 2 颗 6-DOF 自由刚体芯片 (old_chip / new_chip) + 40 个动态三维焊盘残锡与助焊剂液滴
  - 20 个关节伺服执行器 + 原生多模态物理/热学传感器 (可在 MuJoCo 原生桌面软件 Sensor 面板直接实时观测)
"""
import math
import rework
import os
import random
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ASSET_DIR = os.path.join(HERE, "assets")

# 仿真尺度: 0.08 单位 = 10 mm QFP-40 芯片 (1.0 单位 = 125 mm)
MM_PER_UNIT = 125.0


def _load_font(size, bold=False):
    candidates = [
        r"C:\Windows\Fonts\consolab.ttf" if bold else r"C:\Windows\Fonts\consola.ttf",
        r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\arial.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def generate_textures():
    os.makedirs(ASSET_DIR, exist_ok=True)

    W, H = 3960, 2760
    img = Image.new("RGB", (W, H), (10, 81, 62))
    dr = ImageDraw.Draw(img)

    def px(x):
        return int((x / 0.66 + 0.5) * W)

    def py(y):
        return int((0.5 - y / 0.46) * H)

    rnd = random.Random(17)
    for _ in range(95):
        x, y = rnd.randint(40, W - 40), rnd.randint(40, H - 40)
        pts = [(x, y)]
        for _ in range(4):
            if rnd.random() < 0.5:
                x = max(30, min(W - 30, x + rnd.randint(-620, 620)))
            else:
                y = max(30, min(H - 30, y + rnd.randint(-480, 480)))
            pts.append((x, y))
        dr.line(pts, fill=(14, 94, 71), width=9)

    sides = [(1, 0, 0, 1), (0, 1, -1, 0), (-1, 0, 0, -1), (0, -1, 1, 0)]
    for dx, dy, tx, ty in sides:
        for i in range(10):
            o = (i - 4.5) * 0.007
            x0, y0 = dx * 0.052 + tx * o, dy * 0.052 + ty * o
            x1, y1 = dx * 0.080 + tx * o * 1.15, dy * 0.080 + ty * o * 1.15
            x2, y2 = dx * (0.115 + abs(o) * 0.7) + tx * o * 1.85, dy * (0.115 + abs(o) * 0.7) + ty * o * 1.85
            x3, y3 = x2 + dx * 0.055, y2 + dy * 0.055
            dr.line([(px(x0), py(y0)), (px(x1), py(y1)), (px(x2), py(y2)), (px(x3), py(y3))], fill=(28, 121, 88), width=10)
            vx, vy = px(x3), py(y3)
            dr.ellipse((vx - 17, vy - 17, vx + 17, vy + 17), fill=(208, 170, 92))
            dr.ellipse((vx - 9, vy - 9, vx + 9, vy + 9), fill=(11, 72, 46))

    dr.rectangle((px(-0.062), py(0.062), px(0.062), py(-0.062)), outline=(228, 236, 212), width=7)
    d1x, d1y = px(-0.070), py(0.070)
    dr.ellipse((d1x - 15, d1y - 15, d1x + 15, d1y + 15), fill=(240, 245, 240))

    f_big = _load_font(90, bold=True)
    f_mid = _load_font(72, bold=True)
    f_sm = _load_font(60, bold=False)
    dr.text((px(-0.022), py(0.092)), "U3", fill=(240, 245, 240), font=f_big)
    dr.text((px(-0.295), py(-0.188)), "EdgeSolder-Pro  UR5e Workstation  REV 3.2", fill=(225, 238, 228), font=f_mid)

    labels = [
        ("C12", -0.17, 0.05), ("C13", -0.17, -0.06), ("R7", 0.16, 0.04), ("R8", 0.16, -0.04),
        ("L1", 0.21, -0.13), ("U5", -0.22, 0.13), ("Y1", 0.21, 0.13), ("J1", -0.28, -0.02),
    ]
    for t, lx, ly in labels:
        dr.text((px(lx), py(ly)), t, fill=(228, 238, 230), font=f_sm)

    for mx in (-0.295, 0.295):
        for my in (-0.195, 0.195):
            cx, cy = px(mx), py(my)
            dr.ellipse((cx - 72, cy - 72, cx + 72, cy + 72), fill=(208, 170, 92))
            dr.ellipse((cx - 39, cy - 39, cx + 39, cy + 39), fill=(18, 24, 30))

    img.save(os.path.join(ASSET_DIR, "pcb_tex.png"))

    for fname, burnt in [("chip_old_tex.png", True), ("chip_new_tex.png", False)]:
        c = Image.new("RGB", (256, 256), (30, 32, 36))
        cd = ImageDraw.Draw(c)
        cd.rectangle((6, 6, 249, 249), outline=(52, 56, 62), width=3)
        if burnt:
            for r in range(75, 4, -3):
                k = 1.0 - r / 75.0
                col = (int(30 + 95 * k), int(32 + 36 * k), int(36 - 12 * k))
                cd.ellipse((152 - r, 142 - r, 152 + r, 142 + r), fill=col)
            cd.ellipse((136, 128, 168, 156), fill=(20, 14, 10))
        cd.ellipse((24, 24, 48, 48), fill=(58, 62, 68))
        cd.text((34, 86), "TPS6540", fill=(182, 190, 200), font=_load_font(36, bold=True))
        cd.text((34, 134), "QFP-40 PMIC", fill=(138, 146, 156), font=_load_font(24, bold=False))
        cd.text((34, 172), "FAULT" if burnt else "NEW-OK", fill=(235, 110, 80) if burnt else (110, 220, 160), font=_load_font(22, bold=True))
        c.save(os.path.join(ASSET_DIR, fname))


def pad_positions():
    out = []
    sides = [
        (0, 1.0, 0.0, 0.0, 1.0, 0.0),
        (1, 0.0, 1.0, -1.0, 0.0, math.pi / 2),
        (2, -1.0, 0.0, 0.0, -1.0, math.pi),
        (3, 0.0, -1.0, 1.0, 0.0, -math.pi / 2),
    ]
    for s_idx, dx, dy, tx, ty, ang in sides:
        for i in range(10):
            o = (i - 4.5) * 0.007
            x = dx * 0.050 + tx * o
            y = dy * 0.050 + ty * o
            out.append((x, y, s_idx, ang))
    return out


def _chip_pin_geoms(prefix):
    lines = []
    for idx, (px, py, s_idx, ang) in enumerate(pad_positions()):
        dx, dy = math.cos(ang), math.sin(ang)
        tx, ty = -dy, dx
        o = ((idx % 10) - 4.5) * 0.007
        p1x, p1y = dx * 0.0425 + tx * o, dy * 0.0425 + ty * o
        pmx, pmy = dx * 0.0456 + tx * o, dy * 0.0456 + ty * o
        p2x, p2y = dx * 0.0490 + tx * o, dy * 0.0490 + ty * o
        ez = f"0 0 {ang:.5f}"
        lines.append(
            f'      <geom name="{prefix}_pinA_{idx}" type="box" pos="{p1x:.5f} {p1y:.5f} 0.0006" '
            f'size="0.0028 0.0013 0.0010" euler="{ez}" rgba="0.84 0.87 0.90 1" contype="0" conaffinity="0"/>'
        )
        lines.append(
            f'      <geom name="{prefix}_pinM_{idx}" type="box" pos="{pmx:.5f} {pmy:.5f} -0.0018" '
            f'size="0.0009 0.0013 0.0026" euler="{ez}" rgba="0.82 0.85 0.89 1" contype="0" conaffinity="0"/>'
        )
        lines.append(
            f'      <geom name="{prefix}_pinB_{idx}" type="box" pos="{p2x:.5f} {p2y:.5f} -0.0042" '
            f'size="0.0040 0.0013 0.0009" euler="{ez}" rgba="0.86 0.89 0.92 1" contype="0" conaffinity="0"/>'
        )
    return "\n".join(lines)


def _ur5e_arm_xml(tag, base_pos, base_yaw_rad, cap_mat, tool_xml):
    """
    真实 Universal Robots UR5e 六轴工业机械臂 (基于官方 CAD 网格 + 真实动力学惯量参数)
    通过旋转底座 yaw 使 j0=0 时机械臂正对工作台中心 (0,0)
    """
    bx, by, bz = base_pos
    rz = base_yaw_rad
    return f"""
    <!-- ================= Universal Robots UR5e 工业六轴臂 ({tag.upper()}) ================= -->
    <body name="ur5e_{tag}_pedestal" pos="{bx:.4f} {by:.4f} {bz:.4f}">
      <geom type="cylinder" pos="0 0 -0.015" size="0.085 0.015" rgba="0.20 0.23 0.27 1" contype="0" conaffinity="0"/>
      <body name="arm_{tag}_base" pos="0 0 0" euler="0 0 {rz:.6f}" childclass="ur5e">
        <inertial mass="4.0" pos="0 0 0" diaginertia="0.004433 0.004433 0.0072"/>
        <geom mesh="base_0" material="black" class="ur_vis"/>
        <geom mesh="base_1" material="jointgray" class="ur_vis"/>
        <body name="arm_{tag}_shoulder" pos="0 0 0.163">
          <inertial mass="3.7" pos="0 0 0" diaginertia="0.010267 0.010267 0.00666"/>
          <joint name="{tag}_j0" axis="0 0 1" class="ur_j_big"/>
          <geom mesh="shoulder_0" material="{cap_mat}" class="ur_vis"/>
          <geom mesh="shoulder_1" material="black" class="ur_vis"/>
          <geom mesh="shoulder_2" material="jointgray" class="ur_vis"/>
          <body name="arm_{tag}_upper" pos="0 0.138 0" quat="1 0 1 0">
            <inertial mass="8.393" pos="0 0 0.2125" diaginertia="0.133886 0.133886 0.015107"/>
            <joint name="{tag}_j1" axis="0 1 0" class="ur_j_big"/>
            <geom mesh="upperarm_0" material="linkgray" class="ur_vis"/>
            <geom mesh="upperarm_1" material="black" class="ur_vis"/>
            <geom mesh="upperarm_2" material="jointgray" class="ur_vis"/>
            <geom mesh="upperarm_3" material="{cap_mat}" class="ur_vis"/>
            <body name="arm_{tag}_fore" pos="0 -0.131 0.425">
              <inertial mass="2.275" pos="0 0 0.196" diaginertia="0.03118 0.03118 0.004095"/>
              <joint name="{tag}_j2" axis="0 1 0" range="-3.14159 3.14159" class="ur_j_big"/>
              <geom mesh="forearm_0" material="{cap_mat}" class="ur_vis"/>
              <geom mesh="forearm_1" material="linkgray" class="ur_vis"/>
              <geom mesh="forearm_2" material="black" class="ur_vis"/>
              <geom mesh="forearm_3" material="jointgray" class="ur_vis"/>
              <body name="arm_{tag}_wrist1" pos="0 0 0.392" quat="1 0 1 0">
                <inertial mass="1.219" pos="0 0.127 0" diaginertia="0.00256 0.00256 0.002194"/>
                <joint name="{tag}_j3" axis="0 1 0" class="ur_j_small"/>
                <geom mesh="wrist1_0" material="black" class="ur_vis"/>
                <geom mesh="wrist1_1" material="{cap_mat}" class="ur_vis"/>
                <geom mesh="wrist1_2" material="jointgray" class="ur_vis"/>
                <body name="arm_{tag}_wrist2" pos="0 0.127 0">
                  <inertial mass="1.219" pos="0 0 0.1" diaginertia="0.00256 0.00256 0.002194"/>
                  <joint name="{tag}_j4" axis="0 0 1" class="ur_j_small"/>
                  <geom mesh="wrist2_0" material="black" class="ur_vis"/>
                  <geom mesh="wrist2_1" material="{cap_mat}" class="ur_vis"/>
                  <geom mesh="wrist2_2" material="jointgray" class="ur_vis"/>
                  <body name="arm_{tag}_wrist3" pos="0 0 0.1">
                    <inertial mass="0.189" pos="0 0.077 0" quat="1 0 0 1" diaginertia="0.000132 0.000099 0.000099"/>
                    <joint name="{tag}_j5" axis="0 1 0" class="ur_j_small"/>
                    <geom mesh="wrist3" material="linkgray" class="ur_vis"/>
                    <!-- 法兰安装座 (quat 将法兰外法向对齐为工具 -Z 方向) -->
                    <body name="arm_{tag}_tool" pos="0 0.100 0" quat="0.7071068 0.7071068 0 0">
                      <geom type="cylinder" pos="0 0 -0.012" size="0.031 0.012" rgba="0.14 0.16 0.19 1" contype="0" conaffinity="0"/>
{tool_xml}
                    </body>
                  </body>
                </body>
              </body>
            </body>
          </body>
        </body>
      </body>
    </body>
"""


def build_xml():
    generate_textures()
    rework.texture(ASSET_DIR)

    pad_xml = []
    for i, (px, py, s_idx, ang) in enumerate(pad_positions()):
        ez = f"0 0 {ang:.5f}"
        pad_xml.append(
            f'    <geom name="copper_{i:02d}" type="box" pos="{px:.5f} {py:.5f} 0.0004" '
            f'size="0.0075 0.0020 0.0004" euler="{ez}" rgba="0.80 0.62 0.34 1" contype="0" conaffinity="0"/>'
        )
        pad_xml.append(
            f'    <geom name="solder_{i:02d}" type="ellipsoid" pos="{px:.5f} {py:.5f} 0.0012" '
            f'size="0.0062 0.0019 0.0014" euler="{ez}" rgba="0.82 0.85 0.89 1" contype="0" conaffinity="0"/>'
        )
        pad_xml.append(
            f'    <geom name="flux_{i:02d}" type="ellipsoid" pos="{px:.5f} {py:.5f} 0.0032" '
            f'size="0.0058 0.0028 0.0015" euler="{ez}" rgba="0.95 0.68 0.16 0.0" contype="0" conaffinity="0"/>'
        )

    smd_xml = []
    rnd = random.Random(9)
    for _ in range(28):
        sx = rnd.uniform(-0.27, 0.27)
        sy = rnd.uniform(-0.17, 0.17)
        if abs(sx) < 0.125 and abs(sy) < 0.125:
            continue
        ang = 0.0 if rnd.random() < 0.5 else 1.5708
        if rnd.random() < 0.55:
            smd_xml.append(
                f'    <geom type="box" pos="{sx:.4f} {sy:.4f} 0.0022" size="0.008 0.004 0.0022" '
                f'euler="0 0 {ang:.4f}" rgba="0.12 0.13 0.15 1" contype="0" conaffinity="0"/>'
            )
        else:
            smd_xml.append(
                f'    <geom type="box" pos="{sx:.4f} {sy:.4f} 0.0035" size="0.010 0.006 0.0035" '
                f'euler="0 0 {ang:.4f}" rgba="0.72 0.55 0.34 1" contype="0" conaffinity="0"/>'
            )
    smd_xml.extend([
        '    <geom type="box" pos="0.21 -0.10 0.011" size="0.024 0.024 0.011" rgba="0.24 0.26 0.29 1" contype="0" conaffinity="0"/>',
        '    <geom type="box" pos="-0.21 0.10 0.0045" size="0.026 0.026 0.0045" rgba="0.12 0.13 0.15 1" contype="0" conaffinity="0"/>',
        '    <geom type="cylinder" pos="-0.23 -0.13 0.020" size="0.016 0.020" rgba="0.14 0.24 0.52 1" contype="0" conaffinity="0"/>',
        '    <geom type="cylinder" pos="-0.23 -0.13 0.0405" size="0.0155 0.001" rgba="0.82 0.85 0.88 1" contype="0" conaffinity="0"/>',
        '    <geom type="box" pos="0.21 0.11 0.005" size="0.018 0.009 0.005" rgba="0.82 0.85 0.89 1" contype="0" conaffinity="0"/>',
    ])

    tool_a = """
                      <geom type="cylinder" pos="0 0 -0.040" size="0.018 0.018" rgba="0.76 0.79 0.83 1" contype="0" conaffinity="0"/>
                      <geom name="a_force_cell" type="cylinder" pos="0 0 -0.064" size="0.020 0.007" rgba="0.20 0.58 0.82 1" contype="0" conaffinity="0"/>
                      <site name="a_tip" pos="0 0 -0.140" size="0.003" rgba="0.2 0.9 1 0.5"/>
                      <body name="a_jaw_l" pos="0 0.004 -0.078">
                        <joint name="a_grip_l" type="slide" axis="0 1 0" range="-0.003 0.065" damping="2.2" armature="0.008"/>
                        <geom name="a_blade_l" type="box" pos="0 0 -0.034" size="0.0045 0.0022 0.034" rgba="0.75 0.79 0.84 1" friction="1.8 0.05 0.02" mass="0.02"/>
                        <site name="a_touch_l_site" pos="0 -0.0022 -0.060" size="0.005 0.002 0.010" type="box" rgba="0 1 1 0"/>
                      </body>
                      <body name="a_jaw_r" pos="0 -0.004 -0.078">
                        <joint name="a_grip_r" type="slide" axis="0 -1 0" range="-0.003 0.065" damping="2.2" armature="0.008"/>
                        <geom name="a_blade_r" type="box" pos="0 0 -0.034" size="0.0045 0.0022 0.034" rgba="0.75 0.79 0.84 1" friction="1.8 0.05 0.02" mass="0.02"/>
                        <site name="a_touch_r_site" pos="0 0.0022 -0.060" size="0.005 0.002 0.010" type="box" rgba="0 1 1 0"/>
                      </body>
"""

    tool_b = rework.tool_xml() + """
                      <geom name="b_iron_handle" type="cylinder" pos="0 0 -0.054" size="0.017 0.028" rgba="0.20 0.23 0.27 1" contype="0" conaffinity="0"/>
                      <geom name="b_iron_ring" type="cylinder" pos="0 0 -0.036" size="0.0185 0.004" rgba="0.92 0.48 0.16 1" contype="0" conaffinity="0"/>
                      <geom name="b_iron_shaft" type="cylinder" pos="0 0 -0.102" size="0.007 0.020" rgba="0.76 0.80 0.84 1" contype="0" conaffinity="0"/>
                      <geom name="b_iron_cone" type="cylinder" pos="0 0 -0.128" size="0.0045 0.009" rgba="0.92 0.38 0.14 1" contype="0" conaffinity="0"/>
                      <geom name="b_iron_point" type="sphere" pos="0 0 -0.139" size="0.0028" rgba="1.0 0.46 0.12 1" contype="0" conaffinity="0"/>
                      <geom name="b_flux_barrel" type="cylinder" pos="0 0 -0.062" size="0.015 0.032" rgba="0.94 0.72 0.24 0.0" contype="0" conaffinity="0"/>
                      <geom name="b_flux_cap" type="cylinder" pos="0 0 -0.032" size="0.0165 0.004" rgba="0.92 0.94 0.96 0.0" contype="0" conaffinity="0"/>
                      <geom name="b_flux_hub" type="cylinder" pos="0 0 -0.102" size="0.006 0.008" rgba="0.22 0.68 0.98 0.0" contype="0" conaffinity="0"/>
                      <geom name="b_flux_needle" type="cylinder" pos="0 0 -0.124" size="0.0018 0.015" rgba="0.82 0.85 0.90 0.0" contype="0" conaffinity="0"/>
                      <site name="b_tip" pos="0 0 -0.140" size="0.003" rgba="1 0.6 0.2 0.5"/>
"""

    tool_c = """
                      <geom type="cylinder" pos="0 0 -0.062" size="0.025 0.036" rgba="0.22 0.25 0.30 1" contype="0" conaffinity="0"/>
                      <geom type="cylinder" pos="0 0 -0.036" size="0.026 0.004" rgba="0.52 0.64 0.78 1" contype="0" conaffinity="0"/>
                      <geom name="c_nozzle" type="cylinder" pos="0 0 -0.114" size="0.015 0.016" rgba="0.72 0.75 0.80 1" contype="0" conaffinity="0"/>
                      <geom name="c_nozzle_tip" type="cylinder" pos="0 0 -0.135" size="0.011 0.005" rgba="0.78 0.54 0.38 1" contype="0" conaffinity="0"/>
                      <geom name="c_air_jet1" type="cylinder" pos="0 0 -0.158" size="0.016 0.020" rgba="1.0 0.52 0.14 0.0" contype="0" conaffinity="0"/>
                      <geom name="c_air_jet2" type="cylinder" pos="0 0 -0.186" size="0.028 0.016" rgba="1.0 0.38 0.08 0.0" contype="0" conaffinity="0"/>
                      <site name="c_tip" pos="0 0 -0.140" size="0.003" rgba="0.7 0.5 1 0.5"/>
"""

    smoke_xml = [
        f'    <body name="smoke_{i}" mocap="true" pos="0 0 -2.0">'
        f'<geom name="smoke_g_{i}" type="sphere" size="0.009" rgba="0.78 0.84 0.90 0.0" contype="0" conaffinity="0"/></body>'
        for i in range(10)
    ]

    act_xml = []
    for tag in ("a", "b", "c"):
        for idx, cls in enumerate(("ur_act_big", "ur_act_big", "ur_act_big", "ur_act_small", "ur_act_small", "ur_act_small")):
            act_xml.append(f'    <general name="act_{tag}_j{idx}" joint="{tag}_j{idx}" class="{cls}"/>')

    mesh_files = [
        "base_0.obj", "base_1.obj", "shoulder_0.obj", "shoulder_1.obj", "shoulder_2.obj",
        "upperarm_0.obj", "upperarm_1.obj", "upperarm_2.obj", "upperarm_3.obj",
        "forearm_0.obj", "forearm_1.obj", "forearm_2.obj", "forearm_3.obj",
        "wrist1_0.obj", "wrist1_1.obj", "wrist1_2.obj",
        "wrist2_0.obj", "wrist2_1.obj", "wrist2_2.obj", "wrist3.obj",
    ]
    mesh_xml = "\n".join([f'    <mesh file="ur5e/{fn}"/>' for fn in mesh_files])

    xml = f"""<mujoco model="EdgeSolder_UR5e_Workstation">
  <compiler angle="radian" meshdir="assets" texturedir="assets" autolimits="true"/>
  <option timestep="0.002" gravity="0 0 -9.81" integrator="implicitfast" cone="elliptic"/>

  <visual>
    <global offwidth="1920" offheight="1080"/>
    <map znear=".00065" zfar="5"/>
    <quality shadowsize="2048" offsamples="4" numslices="28"/>
    <headlight ambient="0.36 0.37 0.41" diffuse="0.28 0.30 0.32" specular="0.12 0.13 0.15"/>
    <scale forcewidth="0.035" contactwidth="0.06" contactheight="0.025" framelength="0.12" framewidth="0.008"/>
    <rgba contactforce="0.98 0.42 0.15 0.9" contactpoint="1.0 0.85 0.2 0.9"/>
  </visual>

  <default>
    <default class="ur5e">
      <material specular="0.55" shininess="0.35"/>
      <default class="ur_vis">
        <geom type="mesh" contype="0" conaffinity="0"/>
      </default>
      <default class="ur_j_big">
        <joint range="-6.28319 6.28319" armature="0.12" damping="8.0"/>
      </default>
      <default class="ur_j_small">
        <joint range="-6.28319 6.28319" armature="0.04" damping="2.5"/>
      </default>
      <default class="ur_act_big">
        <general gaintype="fixed" biastype="affine" ctrlrange="-6.28319 6.28319" gainprm="2200" biasprm="0 -2200 -260" forcerange="-180 180"/>
      </default>
      <default class="ur_act_small">
        <general gaintype="fixed" biastype="affine" ctrlrange="-6.28319 6.28319" gainprm="650" biasprm="0 -650 -75" forcerange="-45 45"/>
      </default>
    </default>
  </default>

  <asset>
    <texture type="cube" name="foam_tex" gridsize="6 1" gridlayout="RLUDFB" file="sponge.png"/>
    <material name="porous" texture="foam_tex" specular=".025" shininess=".1"/>
    <material name="rosin" specular=".72" shininess=".6"/>
    <material name="alloy" specular=".47" shininess=".37"/>
    <texture name="sky" type="skybox" builtin="gradient" rgb1="0.20 0.25 0.31" rgb2="0.10 0.13 0.17" width="512" height="512"/>
    <texture name="floor_tex" type="2d" builtin="checker" mark="edge" rgb1="0.26 0.30 0.35" rgb2="0.22 0.26 0.31" markrgb="0.34 0.39 0.45" width="512" height="512"/>
    <material name="floor_mat" texture="floor_tex" texrepeat="10 10" reflectance="0.08" shininess="0.25"/>
    <texture name="pcb_tex" type="2d" file="pcb_tex.png"/>
    <material name="pcb_mat" texture="pcb_tex" specular="0.30" shininess="0.45"/>
    <texture name="chip_old_tex" type="2d" file="chip_old_tex.png"/>
    <material name="chip_old_mat" texture="chip_old_tex" specular="0.22" shininess="0.3"/>
    <texture name="chip_new_tex" type="2d" file="chip_new_tex.png"/>
    <material name="chip_new_mat" texture="chip_new_tex" specular="0.25" shininess="0.4"/>

    <material class="ur5e" name="black" rgba="0.06 0.06 0.07 1"/>
    <material class="ur5e" name="jointgray" rgba="0.30 0.31 0.33 1"/>
    <material class="ur5e" name="linkgray" rgba="0.83 0.84 0.86 1"/>
    <material class="ur5e" name="urblue" rgba="0.38 0.63 0.82 1"/>
    <material class="ur5e" name="uramber" rgba="0.86 0.53 0.22 1"/>
    <material class="ur5e" name="urslate" rgba="0.52 0.56 0.76 1"/>

{mesh_xml}
  </asset>

  <worldbody>
    <light name="key_light" pos="0.65 -0.85 1.65" dir="-0.32 0.42 -0.85" diffuse="0.59 0.58 0.54" specular="0.47 0.45 0.42" castshadow="true"/>
    <light name="fill_light" pos="-0.85 0.65 1.25" dir="0.52 -0.38 -0.76" diffuse="0.27 0.29 0.32" specular="0.17 0.18 0.2" castshadow="false"/>
    <light name="rim_light" pos="0.0 1.05 1.00" dir="0.0 -0.75 -0.66" diffuse="0.15 0.17 0.23" specular="0.19 0.19 0.23" castshadow="false"/>

    <camera name="cam_overhead" pos="0.0 -0.22 0.34" xyaxes="1 0 0 0 0.84 0.54" fovy="26"/>
    <camera name="cam_macro" pos="0.145 -0.175 0.095" xyaxes="0.77 0.64 0 -0.26 0.31 0.91" fovy="27"/>
    <camera name="cam_wide" pos="0.0 -1.32 0.92" xyaxes="1 0 0 0 0.56 0.83" fovy="40"/>

    <!-- 实验室工程网格地面与光学隔振实验台 -->
    <geom name="lab_floor" type="plane" pos="0 0 -0.08" size="3.0 3.0 0.05" material="floor_mat"/>
    <geom name="optical_table" type="box" pos="0 0 -0.065" size="0.80 0.62 0.015" rgba="0.18 0.21 0.25 1"/>
    <geom name="esd_mat" type="box" pos="0 0 -0.049" size="0.40 0.29 0.0015" rgba="0.12 0.25 0.34 1" contype="0" conaffinity="0"/>

    <!-- PCB 支撑柱与主板 -->
    <geom type="cylinder" pos="-0.295 -0.195 -0.028" size="0.012 0.022" rgba="0.68 0.72 0.78 1" contype="0" conaffinity="0"/>
    <geom type="cylinder" pos=" 0.295 -0.195 -0.028" size="0.012 0.022" rgba="0.68 0.72 0.78 1" contype="0" conaffinity="0"/>
    <geom type="cylinder" pos="-0.295  0.195 -0.028" size="0.012 0.022" rgba="0.68 0.72 0.78 1" contype="0" conaffinity="0"/>
    <geom type="cylinder" pos=" 0.295  0.195 -0.028" size="0.012 0.022" rgba="0.68 0.72 0.78 1" contype="0" conaffinity="0"/>
    <geom name="pcb_board" type="box" pos="0 0 -0.006" size="0.33 0.23 0.006" material="pcb_mat" friction="1.1 0.02 0.01"/>
    <geom name="heat_glow" type="cylinder" pos="0 0 0.0003" size="0.088 0.0002" rgba="1.0 0.36 0.08 0.0" contype="0" conaffinity="0"/>

{chr(10).join(pad_xml)}
{rework.surface_xml(pad_positions())}
{chr(10).join(smd_xml)}

    <!-- 废料回收盒 (红) -->
    <body name="discard_bin" pos="-0.44 -0.17 -0.048">
      <geom type="box" pos="0 0 0.004" size="0.072 0.072 0.004" rgba="0.42 0.16 0.18 1" priority="1" solref=".005 1" friction="1.0 0.02 0.01"/>
      <geom type="box" pos="0 0.068 0.022" size="0.072 0.004 0.018" rgba="0.56 0.20 0.22 1"/>
      <geom type="box" pos="0 -0.068 0.022" size="0.072 0.004 0.018" rgba="0.56 0.20 0.22 1"/>
      <geom type="box" pos="0.068 0 0.022" size="0.004 0.064 0.018" rgba="0.56 0.20 0.22 1"/>
      <geom type="box" pos="-0.068 0 0.022" size="0.004 0.064 0.018" rgba="0.56 0.20 0.22 1"/>
    </body>

    <!-- 新芯片供料盘 (蓝) -->
    <body name="feeder_tray" pos="-0.44 0.17 0.0">
      <geom type="box" pos="0 0 -0.024" size="0.068 0.068 0.024" rgba="0.15 0.28 0.44 1" friction="1.1 0.02 0.01"/>
      <geom type="box" pos="0 0.064 0.004" size="0.068 0.004 0.004" rgba="0.24 0.48 0.74 1" contype="0" conaffinity="0"/>
      <geom type="box" pos="0 -0.064 0.004" size="0.068 0.004 0.004" rgba="0.24 0.48 0.74 1" contype="0" conaffinity="0"/>
      <geom type="box" pos="0.064 0 0.004" size="0.004 0.060 0.004" rgba="0.24 0.48 0.74 1" contype="0" conaffinity="0"/>
      <geom type="box" pos="-0.064 0 0.004" size="0.004 0.060 0.004" rgba="0.24 0.48 0.74 1" contype="0" conaffinity="0"/>
    </body>

    <!-- 自动换刀架 -->
    <body name="tool_rack" pos="0.44 -0.18 -0.048">
      <geom type="box" pos="0 0 0.024" size="0.082 0.044 0.024" rgba="0.22 0.26 0.32 1" contype="0" conaffinity="0"/>
      <geom type="box" pos="0 0.024 0.056" size="0.082 0.012 0.010" rgba="0.30 0.36 0.44 1" contype="0" conaffinity="0"/>
      <geom name="rack_iron" type="cylinder" pos="-0.032 0 0.078" size="0.015 0.026" rgba="0.20 0.23 0.27 0.0" contype="0" conaffinity="0"/>
      <geom name="rack_flux" type="cylinder" pos=" 0.032 0 0.078" size="0.014 0.028" rgba="0.94 0.72 0.24 0.85" contype="0" conaffinity="0"/>
    </body>

    <!-- 自由刚体 1: 故障旧芯片 U3 -->
    <body name="old_chip" pos="0 0 0.006">
      <freejoint name="old_chip_jnt"/>
      <geom name="old_chip_col" type="box" size="0.040 0.040 0.006" material="chip_old_mat" mass="0.045" friction="1.6 0.04 0.02"/>
{_chip_pin_geoms("old")}
    </body>

    <!-- 自由刚体 2: 良品新芯片 -->
    <body name="new_chip" pos="-0.44 0.17 0.006">
      <freejoint name="new_chip_jnt"/>
      <geom name="new_chip_col" type="box" size="0.040 0.040 0.006" material="chip_new_mat" mass="0.045" friction="1.6 0.04 0.02"/>
{_chip_pin_geoms("new")}
    </body>

{_ur5e_arm_xml("a", (-0.64, 0.00, -0.05), 0.0,          "urblue",  tool_a)}
{_ur5e_arm_xml("b", ( 0.64, 0.00, -0.05), math.pi,      "uramber", tool_b)}
{_ur5e_arm_xml("c", ( 0.00, 0.62, -0.05), -math.pi / 2, "urslate", tool_c)}

{chr(10).join(smoke_xml)}
  </worldbody>

  <equality>
    <weld name="grip_old" body1="arm_a_tool" body2="old_chip" relpose="0 0 -0.140 1 0 0 0" active="false" solref="0.008 1"/>
    <weld name="grip_new" body1="arm_a_tool" body2="new_chip" relpose="0 0 -0.140 1 0 0 0" active="false" solref="0.008 1"/>
  </equality>

  <actuator>
{chr(10).join(act_xml)}
    <position name="act_a_grip_l" joint="a_grip_l" kp="320" kv="22" forcerange="-35 35"/>
    <position name="act_a_grip_r" joint="a_grip_r" kp="320" kv="22" forcerange="-35 35"/>
  </actuator>

  <sensor>
    <touch name="touch_jaw_L" site="a_touch_l_site"/>
    <touch name="touch_jaw_R" site="a_touch_r_site"/>
    <user name="IR_Tmax_x100C" dim="1" needstage="acc"/>
    <user name="IR_PadMin_x100C" dim="1" needstage="acc"/>
    <user name="Rebound_Disp_mm" dim="1" needstage="acc"/>
    <user name="Contact_Force_N" dim="1" needstage="acc"/>
  </sensor>
</mujoco>
"""
    xml_path = os.path.join(HERE, "workstation.xml")
    with open(xml_path, "w", encoding="utf-8") as f:
        f.write(xml)
    return xml_path


if __name__ == "__main__":
    p = build_xml()
    print("Generated UR5e workstation:", p)


