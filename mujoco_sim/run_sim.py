# -*- coding: utf-8 -*-
"""
EdgeSolder-Pro · 基于 MuJoCo 官方物理仿真引擎 + 3 台真实 Universal Robots UR5e 六轴工业机械臂
支持:
  1. 打开 MuJoCo 官方原生桌面软件界面 (--viewer):
     带完整左侧 Simulation / Rendering / Visualization / Sensor / Joint / Control 工程菜单，
     实时显示碰撞接触力矢量箭头、液态焊锡表面张力矢量、TCP 三维坐标轴、关节力矩与热力传感数据
  2. 导出 1080p 仿真视频 (--out EdgeSolder_MuJoCo_Demo.mp4)
"""
import argparse
import math
import os
import random
import subprocess
import time
from collections import deque

import mujoco
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from rework import Surface
from build_model import MM_PER_UNIT, build_xml, pad_positions

HERE = os.path.dirname(os.path.abspath(__file__))

# UR5e 标准肘部朝上种子构型 (6 关节弧度)
UR5E_SEED = np.array([0.0, -1.42, 1.72, -1.8708, -1.5708, 0.0], dtype=np.float64)


def load_cn_font(size, bold=False):
    paths = [
        r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\arial.ttf",
    ]
    for p in paths:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def ease_in_out(t):
    t = max(0.0, min(1.0, t))
    return 4 * t * t * t if t < 0.5 else 1 - ((-2 * t + 2) ** 3) / 2


def make_ironbow_lut():
    stops = [
        (0.00, (10, 8, 36)),
        (0.18, (56, 12, 118)),
        (0.38, (168, 20, 136)),
        (0.58, (238, 76, 32)),
        (0.76, (255, 166, 12)),
        (0.90, (255, 232, 92)),
        (1.00, (255, 255, 255)),
    ]
    lut = np.zeros((256, 3), dtype=np.uint8)
    for i in range(256):
        t = i / 255.0
        for k in range(len(stops) - 1):
            if t <= stops[k + 1][0] or k == len(stops) - 2:
                t0, c0 = stops[k]
                t1, c1 = stops[k + 1]
                f = (t - t0) / max(1e-6, t1 - t0)
                lut[i] = [int(c0[c] + (c1[c] - c0[c]) * f) for c in range(3)]
                break
    return lut


IRONBOW = make_ironbow_lut()


class ThermalField2D:
    def __init__(self, n=80, half_span=0.14):
        self.n = n
        self.half = half_span
        self.T = np.full((n, n), 25.0, dtype=np.float64)
        xs = np.linspace(-half_span, half_span, n)
        ys = np.linspace(-half_span, half_span, n)
        self.XX, self.YY = np.meshgrid(xs, ys)

    def step(self, dt, gun_pos, gun_power, gun_Tair, iron_pos, iron_active, fan_on):
        T = self.T
        padded = np.pad(T, 1, mode="edge")
        lap = (
            padded[1:-1, 2:]
            + padded[1:-1, :-2]
            + padded[2:, 1:-1]
            + padded[:-2, 1:-1]
            - 4.0 * T
        )
        alpha = 18.0
        h_cool = 0.55 if fan_on else 0.085
        dT = alpha * lap - h_cool * (T - 25.0)

        if gun_power > 1e-3:
            gx, gy, gz = gun_pos
            h = max(0.015, gz)
            sigma = 0.076 + 0.24 * h
            r2 = (self.XX - gx) ** 2 + (self.YY - gy) ** 2
            gain = 0.78 * min(1.8, 0.15 / (h + 0.045)) * gun_power
            w = gain * np.exp(-r2 / (2.0 * sigma * sigma))
            dT += w * (gun_Tair - T)

        if iron_active and iron_pos[2] < 0.016:
            ix, iy, _ = iron_pos
            sigma_i = 0.010
            r2_i = (self.XX - ix) ** 2 + (self.YY - iy) ** 2
            w_i = 9.5 * np.exp(-r2_i / (2.0 * sigma_i * sigma_i))
            dT += w_i * (360.0 - T)

        self.T = np.clip(T + dt * dT, 25.0, 420.0)

    def sample(self, x, y):
        fx = (x + self.half) / (2.0 * self.half) * (self.n - 1)
        fy = (y + self.half) / (2.0 * self.half) * (self.n - 1)
        ix = int(np.clip(fx, 0, self.n - 2))
        iy = int(np.clip(fy, 0, self.n - 2))
        ux, uy = fx - ix, fy - iy
        T = self.T
        return (
            T[iy, ix] * (1 - ux) * (1 - uy)
            + T[iy, ix + 1] * ux * (1 - uy)
            + T[iy + 1, ix] * (1 - ux) * uy
            + T[iy + 1, ix + 1] * ux * uy
        )

    def chip_max(self):
        c0 = int(0.32 * self.n)
        c1 = int(0.68 * self.n)
        return float(self.T[c0:c1, c0:c1].max())


# IDs used by captured poses remain stable when the procedure changes.
ORDER = (0,9,1,2,3,4,5,6,7,8,10)
STEPS = ["1.云端诊断","3.热风吹焊","4.熔点识别","5.微触检测","6.拆下芯片",
         "7.烙铁整平","8.海绵清洁","9.逐点挤膏","10.对位贴装","2.拆焊涂焊油","11.热风回流"]


