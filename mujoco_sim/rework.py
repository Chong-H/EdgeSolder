"""Tool geometry and contact-driven state for the two surface preparation passes.
All dimensions follow the enlarged U3 scene. This is a coverage model, not CFD.
"""
import math
import os
import random

import numpy as np
from PIL import Image, ImageDraw

# A rectangular elastomer foot follows the B arm's local -Z axis.
FOOT = (.013, .021)
TIP = .140
SHOTS = (30, 0, 10, 20)
TOOLS = {
    "sponge": [
        ("stem", "cylinder", .061, ".007 .038", ".29 .37 .42"),
        ("shaft", "cylinder", .100, ".0044 .022", ".62 .70 .73"),
        ("collar", "cylinder", .107, ".008 .006", ".025 .43 .53"),
        ("cap", "box", .122, ".011 .019 .0025", ".075 .14 .18"),
        ("lip", "box", .125, ".012 .020 .001", ".06 .47 .53"),
        ("foam", "box", .133, ".013 .021 .007", "1 1 1"),
    ],
    "paste": [
        ("adapter", "cylinder", .031, ".014 .008", ".08 .16 .21"),
        ("rim", "cylinder", .041, ".016 .0025", ".04 .67 .72"),
        ("barrel", "cylinder", .066, ".012 .0235", ".52 .61 .65"),
        ("stroke", "cylinder", .085, ".0124 .002", ".13 .21 .28"),
        ("hub", "cylinder", .096, ".008 .007", ".025 .54 .64"),
        ("luer", "cylinder", .105, ".0056 .006", ".025 .35 .43"),
        ("steel", "cylinder", .114, ".003 .004", ".58 .65 .69"),
        ("needle", "cylinder", .128, ".00125 .0115", ".43 .53 .62"),
        ("outlet", "cylinder", .1395, ".00129 .0005", ".16 .21 .26"),
    ],
}


def tool_xml():
    geoms = []
    for tool, parts in TOOLS.items():
        for name, kind, depth, size, rgb in parts:
            mat = 'material="porous"' if name == 'foam' else ''
            geoms.append(f'<geom name="b_{tool}_{name}" type="{kind}" {mat} pos="0 0 -{depth}" '
                         f'size="{size}" rgba="{rgb} 0" mass="0" contype="0" conaffinity="0"/>')
    return '\n'.join(geoms)


def texture(directory):
    # Six independently pitted faces, with slightly lighter pore rims.
    n = 384
    rng = np.random.default_rng(892)
    v = rng.normal(1, .064, (n*6, n, 1))
    img = Image.fromarray(np.clip(v * [244, 179, 59], 0, 255).astype('uint8'))
    dr = ImageDraw.Draw(img)
    r = random.Random(359)
    for i in range(14500):
        x, y = r.randrange(n), r.randrange(n * 6)
        a = 1 + int(7 * r.random()**3)
        b = max(1, round(a*r.uniform(.65, 1.4)))
        dr.ellipse((x-a,y-b,x+a,y+b+1), (255, 209, 85))
        dr.ellipse((x-a,y-b,x+a,y+b-1), r.choice([(197,118,26),(169,92,16),(222,143,24)]))
        if a > 4:
            dr.ellipse((x-a+1,y-b+1,x+a-1,y), (146,79,14))
    img.save(os.path.join(directory, "sponge.png"))


def residue():
    r = random.Random(81)
    # Old flux smears on the solder mask, either side of the footprint.
    for dx,dy in [(1,0),(0,1),(-1,0),(0,-1)]:
        for j in range(10):
            off = (j - 4.5)*.008
            rad = r.choice([.037, .041, .058, .061]) + r.uniform(-.002, .002)
            x,y = dx*rad-dy*off, dy*rad+dx*off
            for k in range(4):
                size = r.uniform(.0031,.006) if k==0 else r.uniform(.00085,.0034)
                yield (x+r.uniform(-.005,.005), y+r.uniform(-.004,.004),
                       size, size*r.uniform(.53,1.2), .00022 + size*.135, r.random()*math.pi)