class EdgeSolderSim:
    def __init__(self, mode="edge"):
        xml_path = build_xml()
        self.model = mujoco.MjModel.from_xml_path(xml_path)
        self.data = mujoco.MjData(self.model)
        self.ik_data = mujoco.MjData(self.model)
        self.mode = mode
        self.dt = self.model.opt.timestep

        m = self.model
        self.act_ids = {}
        self.jnt_qpos = {}
        self.jnt_dof = {}
        self.tool_body = {}
        self.site_tip = {}
        for arm in ("a", "b", "c"):
            self.act_ids[arm] = [
                mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_ACTUATOR, f"act_{arm}_j{i}")
                for i in range(6)
            ]
            self.jnt_qpos[arm] = [
                m.jnt_qposadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, f"{arm}_j{i}")]
                for i in range(6)
            ]
            self.jnt_dof[arm] = [
                m.jnt_dofadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, f"{arm}_j{i}")]
                for i in range(6)
            ]
            self.tool_body[arm] = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, f"arm_{arm}_tool")
            self.site_tip[arm] = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_SITE, f"{arm}_tip")

        self.act_grip_l = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_ACTUATOR, "act_a_grip_l")
        self.act_grip_r = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_ACTUATOR, "act_a_grip_r")
        self.qpos_grip_l = m.jnt_qposadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, "a_grip_l")]
        self.qpos_grip_r = m.jnt_qposadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, "a_grip_r")]

        self.body_tool_a = self.tool_body["a"]
        self.body_old = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "old_chip")
        self.body_new = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "new_chip")
        self.qadr_old = m.jnt_qposadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, "old_chip_jnt")]
        self.vadr_old = m.jnt_dofadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, "old_chip_jnt")]
        self.qadr_new = m.jnt_qposadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, "new_chip_jnt")]
        self.vadr_new = m.jnt_dofadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, "new_chip_jnt")]

        self.eq_old = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_EQUALITY, "grip_old")
        self.eq_new = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_EQUALITY, "grip_new")

        # 原生传感器地址 (供 MuJoCo 官方桌面窗口 Sensor 面板实时绘图)
        self.sens_adr_tmax = m.sensor_adr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_SENSOR, "IR_Tmax_x100C")]
        self.sens_adr_pmin = m.sensor_adr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_SENSOR, "IR_PadMin_x100C")]
        self.sens_adr_disp = m.sensor_adr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_SENSOR, "Rebound_Disp_mm")]
        self.sens_adr_force = m.sensor_adr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_SENSOR, "Contact_Force_N")]

        self.pads = pad_positions()
        self.solder_gids = [mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, f"solder_{i:02d}") for i in range(40)]
        self.flux_gids = [mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, f"flux_{i:02d}") for i in range(40)]
        self.pad_h = np.full(40, 0.0014, dtype=np.float64)
        self.flux_amt = np.zeros(40, dtype=np.float64)

        self.gid_heat_glow = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, "heat_glow")
        self.gid_jet1 = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, "c_air_jet1")
        self.gid_jet2 = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, "c_air_jet2")
        self.iron_gids = [
            mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, n)
            for n in ("b_iron_handle", "b_iron_ring", "b_iron_shaft", "b_iron_cone", "b_iron_point")
        ]
        self.flux_tool_gids = [
            mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, n)
            for n in ("b_flux_barrel", "b_flux_cap", "b_flux_hub", "b_flux_needle")
        ]
        self.gid_rack_iron = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, "rack_iron")
        self.gid_rack_flux = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, "rack_flux")

        self.smoke_mocap_ids = [
            m.body_mocapid[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, f"smoke_{i}")]
            for i in range(10)
        ]
        self.smoke_gids = [mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, f"smoke_g_{i}") for i in range(10)]
        self.smoke_state = [{"pos": np.array([0.0, 0.0, -2.0]), "vel": np.zeros(3), "life": 0.0, "max": 1.0} for _ in range(10)]
        self.smoke_idx = 0

        self.homes = {
            "a": np.array([-0.26, 0.06, 0.17]),
            "b": np.array([0.26, -0.06, 0.17]),
            "c": np.array([0.00, 0.24, 0.20]),
        }
        self.arm_cmd = {k: v.copy() for k, v in self.homes.items()}
        self.arm_yaw = {"a": 0.0, "b": 0.0, "c": 0.0}
        self.q_last = {k: UR5E_SEED.copy() for k in ("a", "b", "c")}
        self._jacp = np.zeros((3, m.nv))
        self._jacr = np.zeros((3, m.nv))

        self.grip_cmd = 0.048
        self.b_tool = "iron"
        self.dispensing_flux = False
        self.c_orbit = None

        # 初始化三台 UR5e 6-DOF 关节角到待命位
        for arm in ("a", "b", "c"):
            q = self.solve_ur5e_ik(arm, self.arm_cmd[arm], 0.0, max_iter=30)
            self.q_last[arm] = q
            for idx, adr in enumerate(self.jnt_qpos[arm]):
                self.data.qpos[adr] = q[idx]
            for idx, aid in enumerate(self.act_ids[arm]):
                self.data.ctrl[aid] = q[idx]
        self.data.qpos[self.qpos_grip_l] = self.grip_cmd
        self.data.qpos[self.qpos_grip_r] = self.grip_cmd
        self.data.ctrl[self.act_grip_l] = self.grip_cmd
        self.data.ctrl[self.act_grip_r] = self.grip_cmd
        mujoco.mj_forward(self.model, self.data)

        self.thermal = ThermalField2D(n=80, half_span=0.14)
        self.gun_on = False
        self.gun_u = 0.0
        self.gun_Tair = 465.0
        self.T_set = 248.0
        self.fan_on = False
        self.T_max = 25.0
        self.pad_temps = np.full(40, 25.0)
        self.pad_min = 25.0
        self.peak_T = 25.0
        self.overheat = False
        self._overheat_logged = False
        self.molten = False
        self.old_attached = True
        self.new_on_board = False
        self.rebound_active = False
        self.rebound_pushing = False

        self.ctrl_last_t = -1.0
        self.ctrl_u = 0.0
        self.ctrl_lat = 0.004
        self.temp_hist = deque(maxlen=2500)
        self.chart_temp = deque(maxlen=600)
        self.chart_force = deque(maxlen=420)
        self.logs = deque(maxlen=7)

        self.step_idx = 0
        self.caption = "系统初始化就绪"
        self.active_chip_disp_mm = 0.0
        self.contact_force_mN = 0.0

        self.cam_goal = {
            "lookat": np.array([0.0, 0.02, 0.08]),
            "distance": 1.26,
            "azimuth": 90.0,
            "elevation": -32.0,
        }
        self.cam_cur = {
            "lookat": self.cam_goal["lookat"].copy(),
            "distance": self.cam_goal["distance"],
            "azimuth": self.cam_goal["azimuth"],
            "elevation": self.cam_goal["elevation"],
        }

        self.on_frame_cb = None
        self._next_render_t = 0.0
        self.fps = 30
        self.surface = Surface(self)
        self.dofs = np.concatenate(list(self.jnt_dof.values()))
        self.last_target = {}
        self.velocity_gain = (-m.actuator_biasprm[:18,2]/m.actuator_gainprm[:18,0]).reshape(3,6)
        self.rng = random.Random(42)

    def solve_ur5e_ik(self, arm, target_xyz, yaw=0.0, max_iter=6):
        """基于 MuJoCo mj_jacSite 雅可比矩阵的 6-DOF 阻尼最小二乘逆运动学"""
        q_adrs = self.jnt_qpos[arm]
        v_adrs = self.jnt_dof[arm]
        sid = self.site_tip[arm]
        bid = self.tool_body[arm]
        q = self.q_last[arm].copy()

        cy, sy = math.cos(yaw), math.sin(yaw)
        R_des = np.array([[cy, -sy, 0.0], [sy, cy, 0.0], [0.0, 0.0, 1.0]])

        for _ in range(max_iter):
            for i, adr in enumerate(q_adrs):
                self.ik_data.qpos[adr] = q[i]
            mujoco.mj_kinematics(self.model, self.ik_data)
            mujoco.mj_comPos(self.model, self.ik_data)
            ep = np.asarray(target_xyz) - self.ik_data.site_xpos[sid]
            R_cur = self.ik_data.xmat[bid].reshape(3, 3)
            er = 0.5 * (
                np.cross(R_cur[:, 0], R_des[:, 0])
                + np.cross(R_cur[:, 1], R_des[:, 1])
                + np.cross(R_cur[:, 2], R_des[:, 2])
            )
            if np.linalg.norm(ep) < 1e-5 and np.linalg.norm(er) < 1e-4:
                break
            mujoco.mj_jacSite(self.model, self.ik_data, self._jacp, self._jacr, sid)
            J = np.vstack([self._jacp[:, v_adrs], self._jacr[:, v_adrs]])
            dq = J.T @ np.linalg.solve(J @ J.T + 1e-4 * np.eye(6), np.concatenate([ep, er]))
            q += np.clip(dq, -0.25, 0.25)

        self.q_last[arm] = q
        return q

    def log(self, tag, text):
        self.logs.append((self.data.time, tag, text))
        print(f"[{self.data.time:5.1f}s][{tag}] {text}", flush=True)

    def set_shot(self, lookat, distance, azimuth, elevation):
        self.cam_goal["lookat"] = np.array(lookat, dtype=np.float64)
        self.cam_goal["distance"] = float(distance)
        self.cam_goal["azimuth"] = float(azimuth)
        self.cam_goal["elevation"] = float(elevation)

    def set_b_tool(self, tool_name):
        self.b_tool = tool_name
        for key, ids in self.surface.tools.items():
            self.model.geom_rgba[ids,3] = float(key==tool_name)
        iron_a = 1.0 if tool_name == "iron" else 0.0
        flux_a = 1.0 if tool_name == "flux" else 0.0
        for gid in self.iron_gids:
            self.model.geom_rgba[gid, 3] = iron_a
        for gid in self.flux_tool_gids:
            gname = mujoco.mj_id2name(self.model, mujoco.mjtObj.mjOBJ_GEOM, gid)
            self.model.geom_rgba[gid, 3] = 0.78 * flux_a if "barrel" in gname else flux_a
        self.model.geom_rgba[self.gid_rack_iron, 3] = 0.0 if tool_name == "iron" else 1.0
        self.model.geom_rgba[self.gid_rack_flux, 3] = 0.0 if tool_name == "flux" else 0.85

    def lock_grip(self, eq_id, chip_body_id, lock=True):
        if not lock:
            self.data.eq_active[eq_id] = 0
            return
        p_tool = self.data.xpos[self.body_tool_a]
        q_tool = self.data.xquat[self.body_tool_a]
        p_chip = self.data.xpos[chip_body_id]
        q_chip = self.data.xquat[chip_body_id]

        q_tool_inv = np.zeros(4)
        mujoco.mju_negQuat(q_tool_inv, q_tool)
        rel_pos = np.zeros(3)
        mujoco.mju_rotVecQuat(rel_pos, p_chip - p_tool, q_tool_inv)
        rel_quat = np.zeros(4)
        mujoco.mju_mulQuat(rel_quat, q_tool_inv, q_chip)

        self.model.eq_data[eq_id, 0:3] = 0.0
        self.model.eq_data[eq_id, 3:6] = rel_pos
        self.model.eq_data[eq_id, 6:10] = rel_quat
        self.data.eq_active[eq_id] = 1

    def _emit_smoke(self, pos):
        s = self.smoke_state[self.smoke_idx]
        self.smoke_idx = (self.smoke_idx + 1) % len(self.smoke_state)
        s["pos"] = np.array([pos[0] + self.rng.uniform(-0.006, 0.006), pos[1] + self.rng.uniform(-0.006, 0.006), pos[2] + 0.006])
        s["vel"] = np.array([self.rng.uniform(-0.018, 0.018), self.rng.uniform(-0.018, 0.018), self.rng.uniform(0.065, 0.11)])
        s["life"] = s["max"] = self.rng.uniform(0.7, 1.15)

    def _delayed_temp(self, idx, delay_s):
        target_t = self.data.time - delay_s
        for item in reversed(self.temp_hist):
            if item[0] <= target_t:
                return item[idx]
        return self.temp_hist[0][idx] if self.temp_hist else 25.0

    def _apply_solder_physics(self):
        self.data.xfrc_applied[:] = 0.0
        chip_disp_mm = 0.0
        contact_mN = 0.0

        if self.old_attached and self.data.eq_active[self.eq_old] == 0:
            pos = self.data.qpos[self.qadr_old : self.qadr_old + 3]
            quat = self.data.qpos[self.qadr_old + 3 : self.qadr_old + 7]
            vel = self.data.qvel[self.vadr_old : self.vadr_old + 3]
            ang_vel = self.data.qvel[self.vadr_old + 3 : self.vadr_old + 6]
            yaw = 2.0 * math.atan2(quat[3], quat[0])

            if self.molten:
                k_xy, c_xy = 32.0, 1.85
                fx = -k_xy * pos[0] - c_xy * vel[0]
                fy = -k_xy * pos[1] - c_xy * vel[1]
                # Molten solder supports the package above the mask. A partial
                # gravity cancellation alone would leave a dry contact whose
                # static friction arrests even a tiny capillary return.
                fz = self.model.body_mass[self.body_old]*9.81 + 420.*(.00612-pos[2])-8.6*vel[2]
                tz = -0.18 * yaw - 0.004 * ang_vel[2]
            else:
                k_xy, c_xy = 1600.0, 24.0
                fx = -k_xy * pos[0] - c_xy * vel[0]
                fy = -k_xy * pos[1] - c_xy * vel[1]
                fz = 0.0
                tz = -1.2 * yaw - 0.03 * ang_vel[2]

            self.data.xfrc_applied[self.body_old] = [fx, fy, fz, 0.0, 0.0, tz]
            chip_disp_mm = pos[0] * MM_PER_UNIT
            touch_f = float(self.data.sensordata[0] + self.data.sensordata[1])
            if self.rebound_active:
                contact_mN = touch_f*1000.

        if self.new_on_board and self.data.eq_active[self.eq_new] == 0:
            pos = self.data.qpos[self.qadr_new : self.qadr_new + 3]
            quat = self.data.qpos[self.qadr_new + 3 : self.qadr_new + 7]
            vel = self.data.qvel[self.vadr_new : self.vadr_new + 3]
            ang_vel = self.data.qvel[self.vadr_new + 3 : self.vadr_new + 6]
            yaw = 2.0 * math.atan2(quat[3], quat[0])

            if self.molten:
                eq_x, eq_y = 0., 0.
                k_xy, c_xy = 42.0, 1.25
                fx = -k_xy * (pos[0] - eq_x) - c_xy * vel[0]
                fy = -k_xy * (pos[1] - eq_y) - c_xy * vel[1]
                fz = 0.045 * 9.81 * 0.995
                tz = -0.16 * yaw - 0.008 * ang_vel[2]
                self.data.xfrc_applied[self.body_new] = [fx, fy, fz, 0.0, 0.0, tz]
            chip_disp_mm = math.hypot(pos[0], pos[1]) * MM_PER_UNIT

        self.active_chip_disp_mm = chip_disp_mm
        self.contact_force_mN = contact_mN

        # 实时写入 MuJoCo 原生传感器数组，使官方桌面窗口 Sensor 面板能直接观测波形
        self.data.sensordata[self.sens_adr_tmax] = self.T_max / 100.0
        self.data.sensordata[self.sens_adr_pmin] = self.pad_min / 100.0
        self.data.sensordata[self.sens_adr_disp] = self.active_chip_disp_mm
        self.data.sensordata[self.sens_adr_force] = self.contact_force_mN / 1000.0

    def step_once(self):
        t = self.data.time

        if self.c_orbit is not None:
            self.c_orbit["t"] += self.dt
            ang = self.c_orbit["t"] * self.c_orbit["w"]
            c = self.c_orbit["c"]
            r = self.c_orbit["r"]
            self.arm_cmd["c"] = np.array([c[0] + r * math.cos(ang), c[1] + r * math.sin(ang), c[2]])

        # 每 2 步更新一次 6-DOF 雅可比逆运动学目标给 UR5e 伺服执行器
        step_n = int(round(t / self.dt))
        if step_n % 2 == 0:
            for index,arm in enumerate(("a", "b", "c")):
                target = (*self.arm_cmd[arm], self.arm_yaw[arm])
                if self.last_target.get(arm) == target:
                    self.data.ctrl[self.act_ids[arm]] = self.q_last[arm]
                    continue
                q_old = self.q_last[arm]
                q_des = self.solve_ur5e_ik(arm, target[:3], target[3], max_iter=5)
                self.last_target[arm] = target
                vref = (q_des-q_old)/(2*self.dt)
                self.data.ctrl[self.act_ids[arm]] = q_des + self.velocity_gain[index]*vref
        # Gravity and velocity feed-forward counteract droop and phase lag of the joint PD loops.
        self.data.qfrc_applied[self.dofs] = self.data.qfrc_bias[self.dofs]
        self.data.ctrl[self.act_grip_l] = self.grip_cmd
        self.data.ctrl[self.act_grip_r] = self.grip_cmd

        self._apply_solder_physics()
        mujoco.mj_step(self.model, self.data)
        if self.data.time <= t:
            raise RuntimeError(f"MuJoCo 状态发生重置 t={t}")

        if step_n % 2 == 0:
            ht = self.dt * 2.0
            period = 0.005 if self.mode == "edge" else 0.30
            if t - self.ctrl_last_t >= period:
                self.ctrl_last_t = t
                self.ctrl_lat = (0.0035 + self.rng.random() * 0.0012) if self.mode == "edge" else (0.24 + self.rng.random() * 0.18)
                m_T = self._delayed_temp(1, self.ctrl_lat)
                p_T = self._delayed_temp(2, self.ctrl_lat)
                self.ctrl_u = float(np.clip(min((238.0 - p_T) / 9.0, (self.T_set - m_T) / 7.5), 0.0, 1.0))

            self.gun_u = self.ctrl_u if self.gun_on else 0.0
            c_pos = self.data.site_xpos[self.site_tip["c"]]
            b_pos = self.data.site_xpos[self.site_tip["b"]]
            self.thermal.step(ht, c_pos, self.gun_u, self.gun_Tair, b_pos, self.b_tool == "iron", self.fan_on)

            self.T_max = self.thermal.chip_max()
            for i, (px, py, _, _) in enumerate(self.pads):
                self.pad_temps[i] = self.thermal.sample(px, py)
            self.pad_min = float(self.pad_temps.min())
            pad_avg = float(self.pad_temps.mean())

            if pad_avg >= 217.0:
                self.molten = True
            elif pad_avg < 195.0:
                self.molten = False

            if self.old_attached or self.new_on_board:
                self.peak_T = max(self.peak_T, self.T_max)
                if self.T_max > 260.0:
                    self.overheat = True
                    if not self._overheat_logged:
                        self._overheat_logged = True
                        self.log("告警", f"芯片温度 {self.T_max:.1f}°C 超过 260°C 红线！云端 RTT 过大导致撤枪滞后")
                elif self.T_max < 248.0:
                    self._overheat_logged = False

            self.temp_hist.append((t, self.T_max, self.pad_min))

            glow_a = float(np.clip((self.T_max - 95.0) / 210.0, 0.0, 0.46))
            self.model.geom_rgba[self.gid_heat_glow, 3] = .65*glow_a if self.gun_on else 0.
            self.model.geom_rgba[self.gid_jet1, 3] = 0.34 * self.gun_u if self.gun_on else 0.0
            self.model.geom_rgba[self.gid_jet2, 3] = 0.20 * self.gun_u if self.gun_on else 0.0

            if self.b_tool == "iron" and b_pos[2] < 0.015:
                for i, (px, py, _, _) in enumerate(self.pads):
                    if math.hypot(b_pos[0] - px, b_pos[1] - py) < 0.014 and self.pad_temps[i] > 195.0:
                        self.pad_h[i] += (0.0009 - self.pad_h[i]) * min(1.0, ht * 14.0)
                        gid = self.solder_gids[i]
                        self.model.geom_size[gid, 2] = self.pad_h[i]
                        self.model.geom_rgba[gid] = [0.88, 0.91, 0.95, float(not self.surface.levelled[i])]
                        if self.rng.random() < ht * 9.0:
                            self._emit_smoke(b_pos)

            if self.b_tool == 'iron' and self.step_idx == 5:
                self.surface.reveal_pad(b_pos)
            self.surface.tick(b_pos, ht)

            if self.dispensing_flux and self.b_tool == "flux" and self.old_attached and self.step_idx == 9:
                for i, (px, py, _, _) in enumerate(self.pads):
                    if math.hypot(b_pos[0] - px, b_pos[1] - py) < 0.013:
                        self.flux_amt[i] = 1.0
                        self.model.geom_rgba[self.flux_gids[i], 3] = 0.76

            for i in range(40):
                if self.flux_amt[i] > 0.15 and self.pad_temps[i] > 155.0:
                    self.flux_amt[i] = max(0.15, self.flux_amt[i] - ht * 0.16)
                    self.model.geom_rgba[self.flux_gids[i], 3] = 0.72 * self.flux_amt[i]
                    if self.rng.random() < ht * 0.45:
                        px, py, _, _ = self.pads[i]
                        self._emit_smoke((px, py, 0.005))

            for idx, s in enumerate(self.smoke_state):
                mid = self.smoke_mocap_ids[idx]
                gid = self.smoke_gids[idx]
                if s["life"] > 0.0:
                    s["life"] -= ht
                    s["pos"] = s["pos"] + s["vel"] * ht
                    self.data.mocap_pos[mid] = s["pos"]
                    k = max(0.0, s["life"] / s["max"])
                    self.model.geom_size[gid, 0] = 0.006 + 0.010 * (1.0 - k)
                    self.model.geom_rgba[gid, 3] = 0.28 * k
                else:
                    self.model.geom_rgba[gid, 3] = 0.0

        if step_n % 10 == 0:
            self.chart_temp.append((t, self.T_max, self.pad_min, self.gun_u))
            self.chart_force.append((t, self.active_chip_disp_mm, self.contact_force_mN))

        if self.data.time >= self._next_render_t:
            dt_cam = 1.0 / self.fps
            k = 1.0 - math.exp(-dt_cam * 2.4)
            self.cam_cur["lookat"] += (self.cam_goal["lookat"] - self.cam_cur["lookat"]) * k
            for key in ("distance", "azimuth", "elevation"):
                self.cam_cur[key] += (self.cam_goal[key] - self.cam_cur[key]) * k
            if self.on_frame_cb is not None:
                self.on_frame_cb(self)
            self._next_render_t += dt_cam

    def wait(self, duration_s):
        t_end = self.data.time + duration_s
        while self.data.time < t_end:
            self.step_once()

    def wait_until(self, predicate, timeout=25.0):
        t_end = self.data.time + timeout
        while self.data.time < t_end and not predicate():
            self.step_once()

    def move_arm(self, arm, target_xyz, duration=0.8, yaw=None):
        p0 = self.arm_cmd[arm].copy()
        p1 = np.array(target_xyz, dtype=np.float64)
        y0 = self.arm_yaw[arm]
        y1 = y0 if yaw is None else float(yaw)
        t0 = self.data.time
        dur = max(0.12, float(duration))
        while self.data.time - t0 < dur:
            k = ease_in_out((self.data.time - t0) / dur)
            self.arm_cmd[arm] = p0 + (p1 - p0) * k
            self.arm_yaw[arm] = y0 + (y1 - y0) * k
            self.step_once()
        self.arm_cmd[arm] = p1
        self.arm_yaw[arm] = y1

    def travel_arm(self, arm, target_xyz, safe_z=0.16, speed=0.45, yaw=None):
        p0 = self.arm_cmd[arm].copy()
        p1 = np.array(target_xyz, dtype=np.float64)
        sz = max(safe_z, p0[2], p1[2])
        if p0[2] < sz - 0.005:
            self.move_arm(arm, [p0[0], p0[1], sz], duration=max(0.28, abs(sz - p0[2]) / speed))
        xy_dist = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        if xy_dist > 0.003:
            self.move_arm(arm, [p1[0], p1[1], sz], duration=max(0.42, xy_dist / speed), yaw=yaw)
        if abs(p1[2] - sz) > 0.004:
            self.move_arm(arm, p1, duration=max(0.32, abs(sz - p1[2]) / (speed * 0.75)), yaw=yaw)

    def set_gripper(self, width, duration=0.25):
        g0 = self.grip_cmd
        g1 = float(width)
        t0 = self.data.time
        while self.data.time - t0 < duration:
            k = ease_in_out((self.data.time - t0) / duration)
            self.grip_cmd = g0 + (g1 - g0) * k
            self.step_once()
        self.grip_cmd = g1

    def expose_rough_pads(self):
        # What remains after desoldering is represented by the wipeable film.
        self.flux_amt[:] = 0.
        self.model.geom_rgba[self.flux_gids,3] = 0.
        self.surface.expose()
        rnd = random.Random(23)
        for i, gid in enumerate(self.solder_gids):
            h = rnd.uniform(0.0028, 0.0058)
            self.pad_h[i] = h
            self.model.geom_size[gid, 2] = h
            self.model.geom_rgba[gid] = [0.60, 0.63, 0.67, 1.0]

    def orient_new_part(self):
        """Default tray already presents the part at the target orientation."""
        return 0.

    def pose_error(self):
        r = self.data.xmat[self.body_new].reshape(3,3)
        yaw = math.atan2(r[1,0],r[0,0])
        return self.data.xpos[self.body_new,:2].copy(),yaw

    def place_aligned(self, correction):
        # The geometric margins of the enlarged model are .0020-.0013
        # transversely and .0075-.0040 along a pad. Centre + rotational
        # error is bounded at the furthest corner of all 40 lead feet.
        self.surface.mark("place")
        self.travel_arm("a",[0.,0.,.024],safe_z=.16,speed=.36,yaw=correction)
        self.wait(.45)
        self.surface.mark("register")
        for _ in range(3):
            xy,angle = self.pose_error()
            if np.linalg.norm(xy)+.065*abs(angle)<.00003: break
            dest=self.arm_cmd["a"].copy()
            dest[:2]-=xy
            self.move_arm("a",dest,.28,yaw=self.arm_yaw["a"]-angle)
            self.wait(.33)
        self.wait(1.05)
        self.require_alignment()
        self.surface.mark("lower")
        target=self.arm_cmd["a"].copy()
        target[2]=.00738
        self.move_arm("a",target,duration=1.50)
        self.wait(.42)
        self.require_alignment()
        self.lock_grip(self.eq_new,self.body_new,False)
        self.new_on_board=True
        self.surface.mark("seated")
        self.set_gripper(.052,duration=.44)
        self.wait(.38)
        self.require_alignment()
        self.move_arm("a",[*target[:2],.11],duration=.8)
        self.travel_arm("a",self.homes["a"],safe_z=.17,speed=.55)
        self.wait(.90)
        self.require_alignment()

    def require_alignment(self):
        xy,angle=self.pose_error()
        bound=float(np.linalg.norm(xy)+.065*abs(angle))
        self.log("对位", f"中心差 {np.linalg.norm(xy)*MM_PER_UNIT*1000:.2f} µm，角度差 {math.degrees(angle):.3f}°，引脚误差上界 {bound:.7f}")
        if bound>.00023:
            raise RuntimeError("对位误差过大，禁止进入下一步")

    def run_pipeline(self):
        self.rebound_pushing = False

        # Step 1: 云端 VLM 诊断
        self.step_idx = 0
        self.caption = "Step 1/11 · 云端 VLM 识别故障芯片 U3 · 下发返修 SOP 至边缘节点"
        self.set_shot([0.0, 0.02, 0.06], 1.22, 90.0, -31.0)
        self.log("端侧", "预设诊断场景：双模相机与边缘节点定位返修区域")
        self.wait(1.7)
        self.log("云端", "预设目标 U3 (QFP-40)，模型耐温上限 260°C / 熔点 217°C")
        self.wait(1.9)
        if self.mode == "edge":
            self.log("边缘", "执行 11 步返修流程，250 Hz 更新热场与关节目标")
        else:
            self.log("告警", "【纯云端对比模式】视频流全量上云，控制回路 RTT 240~420 ms")
        self.wait(0.6)

        edge_scans = [
            ([0.050, -0.036, 0.004], [0.050, 0.036, 0.004]),
            ([0.036, 0.050, 0.004], [-0.036, 0.050, 0.004]),
            ([-0.050, 0.036, 0.004], [-0.050, -0.036, 0.004]),
            ([-0.036, -0.050, 0.004], [0.036, -0.050, 0.004]),
        ]
        # Step 2: UR5e-B 打上焊油
        self.step_idx = 9
        self.caption = "Step 2/11 · 拆焊前沿旧芯片的四排引脚涂焊油"
        self.set_shot([0.18, -0.08, 0.04], 0.84, 65.0, -30.0)
        self.travel_arm("b", [0.408, -0.18, 0.045], safe_z=0.16, speed=0.56)
        self.set_b_tool("none")
        self.move_arm("b", [0.472, -0.18, 0.045], duration=0.32)
        self.set_b_tool("flux")
        self.log("端侧", "UR5e-B 换刀架自动切换：烙铁 → 拆焊用焊油针筒")

        self.set_shot([0.02, -0.01, 0.02], 0.58, 62.0, -26.0)
        for s_i, (p_start, p_end) in enumerate(edge_scans):
            fs = [p_start[0], p_start[1], 0.007]
            fe = [p_end[0], p_end[1], 0.007]
            if s_i == 0:
                self.travel_arm("b", [fs[0], fs[1], 0.038], safe_z=0.16, speed=0.54)
            else:
                self.move_arm("b", [fs[0], fs[1], 0.022], duration=0.24)
            self.move_arm("b", fs, duration=0.20)
            self.dispensing_flux = True
            self.move_arm("b", fe, duration=0.58)
            self.dispensing_flux = False
            self.move_arm("b", [fe[0], fe[1], 0.022], duration=0.18)
        self.log("边缘", f"已涂覆助焊剂的焊盘 {np.count_nonzero(self.flux_amt)}/40")
        self.travel_arm("b", self.homes["b"], safe_z=0.17, speed=0.58)

        self.set_b_tool("iron")
        if np.count_nonzero(self.flux_amt)!=40:
            raise RuntimeError("拆焊前涂覆未完成")

        # Step 3: UR5e-C 热风枪吹焊
        self.step_idx = 1
        self.caption = "Step 3/11 · UR5e-C 热风枪螺旋吹焊 · 红外热场闭环控温"
        self.set_shot([0.0, 0.02, 0.03], 0.76, 62.0, -28.0)
        self.travel_arm("c", [0.016, 0.0, 0.062], safe_z=0.20, speed=0.48)
        self.gun_on = True
        self.T_set = 248.0
        self.c_orbit = {"c": np.array([0.0, 0.0, 0.062]), "r": 0.016, "w": 3.2, "t": 0.0}
        self.log("端侧", "UR5e-C 热风枪开启 (风温 465°C，螺旋轨迹均匀加热 U3)")

        # Step 4: 识别熔点
        self.step_idx = 2
        self.caption = "Step 4/11 · 红外热成像实时监测 40 焊点 · 识别 SAC305 熔点 (217°C)"
        detect_delay = 0.006 if self.mode == "edge" else 0.35
        self.wait_until(lambda: self._delayed_temp(2, detect_delay) >= 217.0)
        if self._delayed_temp(2, detect_delay)<217.0:
            raise RuntimeError("未达到回流阈值")
        self.log("边缘", f"红外相机识别到熔点：40/40 焊点液化 (最低 {self.pad_min:.1f}°C ≥ 217°C)")
        self.caption = f"√ 摄像头识别到熔点 ({self.pad_min:.1f}°C >= 217°C) · 焊锡进入液态"
        self.wait(0.65)

        # Step 5: UR5e-A 镊子轻触回弹
        self.step_idx = 3
        self.caption = "Step 5/11 · UR5e-A 镊子轻触旧片，检测微小位移后立即退开"
        self.c_orbit = None
        self.move_arm("c", [0.026, 0.034, 0.074], duration=0.42)
        self.set_shot([-0.01, -0.01, 0.02], 0.52, 116.0, -25.0)
        self.set_gripper(0.0005, duration=0.20)
        self.travel_arm("a", [-0.052, 0.0, 0.011], safe_z=0.15, speed=0.50, yaw=0.0)

        self.move_arm("a", [-0.0460, 0., 0.011], duration=0.28)
        self.wait(.10)
        self.rebound_active = True
        self.rebound_pushing = True
        # Approach the left face tangentially at low speed. End the
        # approach on measured chip motion and withdraw immediately.
        origin = self.data.qpos[self.qadr_old]
        self.probe_start = self.data.time
        for _ in range(420):
            self.arm_cmd["a"][0] = min(-.04412, self.arm_cmd["a"][0]+.0026*self.dt)
            self.step_once()
            if self.data.qpos[self.qadr_old]-origin >= .00012:
                break
        self.probe_release = self.data.time
        self.rebound_pushing = False
        self.log("端侧",f"探测到轻微位移，撤回镊子，横移 {self.active_chip_disp_mm*1000:.1f} µm（模型尺度）")
        self.move_arm("a", [-.0465, 0., .011], duration=.22)
        self.wait(.42)
        self.move_arm("a", [-.058, 0., .032], duration=.32)
        self.rebound_active = False
        self.log("边缘", "回弹观察结束，进入夹取阶段")

        # Step 6: 拆下旧芯片
        self.step_idx = 4
        self.caption = "Step 6/11 · UR5e-A 张开镊子夹持旧芯片 · 拆焊移入废料回收盒"
        self.set_shot([-0.14, -0.04, 0.04], 0.86, 112.0, -30.0)
        self.set_gripper(0.052, duration=0.25)
        self.move_arm("a", [0.0, 0.0, 0.036], duration=0.35, yaw=0.0)
        self.move_arm("a", [0.0, 0.0, 0.007], duration=0.32, yaw=0.0)
        self.set_gripper(0.0365, duration=0.28)
        self.old_attached = False
        self.lock_grip(self.eq_old, self.body_old, True)
        self.log("端侧", "UR5e-A 镊子夹持约束已启用，垂直提离旧芯片 U3")

        self.move_arm("a", [0.0, 0.0, 0.11], duration=0.42)
        self.expose_rough_pads()
        self.gun_on = False
        self.move_arm("c", self.homes["c"], duration=0.55)
        self.travel_arm("a", [-0.44, -0.17, 0.085], safe_z=0.16, speed=0.52)
        self.lock_grip(self.eq_old, self.body_old, False)
        self.set_gripper(0.052, duration=0.22)
        self.log("边缘", "旧芯片已释放，进入焊盘残锡整平阶段")
        self.wait(0.35)
        self.travel_arm("a", self.homes["a"], safe_z=0.17, speed=0.55)

        # Step 7: UR5e-B 烙铁推平焊盘
        self.step_idx = 5
        self.caption = "Step 7/11 · UR5e-B 360°C 恒温烙铁四边拖焊 · 推平 PCB 焊盘残锡"
        self.set_shot([0.04, 0.0, 0.02], 0.62, 58.0, -27.0)
        self.log("端侧", "UR5e-B 恒温烙铁 (360°C) 进场，依次拖平 U3 四边 40 个焊盘")
        for s_i, (p_start, p_end) in enumerate(edge_scans):
            if s_i == 0:
                self.travel_arm("b", [p_start[0], p_start[1], 0.035], safe_z=0.16, speed=0.52)
            else:
                self.move_arm("b", [p_start[0], p_start[1], 0.025], duration=0.28)
            self.move_arm("b", p_start, duration=0.22)
            self.move_arm("b", p_end, duration=0.72)
            self.move_arm("b", [p_end[0], p_end[1], 0.025], duration=0.20)
        self.log("边缘", "整平扫描结束")
        self.travel_arm("b", self.homes["b"], safe_z=0.17, speed=0.55)

        self.surface.wipe()
        self.surface.dispense()

        # Step 10: UR5e-A 夹取新芯片贴装
        self.step_idx = 8
        self.caption = "Step 10/11 · UR5e-A 从供料盘夹取新芯片 · 视觉引导贴装至 U3 焊盘"
        self.set_shot([-0.16, 0.05, 0.04], 0.88, 108.0, -30.0)
        self.set_gripper(0.052, duration=0.15)
        self.travel_arm("a", [-0.44, 0.17, 0.007], safe_z=0.16, speed=0.52, yaw=0.0)
        self.set_gripper(0.0365, duration=0.28)
        self.lock_grip(self.eq_new, self.body_new, True)
        self.log("端侧", "UR5e-A 从蓝色供料盘夹取良品 TPS6540 芯片")

        self.move_arm("a", [-0.44, 0.17, 0.12], duration=0.38)
        correction = self.orient_new_part()
        self.set_shot([-0.02, 0.0, 0.02], 0.62, 112.0, -27.0)
        self.place_aligned(correction)

        # Step 11: UR5e-C 贴装后直接回流
        self.step_idx = 10
        self.surface.mark("reflow")
        self.reflow_start=self.data.time
        self.caption = "Step 11/11 · UR5e-C 热风回流吹焊 · 引脚已对准，观察锡膏回流"
        self.set_shot([0.0, 0.01, 0.025], 0.66, 74.0, -27.0)
        self.travel_arm("c", [0.016, 0.0, 0.062], safe_z=0.20, speed=0.52)
        self.gun_on = True
        self.T_set = 246.0
        self.c_orbit = {"c": np.array([0.0, 0.0, 0.062]), "r": 0.016, "w": 3.4, "t": 0.0}
        self.log("端侧", "UR5e-C 热风回流开启，跟踪焊盘温度")

        self.wait_until(lambda: self._delayed_temp(2, detect_delay) >= 217.0)
        if self._delayed_temp(2, detect_delay)<217.0:
            raise RuntimeError("未达到回流阈值")
        self.log("边缘", f"回流焊点熔融 ({self.pad_min:.1f}°C ≥ 217°C)，继续观察引脚位置")
        self.set_shot([0.0, 0.0, 0.015], 0.46, 86.0, -25.0)
        self.wait(1.85)

        pos_new = self.data.qpos[self.qadr_new : self.qadr_new + 3]
        quat_new = self.data.qpos[self.qadr_new + 3 : self.qadr_new + 7]
        final_um = math.hypot(pos_new[0], pos_new[1]) * MM_PER_UNIT * 1000.0
        final_deg = abs(math.degrees(2.0 * math.atan2(quat_new[3], quat_new[0])))

        self.gun_on = False
        self.c_orbit = None
        self.fan_on = True
        self.travel_arm("c", self.homes["c"], safe_z=0.20, speed=0.56)
        self.set_shot([0.0, 0.02, 0.06], 1.18, 90.0, -31.0)
        self.caption = f"回流后冷却 · 模型位置残差 {final_um:.0f} um / {final_deg:.2f}°"
        self.log("完成", f"仿真收尾（未执行 AOI）：峰值温度 {self.peak_T:.1f}°C，对位残差 {final_um:.0f} µm")
        self.wait(3.0)
        self.fan_on = False