def surface_xml(pads):
    out = []
    for i,(x,y,_,a) in enumerate(pads):
        out.append(f'<geom name="paste_{i}" type="ellipsoid" pos="{x} {y} .00085" '
                   f'size=".0046 .00192 .00255" euler="0 0 {a}" rgba=".57 .63 .69 0" '
                   'material="alloy" contype="0" conaffinity="0"/>')
    for i,(x,y,a,b,h,ang) in enumerate(residue()):
        out.append(f'<geom name="oil_{i}" type="ellipsoid" pos="{x} {y} .00038" '
                   f'size="{a} {b} {h}" euler="0 0 {ang}" rgba=".95 .32 .025 0" '
                   'material="rosin" contype="0" conaffinity="0"/>')
    return '\n'.join(out)


class Surface:
    def __init__(self, sim):
        self.sim = sim
        self.m = m = sim.model
        self.tools = {k:[m.geom(f'b_{k}_{p[0]}').id for p in parts] for k,parts in TOOLS.items()}
        self.foam = m.geom('b_sponge_foam').id
        self.drops = np.array([m.geom(f'paste_{i}').id for i in range(40)])
        self.xy = np.array([p[:2] for p in sim.pads])
        self.oil = np.array([m.geom(f'oil_{i}').id for i,_ in enumerate(residue())])
        self.film = np.array(list(residue()))
        self.weights = np.prod(self.film[:,2:5],axis=1)
        self.left = np.ones(len(self.oil))
        self.dose = np.zeros(40)
        self.first_pass = np.ones(40)
        self.levelled = np.zeros(40, dtype=bool)
        self.valve = None
        self.contact = False
        self.extruding = False
        self.row = 0
        self.path = 0
        self.previous = None
        self.errors = []
        self.phase = ''
        self.events = []

    def mark(self, name):
        self.events.append((round(self.sim.data.time,3), name))
        self.phase = name

    def expose(self):
        self.m.geom_rgba[self.oil,3] = .86

    @property
    def clean(self):
        return 1. - np.dot(self.weights, self.left) / self.weights.sum()

    @property
    def done(self):
        return int(np.count_nonzero(self.dose>=.99999))

    def reveal_pad(self, p):
        # Removal of the raised residue along the actual iron trace.
        if p[2] < .006:
            hit = np.sum((self.xy-p[:2])**2,axis=1)<.0058**2
            self.levelled |= hit
            self.m.geom_rgba[np.asarray(self.sim.solder_gids)[self.levelled],3] = 0.

    def tick(self, p, dt):
        s, m = self.sim, self.m
        self.contact = self.extruding = False
        if s.b_tool == 'sponge':
            # Compress the visual foot to the board surface. Removal requires tangential motion.
            compression = float(np.clip(.00075-p[2],0,.003))
            m.geom_size[self.foam,2] = .007 - compression/2
            m.geom_pos[self.foam,2] = -.133 + compression/2
            self.contact = compression > .00015
            if self.previous is not None and self.contact:
                travel = np.linalg.norm(p[:2]-self.previous)
                rot = s.data.xmat[s.tool_body['b']].reshape(3,3)[:2,:2]
                mask = np.all(np.abs((self.film[:,:2]-p[:2]) @ rot) < FOOT, axis=1)
                if mask.any() and travel>1e-10:
                    self.left[mask] *= math.exp(-travel*min(compression/.0015,1)*410)
                    self.left[self.left<.002]=0
                    m.geom_size[self.oil] = self.film[:,2:5] * np.maximum(.001, self.left[:,None]**(1/3))
                    m.geom_rgba[self.oil,3] = .86*np.minimum(self.left*5, 1)
            self.previous = p[:2].copy()
        elif s.b_tool == 'paste' and self.valve is not None:
            i, flow = self.valve
            error = np.linalg.norm(p[:2]-self.xy[i])
            if self.levelled[i] and error <= .00075 and .00084 <= p[2] <= .0038:
                self.extruding = True
                self.errors.append(float(error))
                self.dose[i] = min(1., self.dose[i]+dt*flow)
                u = self.dose[i]
                m.geom_rgba[self.drops[i],3] = 1.
                m.geom_size[self.drops[i]] = [.0046*u**.25,.00192*u**.25,.00255*u**.5]
        elif s.new_on_board and s.molten:
            # A compact reflow approximation; on melting the beads flatten into fillets.
            molten = s.pad_temps >= 217.
            ids = self.drops[molten]
            m.geom_size[ids] += (np.array([.0057,.00186,.0014])-m.geom_size[ids])*dt*5
            m.geom_rgba[ids,:3] = [.72,.77,.8]

    def wipe(self):
        s = self.sim
        s.step_idx = 6
        s.caption = "Step 8/11 · 耐高温海绵擦除残留焊油"
        self.mark('清洁前')
        s.set_b_tool('none')
        s.set_shot([0,0,0],.208,90,-69)
        s.wait(1.55)
        s.set_b_tool('sponge')
        s.travel_arm('b',[-.085,-.052,.024],speed=.46)
        for j, y in enumerate((-.052,-.017,.017,.052)):
            self.path = j+1
            a = .085 if j%2 else -.085
            s.set_shot([0,y*.65,.008],.141 if j==0 else .182, 81 if j==0 else 90, -30 if j==0 else -41)
            self.mark(f'擦拭第{j+1}道')
            if j:
                s.move_arm('b',[a,y,.013],.33)
            s.move_arm('b',[a,y,-.00095],.4)
            s.wait(.12)
            s.move_arm('b',[-a,y,-.00095],2.45 if j==0 else 1.84)
            s.move_arm('b',[-a,y,.013],.33)
        self.mark('清洁后')
        s.move_arm('b',[-.085,.052,.135],.52)
        s.set_shot([0,0,0],.208,90,-69)
        s.travel_arm('b',s.homes['b'],speed=.55)
        s.wait(1.3)
        s.log("边缘",f"海绵接触轨迹覆盖，焊油残留模型去除比例 {self.clean:.1%}，已整平 {self.levelled.sum()}/40")
        if self.clean<.99 or not np.all(self.levelled):
            raise RuntimeError(f'准备工序不完整，未整平焊盘 {np.flatnonzero(~self.levelled)}，清洁率 {self.clean}')

    def dispense(self):
        s = self.sim
        s.step_idx = 7
        s.caption = "Step 9/11 · 点胶针筒向 40 个空焊盘逐点挤出焊锡膏"
        self.mark('对准空焊盘')
        s.set_b_tool('paste')
        s.set_shot([0,-.025,.035],.171,74,-28)
        s.travel_arm('b', [*self.xy[30], .012], speed=.4)
        s.wait(.55)
        for row, first in enumerate(SHOTS):
            self.row = row+1
            self.mark(f'第{row+1}排点膏')
            for j in range(10):
                i = first+j
                x,y = self.xy[i]
                slow = row==0 and j<3
                if j==0 and row>0:
                    s.move_arm('b',[x,y,.012],.43)
                elif j:
                    s.move_arm('b',[x,y,.012],.27 if slow else .16)
                if slow and j==0:
                    s.set_shot([-.0245,-.050,.0047],.029,82,-23)
                    s.wait(.38)
                elif row==0 and j==3:
                    s.set_shot([.009,-.05,.006],.066,76,-32)
                elif row and j==0:
                    s.set_shot(*[
                        ([.05,0,.008],.086,158,-47),
                        ([.0,.05,.006],.079,257,-30),
                        ([-.036,0,.007],.120,16,-50)
                    ][row-1])
                s.move_arm('b',[x,y,.00122],.36 if slow else .174)
                s.wait(.08 if slow else .044)
                duration = .92 if slow else .245
                self.valve = (i, 1./duration)
                deadline = s.data.time + duration + .60
                while self.dose[i] < self.first_pass[i]:
                    if s.data.time>deadline:
                        raise RuntimeError(f'未对准焊盘 {i}: {s.data.site_xpos[s.site_tip["b"]]}, target={x,y}')
                    s.arm_cmd['b'][2] = .00122 + .00218 * math.sqrt(self.dose[i])
                    s.step_once()
                self.valve = None
                s.wait(.085 if slow else .03)
                s.move_arm('b',[x,y,.012],.33 if slow else .155)
            s.wait(.34)
        self.mark('点膏后')
        s.move_arm('b',[x,y,.072],.36)
        s.set_shot([0,0,0],.208,90,-69)
        s.travel_arm('b',s.homes['b'],speed=.56)
        s.wait(1.46)
        s.log('边缘',f'点膏完成 {self.done}/40 个焊盘')