class VideoComposer:
    def __init__(self, sim: EdgeSolderSim, out_path: str, width=1920, height=1080, fps=30):
        self.sim = sim
        self.out_path = out_path
        self.W = width
        self.H = height
        self.fps = fps

        self.main_w, self.main_h = 1350, 946
        self.sub_w, self.sub_h = 538, 258
        self.ren_main = mujoco.Renderer(sim.model, self.main_h, self.main_w)
        self.ren_sub = mujoco.Renderer(sim.model, self.sub_h, self.sub_w)

        self.mjv_cam = mujoco.MjvCamera()
        mujoco.mjv_defaultCamera(self.mjv_cam)
        self.vopt = mujoco.MjvOption()
        self.vopt.flags[mujoco.mjtVisFlag.mjVIS_CONTACTPOINT] = True
        self.vopt.flags[mujoco.mjtVisFlag.mjVIS_CONTACTFORCE] = True
        self.vopt.flags[mujoco.mjtVisFlag.mjVIS_PERTFORCE] = True
        self.vopt.frame = mujoco.mjtFrame.mjFRAME_SITE

        self.f_title = load_cn_font(22, bold=True)
        self.f_cap = load_cn_font(20, bold=True)
        self.f_h3 = load_cn_font(15, bold=True)
        self.f_body = load_cn_font(14, bold=False)
        self.f_sm = load_cn_font(12, bold=False)
        self.f_xs = load_cn_font(11, bold=False)

        self.proc = subprocess.Popen(
            [
                "ffmpeg", "-y",
                "-loglevel", "error",
                "-f", "rawvideo",
                "-vcodec", "rawvideo",
                "-pix_fmt", "rgb24",
                "-s", f"{width}x{height}",
                "-r", str(fps),
                "-i", "-",
                "-c:v", "libx264",
                "-pix_fmt", "yuv420p",
                "-preset", "fast",
                "-crf", "20",
                out_path,
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.frame_count = 0

    def _render_ir_panel(self):
        self.ren_sub.update_scene(self.sim.data, camera="cam_overhead")
        rgb = self.ren_sub.render().astype(np.float32)

        T_norm = np.clip((self.sim.thermal.T[::-1, :] - 22.0) / 265.0 * 255.0, 0, 255).astype(np.uint8)
        ir_small = IRONBOW[T_norm]
        ir_img = np.array(Image.fromarray(ir_small).resize((self.sub_w, self.sub_h), Image.BILINEAR), dtype=np.float32)

        gray = rgb.mean(axis=2, keepdims=True)
        blended = np.clip(0.30 * np.repeat(gray, 3, axis=2) + 0.78 * ir_img, 0, 255).astype(np.uint8)
        pil_ir = Image.fromarray(blended)
        dr = ImageDraw.Draw(pil_ir)

        cx, cy = self.sub_w // 2, self.sub_h // 2 + 6
        scale_px = self.sub_h / 0.255
        melt_cnt = int((self.sim.pad_temps >= 217.0).sum())
        for i, (px, py, _, _) in enumerate(self.sim.pads):
            sx = int(cx + px * scale_px)
            sy = int(cy - py * scale_px * 0.86)
            col = (61, 255, 160) if self.sim.pad_temps[i] >= 217.0 else (180, 195, 220)
            dr.rectangle((sx - 2, sy - 2, sx + 2, sy + 2), fill=col)

        for y in range(28, self.sub_h - 28):
            idx = int((1.0 - (y - 28) / (self.sub_h - 56)) * 255)
            c = tuple(int(v) for v in IRONBOW[idx])
            dr.line([(self.sub_w - 16, y), (self.sub_w - 8, y)], fill=c)

        dr.rectangle((0, 0, self.sub_w, 24), fill=(8, 14, 24))
        dr.text((8, 3), f"MAX: {self.sim.T_max:5.1f}°C   PAD-MIN: {self.sim.pad_min:5.1f}°C", fill=(255, 235, 190), font=self.f_sm)
        badge_col = (61, 255, 160) if melt_cnt == 40 else (255, 210, 100)
        dr.text((self.sub_w - 175, 3), f"熔融焊点: {melt_cnt:2d}/40", fill=badge_col, font=self.f_sm)

        chip_present = self.sim.old_attached or self.sim.new_on_board
        if chip_present and self.sim.T_max > 260.0:
            dr.rectangle((90, 32, self.sub_w - 90, 60), fill=(180, 24, 38), outline=(255, 120, 130))
            dr.text((112, 37), f"[!] 芯片超温告警 {self.sim.T_max:.1f}°C > 260°C", fill=(255, 255, 255), font=self.f_h3)
        elif chip_present and melt_cnt == 40:
            dr.rectangle((136, self.sub_h - 28, self.sub_w - 136, self.sub_h - 4), fill=(14, 78, 52), outline=(61, 255, 160))
            dr.text((164, self.sub_h - 25), "√ 视觉确认达熔点 217°C", fill=(61, 255, 160), font=self.f_sm)

        return pil_ir

    def _draw_charts(self, canvas_dr, x0, y0, w, h):
        th = h // 2 - 8
        canvas_dr.rectangle((x0, y0, x0 + w, y0 + th), fill=(10, 17, 28), outline=(38, 66, 92))
        canvas_dr.text((x0 + 8, y0 + 4), "温度闭环曲线 (橙:最高温  青:焊点最低温)", fill=(160, 210, 245), font=self.f_xs)

        def ty(T):
            return int(y0 + th - 8 - np.clip((T - 20.0) / 280.0, 0.0, 1.0) * (th - 28))

        for T_ref, col, lbl in [(217.0, (255, 210, 90), "217°C熔点"), (260.0, (255, 78, 94), "260°C红线")]:
            yy = ty(T_ref)
            for xx in range(x0 + 6, x0 + w - 6, 10):
                canvas_dr.line([(xx, yy), (xx + 5, yy)], fill=col, width=1)
            canvas_dr.text((x0 + w - 68, yy - 13), lbl, fill=col, font=self.f_xs)

        if len(self.sim.chart_temp) >= 2:
            t_now = self.sim.data.time
            span = 22.0
            pts_max, pts_min = [], []
            for tt, tmax, pmin, _ in self.sim.chart_temp:
                if t_now - tt <= span:
                    xx = int(x0 + w - 8 - (t_now - tt) / span * (w - 16))
                    pts_max.append((xx, ty(tmax)))
                    pts_min.append((xx, ty(pmin)))
            if len(pts_min) >= 2:
                canvas_dr.line(pts_min, fill=(56, 214, 255), width=2)
                canvas_dr.line(pts_max, fill=(255, 132, 62), width=2)

        fy0 = y0 + th + 10
        fh = h - th - 10
        canvas_dr.rectangle((x0, fy0, x0 + w, fy0 + fh), fill=(10, 17, 28), outline=(38, 66, 92))
        canvas_dr.text((x0 + 8, fy0 + 4), "芯片位移 Δx (mm, 青) & 镊子接触微力 (mN, 黄)", fill=(160, 210, 245), font=self.f_xs)
        mid_y = fy0 + int(fh * 0.64)
        canvas_dr.line([(x0 + 6, mid_y), (x0 + w - 6, mid_y)], fill=(35, 52, 72), width=1)

        if len(self.sim.chart_force) >= 2:
            t_now = self.sim.data.time
            span_f = 8.0
            pts_d, pts_f = [], []
            for tt, d_mm, f_mn in self.sim.chart_force:
                if t_now - tt <= span_f:
                    xx = int(x0 + w - 8 - (t_now - tt) / span_f * (w - 16))
                    yd = int(np.clip(mid_y - d_mm * 34.0, fy0 + 20, fy0 + fh - 6))
                    yf = int(np.clip(mid_y - f_mn * 0.30, fy0 + 20, fy0 + fh - 6))
                    pts_d.append((xx, yd))
                    pts_f.append((xx, yf))
            if len(pts_d) >= 2:
                canvas_dr.line(pts_d, fill=(56, 214, 255), width=2)
                canvas_dr.line(pts_f, fill=(255, 190, 72), width=2)

    def on_frame(self, sim: EdgeSolderSim):
        self.vopt.frame = (mujoco.mjtFrame.mjFRAME_NONE if sim.step_idx in (6,7)
                           else mujoco.mjtFrame.mjFRAME_SITE)
        sim.model.site_rgba[sim.site_tip["b"],3] = 0 if sim.step_idx in (6,7) else .5
        self.mjv_cam.lookat[:] = sim.cam_cur["lookat"]
        self.mjv_cam.distance = sim.cam_cur["distance"]
        self.mjv_cam.azimuth = sim.cam_cur["azimuth"]
        self.mjv_cam.elevation = sim.cam_cur["elevation"]
        self.ren_main.update_scene(sim.data, camera=self.mjv_cam, scene_option=self.vopt)
        main_img = Image.fromarray(self.ren_main.render())

        self.ren_sub.update_scene(sim.data, camera="cam_macro", scene_option=self.vopt)
        macro_img = Image.fromarray(self.ren_sub.render())

        ir_img = self._render_ir_panel()

        frame = Image.new("RGB", (self.W, self.H), (7, 11, 18))
        dr = ImageDraw.Draw(frame)

        dr.rectangle((0, 0, self.W, 52), fill=(10, 18, 30))
        dr.line([(0, 52), (self.W, 52)], fill=(42, 92, 130), width=1)
        dr.text((18, 12), "EdgeSolder-Pro · 三台 UR5e 具身焊接工作站", fill=(230, 244, 255), font=self.f_title)
        dr.rounded_rectangle((490, 13, 695, 40), radius=12, fill=(22, 56, 84), outline=(56, 214, 255))
        dr.text((504, 17), "MuJoCo 3.3 + UR5e CAD", fill=(90, 224, 255), font=self.f_body)

        is_edge = sim.mode == "edge"
        m_fill = (16, 66, 48) if is_edge else (88, 22, 30)
        m_out = (61, 255, 160) if is_edge else (255, 78, 94)
        m_txt = "云边协同 · 250Hz 边缘闭环" if is_edge else "纯云端直控 · 高时延对比"
        dr.rounded_rectangle((708, 13, 920, 40), radius=12, fill=m_fill, outline=m_out)
        dr.text((724, 17), m_txt, fill=m_out, font=self.f_body)

        stat = (
            f"t={sim.data.time:5.1f}s  |  Contacts(ncon)={sim.data.ncon:2d}  |  "
            f"控制环时延 {sim.ctrl_lat*1000:4.1f} ms  |  峰值温度 {sim.peak_T:5.1f}°C"
        )
        dr.text((1175, 17), stat, fill=(195, 216, 236), font=self.f_body)

        frame.paste(main_img, (12, 58))
        dr.rectangle((12, 58, 12 + self.main_w, 58 + self.main_h), outline=(36, 70, 98), width=1)

        dr.rounded_rectangle((170, 72, 1200, 114), radius=18, fill=(8, 18, 32), outline=(56, 214, 255))
        dr.text((196, 81), sim.caption, fill=(242, 250, 255), font=self.f_cap)

        lx0, ly0, lw, lh = 26, 804, 775, 188
        dr.rounded_rectangle((lx0, ly0, lx0 + lw, ly0 + lh), radius=8, fill=(8, 15, 26), outline=(40, 78, 108))
        dr.text((lx0 + 12, ly0 + 7), "云 - 边 - 端 实时协同决策日志", fill=(86, 214, 255), font=self.f_h3)
        tag_colors = {
            "云端": ((255, 162, 68), (68, 42, 16)),
            "边缘": ((56, 214, 255), (14, 52, 74)),
            "端侧": ((188, 148, 255), (46, 30, 78)),
            "告警": ((255, 86, 100), (82, 18, 26)),
            "完成": ((61, 255, 160), (14, 68, 44)),
        }
        for idx, (ts, tag, msg) in enumerate(sim.logs):
            yy = ly0 + 32 + idx * 22
            fg, bg = tag_colors.get(tag, ((200, 220, 240), (30, 40, 55)))
            dr.text((lx0 + 12, yy), f"{ts:4.1f}s", fill=(120, 145, 170), font=self.f_sm)
            dr.rounded_rectangle((lx0 + 56, yy - 1, lx0 + 98, yy + 17), radius=4, fill=bg, outline=fg)
            dr.text((lx0 + 63, yy), tag, fill=fg, font=self.f_xs)
            dr.text((lx0 + 108, yy), msg[:58], fill=(222, 234, 246), font=self.f_sm)

        rx = 1372
        dr.text((rx, 58), "● 红外热成像眼睛 (IR Thermal Vision + 40 焊点熔点检测)", fill=(86, 214, 255), font=self.f_h3)
        frame.paste(ir_img, (rx, 80))
        dr.rectangle((rx, 80, rx + self.sub_w, 80 + self.sub_h), outline=(42, 82, 114))

        dr.text((rx, 348), "● 侧视微距显微相机 (接触力矢量 / 焊盘平整 / 引脚对位特写)", fill=(86, 214, 255), font=self.f_h3)
        frame.paste(macro_img, (rx, 370))
        dr.rectangle((rx, 370, rx + self.sub_w, 370 + self.sub_h), outline=(42, 82, 114))
        tool_lbl = {"sponge":"耐高温海绵", "paste":"焊锡膏点胶针", "iron": "恒温烙铁 360°C", "flux": "助焊剂点涂针筒", "none": "换刀中"}[sim.b_tool]
        dr.rectangle((rx + 1, 371, rx + self.sub_w - 1, 394), fill=(8, 14, 24))
        dr.text((rx + 8, 374), f"UR5e-B工具: {tool_lbl}   |   焊料状态: {'液态熔融' if sim.molten else '固态'}", fill=(215, 232, 248), font=self.f_sm)

        dr.text((rx, 638), "● 多模态物理传感波形 (温度场 & 镊子触探回弹力/位移)", fill=(86, 214, 255), font=self.f_h3)
        self._draw_charts(dr, rx, 662, self.sub_w, 342)

        by0 = 1016
        sw = (self.W - 24 - 8 * (len(STEPS)-1)) // len(STEPS)
        progress=ORDER.index(sim.step_idx)
        for i, stage in enumerate(ORDER):
            name=STEPS[stage]
            sx = 12 + i * (sw + 8)
            if i < progress:
                fill, out, tc = (14, 54, 40), (61, 255, 160), (110, 255, 185)
            elif i == progress:
                fill, out, tc = (20, 74, 108), (56, 214, 255), (255, 255, 255)
            else:
                fill, out, tc = (16, 24, 36), (40, 56, 74), (125, 146, 168)
            dr.rounded_rectangle((sx, by0, sx + sw, by0 + 48), radius=8, fill=fill, outline=out, width=2 if i == progress else 1)
            dr.text((sx + 16, by0 + 13), name, fill=tc, font=self.f_h3)

        self.proc.stdin.write(frame.tobytes())
        self.frame_count += 1

    def close(self):
        if self.proc and self.proc.stdin:
            self.proc.stdin.close()
            self.proc.wait()
        self.ren_main.close()
        self.ren_sub.close()


def run_interactive_viewer(mode="edge", loop_forever=True):
    """
    启动 MuJoCo 官方原生桌面软件界面 (Simulate GUI):
      - 默认带有左侧完整物理引擎控制栏 (Rendering / Visualization / Sensor / Joint / Control)
      - 默认开启接触点、接触力矢量箭头、表面张力外力矢量箭头与末端 TCP 坐标系显示
      - 支持鼠标自由拖拽视角、滚轮缩放、空格暂停、F2 查看物理帧率/求解器统计、F4 打开原生 Sensor 图表
    """
    import mujoco.viewer

    sim = EdgeSolderSim(mode=mode)
    print("正在打开 MuJoCo 官方原生桌面软件窗口...", flush=True)
    with mujoco.viewer.launch_passive(sim.model, sim.data, show_left_ui=True, show_right_ui=True) as viewer:
        viewer.cam.lookat[:] = [0.0, 0.02, 0.06]
        viewer.cam.distance = 1.24
        viewer.cam.azimuth = 92.0
        viewer.cam.elevation = -30.0

        # 默认激活 MuJoCo 原生工程可视化标识: 接触点 + 接触力矢量 + 外力(表面张力)矢量 + TCP 局部坐标系
        viewer.opt.flags[mujoco.mjtVisFlag.mjVIS_CONTACTPOINT] = True
        viewer.opt.flags[mujoco.mjtVisFlag.mjVIS_CONTACTFORCE] = True
        viewer.opt.flags[mujoco.mjtVisFlag.mjVIS_PERTFORCE] = True
        viewer.opt.frame = mujoco.mjtFrame.mjFRAME_SITE

        while viewer.is_running():
            last_sync = time.perf_counter()

            def sync_cb(s):
                nonlocal last_sync
                if not viewer.is_running():
                    raise KeyboardInterrupt()
                # Reselect the camera only on a shot change so manual orbit remains available.
                shot=(tuple(s.cam_goal["lookat"]),s.cam_goal["distance"],s.cam_goal["azimuth"],s.cam_goal["elevation"])
                if s.step_idx in (6, 7) and getattr(s,"view_phase",None)!=shot:
                    s.view_phase = shot
                    viewer.opt.frame = mujoco.mjtFrame.mjFRAME_NONE
                    s.model.site_rgba[s.site_tip["b"],3] = 0.
                    viewer.cam.lookat[:] = s.cam_goal["lookat"]
                    for k in ("distance","azimuth","elevation"):
                        setattr(viewer.cam,k,s.cam_goal[k])
                if s.step_idx==8 and getattr(s,"view_phase",None):
                    s.view_phase=None
                    viewer.opt.frame = mujoco.mjtFrame.mjFRAME_SITE
                    s.model.site_rgba[s.site_tip["b"],3] = .5
                    viewer.cam.lookat[:] = s.cam_goal["lookat"]
                    viewer.cam.distance=.90
                    viewer.cam.azimuth=105
                    viewer.cam.elevation=-35
                viewer.sync()
                now = time.perf_counter()
                sleep_s = (1.0 / s.fps) - (now - last_sync)
                if sleep_s > 0:
                    time.sleep(sleep_s)
                last_sync = time.perf_counter()

            sim.on_frame_cb = sync_cb
            try:
                sim.run_pipeline()
                if not loop_forever:
                    while viewer.is_running():
                        sim.step_once()
                    break
                # 循环重播以便你随时观察和录屏
                time.sleep(1.5)
                new_sim = EdgeSolderSim(mode=mode)
                # 将重置后的状态拷回当前绑定的 model/data
                sim.model.geom_size[:] = new_sim.model.geom_size[:]
                sim.model.geom_rgba[:] = new_sim.model.geom_rgba[:]
                mujoco.mj_resetData(sim.model,sim.data)
                sim.model.geom_pos[:] = new_sim.model.geom_pos[:]
                sim.model.eq_data[:] = new_sim.model.eq_data[:]
                sim.data.qpos[:] = new_sim.data.qpos[:]
                sim.data.qvel[:] = new_sim.data.qvel[:]
                sim.data.ctrl[:] = new_sim.data.ctrl[:]
                sim.data.eq_active[:] = 0
                sim.data.time = 0.0
                mujoco.mj_forward(sim.model, sim.data)
                sim.thermal = ThermalField2D(n=80, half_span=0.14)
                sim.old_attached = True
                sim.new_on_board = False
                sim.molten = False
                sim.peak_T = 25.0
                sim.T_max = 25.0
                sim.pad_min = 25.0
                sim.ctrl_last_t = -1.0
                sim.ctrl_u = 0.0
                sim.gun_on = False
                sim.c_orbit = None
                sim._overheat_logged = False
                sim._next_render_t = 0.0
                sim.temp_hist.clear()
                sim.q_last = {k: v.copy() for k, v in new_sim.q_last.items()}
                sim.arm_cmd = {k: v.copy() for k, v in sim.homes.items()}
                sim.arm_yaw = {"a": 0.0, "b": 0.0, "c": 0.0}
                sim.rng = new_sim.rng
                sim.smoke_state = new_sim.smoke_state
                sim.smoke_idx = 0
                sim.grip_cmd = new_sim.grip_cmd
                sim.surface = Surface(sim)
                sim.last_target.clear()
                sim.pad_h[:] = .0014
                sim.flux_amt[:] = 0.
                sim.set_b_tool("iron")
            except KeyboardInterrupt:
                break


def main():
    ap = argparse.ArgumentParser(description="EdgeSolder MuJoCo + UR5e 三臂具身焊接物理仿真")
    ap.add_argument("--mode", choices=["edge", "cloud"], default="edge")
    ap.add_argument("--out", default="EdgeSolder_MuJoCo_Demo.mp4")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--viewer", action="store_true", help="打开 MuJoCo 官方原生桌面仿真软件界面")
    args = ap.parse_args()

    if args.viewer:
        run_interactive_viewer(mode=args.mode)
        return

    t_start = time.perf_counter()
    sim = EdgeSolderSim(mode=args.mode)
    sim.fps = args.fps
    out_path = os.path.abspath(args.out)
    composer = VideoComposer(sim, out_path, fps=args.fps)
    sim.on_frame_cb = composer.on_frame
    try:
        sim.run_pipeline()
    finally:
        composer.close()
    cost = time.perf_counter() - t_start
    size_mb = os.path.getsize(out_path) / (1024 * 1024)
    print(f"\n[OK] 视频导出完成: {out_path} ({composer.frame_count} 帧, {composer.frame_count/args.fps:.1f}s, {size_mb:.2f} MB, 耗时 {cost:.1f}s)", flush=True)


if __name__ == "__main__":
    main()
