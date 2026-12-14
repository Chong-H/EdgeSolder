# EdgeSolder 原生仿真与视频

## 仿真入口

在项目根目录运行以下命令。各入口均在本机执行，使用仿真时间。仓库保留实验数据和静态图片，视频只在本地生成。

| 目的 | 命令 | 计算范围 |
| --- | --- | --- |
| 观看三臂基础流程 | `python mujoco_sim/run_sim.py --viewer` | 运行 [基础控制器](run_sim.py)，包括拆焊、轻触、清洁、点膏、对位和回流 |
| 复现第 36 号焊盘欠量案例 | `python mujoco_sim/episode_v4.py` | 在基础流程上增加虚拟深度检测、补膏、复检和供料方向校正，重新生成 v4 状态数据 |
| 只计算反馈延迟与中断的影响 | `python mujoco_sim/network_v3.py --data-only` | 重算四组热场对照数据，写入 `scratch/rework-v3/network.json`，不渲染视频 |

执行后两条命令会更新相应的本地数据文件。只查阅已有结果可直接打开 [v4 仿真记录](../scratch/rework-v4/motion.json)、[对位检查](../scratch/rework-v4/placement-check.json)和[反馈对照数据](../scratch/rework-v3/network.json)。

### 三臂返修与检测

- **任务来源**　程序预设 U3 更换任务及执行顺序。界面中的云端诊断、任务下发和红外相机识别描述的是设想中的工作流程。程序直接读取模拟温度与芯片位移，未调用云端大模型或实际传感器。
- **控制周期**　[三臂控制器](run_sim.py) 每 2 ms 推进一次刚体动力学，每 4 ms 更新热场和关节目标。加热功率按单独的周期判断是否更新，调功所用反馈延迟参数为边缘 3.5–4.7 ms、远程 240–420 ms。上述时间均为模型设定。
- **欠量检测**　[v4 入口](episode_v4.py) 复用 [v3 的检测流程](episode_v3.py)。仿真先在第 36 号焊盘提前关阀。检测器根据虚拟深度图和已知焊盘坐标逐一测量 40 个位置的高度，检测时不读取故障编号，在本例中查出一个低于目标高度 80% 的点。程序根据模拟出膏记录决定补膏量，复检全部通过后才继续贴装。
- **验证范围**　[本轮结果](../deliverables/verification/v4.json)显示，第 36 号焊盘首轮出膏量约为目标量的 16.3%，峰值高度约为目标高度的 41.5%。芯片方向直接取自模拟刚体的姿态。[几何检查](../scripts/check-placement-v4.py)验证芯片姿态、移动范围和引脚底面与焊盘的投影重叠情况，焊点质量与电气导通情况仍需实物测试。

## 独立反馈实验

[实验程序](network_v3.py)单独初始化二维热场，使用相同的热源轨迹和停热规则，每 4 ms 读取一次反馈，首次读到温度达到或超过 240°C 就停止加热。三臂返修流程根据温度反馈调节功率，早期[网页版](../README.md#网页版比较口径)又有独立的更新周期和延迟范围，三者的数据应分开解读。

| 设定的反馈条件 | 本地停热时刻 | 远程停热时刻 | 本地峰值温度 | 远程峰值温度 |
| --- | ---: | ---: | ---: | ---: |
| 本地延迟 4 ms，远程延迟 300 ms | 0.652 s | 0.948 s | 240.9°C | 294.6°C |
| 相同延迟，远程反馈在 0.450 至 1.150 s 期间中断 | 0.652 s | 1.152 s | 240.9°C | 322.2°C |

中断期间，本地控制器仍可读取温度，远程控制器保持最后一次功率指令，模型中未设置本地超时关断。该假设影响温度峰值。程序通过读取较早的温度样本或暂停读取来模拟延迟和中断，没有发送数据包或测量真实网络性能。热模型未经设备标定。

## 在本地准备 v4 合成素材

完整合成 v4 需要先在本地还原 v3 幻灯片和网络实验片段。保留仓库随附的 v3 原始仿真状态与静态幻灯片，按以下顺序运行。重新采集 v3 会改变旧版工序时长。

```powershell
python mujoco_sim/direct_v3.py
python mujoco_sim/network_v3.py
python scripts/assemble-v3.py
```

## v4 返修动作与成片复现

在项目根目录运行。使用 Windows Python 3.9、MuJoCo 3.3.7、NumPy、Pillow、FFmpeg、ffprobe 与 Microsoft Yaoyao 中文语音。四张幻灯片和通信实验未修改，合成脚本直接读取 `scratch/rework-v3` 内的 `card1.mp4` 至 `card4.mp4`、`network709.mp4`、`network.json` 以及原始配音时间表。

```powershell
python mujoco_sim/episode_v4.py
python scripts/check-placement-v4.py scratch/rework-v4/motion.npz --report scratch/rework-v4/placement-check.json --details scratch/rework-v4/placement-details.npz
python mujoco_sim/direct_v4.py --proof
python mujoco_sim/direct_v4.py
python scripts/cues-v4.py
python scripts/assemble-v4.py
python scripts/voice-v3.py --version 4 --cues scratch/rework-v4/cues.json --source scratch/rework-v4/master.mp4 --output deliverables/EdgeSolder_云边协同返修_v4.mp4 --rate 2 --work scratch/rework-v4/voice/final
python scripts/standalone-v4.py
python scripts/review-v4.py
python scripts/verify-v4.py
python scripts/package-v4.py
```

仅改镜头时可复用本轮状态，从 `direct_v4.py` 开始。修改运动时长后需更新对应的解说窗口、短片切点、分镜截帧和验证脚本帧数。基础交互演示与欠量实验的区别见[仿真入口](#仿真入口)。

保持原有工序 ID 便于读取旧录像。控制器执行顺序见 `run_sim.py` 的 `ORDER`，勿按 ID 排序。触探轨迹保存在 `measurements.npz` 的 `probe`，前四列依次为模型时间和 x、y、z。画面换算比例为每场景单位 125 mm。几何脚本用刚体四元数变换每个引脚底面四角，计算与相应焊盘的二维交集。

## 历史记录 · v3 技术汇报

共享物理控制器已更新。以下旧命令只说明历史制作过程，直接重新采集会产生新的工序和时长。v3 原状态保留在 `scratch/rework-v3`，旧控制器源文件备份在 `scratch/rework-v4/original`。

用本项目的 Windows Python 3.9、MuJoCo 3.3.7、NumPy、Pillow、FFmpeg、ffprobe，以及 Microsoft Yaoyao 中文语音。项目保留了本次的四张定稿画面、配音时间表和仿真状态。

```powershell
python mujoco_sim/episode_v3.py
python mujoco_sim/direct_v3.py --proof
python mujoco_sim/direct_v3.py
python mujoco_sim/network_v3.py
python scripts/assemble-v3.py
python scripts/voice-v3.py --cues scratch/rework-v3/cues.json --source scratch/rework-v3/master.mp4 --rate 2 --work scratch/rework-v3/voice/final
python scripts/standalone-v3.py
python scripts/verify-v3.py
```

配音和分镜使用本次录制时长。修改运动时长后请同步调整剪辑点与配音。视频输出使用 `scratch/rework-v3/slides` 下的定稿 PNG。仅改 PPT 需要重新导出这些图片。v3 的热点诊断、返修和网络对照是三个独立场景，热场初值互不继承。

## v2 无故障流程

主片采用 1920 × 1080、30 fps，完整版共 3,335 帧。带中文解说和无声两版的视频画面相同。中文解说由 Windows 的 Microsoft Huihui Desktop 合成，同名 SRT 为可选解说字幕。两段单独导出的 MP4 带中文解说，右上角时间沿用整片时间，便于剪辑定位。

| 画面 | 主片时间 | 对应文件 |
| --- | --- | --- |
| 预设诊断、拆片、整平 | 00:00.000–00:26.033 | EdgeSolder_返修全过程_中文解说_v2.mp4 |
| 接触擦拭与清洁对照 | 00:26.033–00:43.900 | 07_耐高温海绵清洁.mp4 |
| 放大点膏、四排焊盘、整板检查 | 00:43.900–01:27.033 | 08_空焊盘逐点挤锡膏.mp4 |
| 贴片、助焊剂、回流、冷却 | 01:27.033–01:51.167 | EdgeSolder_返修全过程_中文解说_v2.mp4 |

### v2 的计算范围

- 三台机械臂由关节伺服与逆运动学驱动，MuJoCo 的物理步长为 0.002 秒。热场和工艺状态每两个物理步更新一次。诊断和云端规划属于预设情景。
- 第 7 步沿板面往返四次。程序用 B 臂在仿真中的末端姿态计算矩形海绵覆盖范围，以压缩量和切向行程更新 160 处样本。画面中的焊油残留百分比是样本按初始体积加权的剩余比例。模型不模拟溶剂、海绵的内部孔隙流动或实际板面化学反应。
- 第 8 步先确认已整平，按仿真中的针头位置、高度和阀门状态积分归一化出膏量。各点独立生成银灰色膏体。针头随出膏量增加而上移，随后关阀并抬离。小时标和地图均来自这一轮的仿真状态。每个焊盘计满一次，目标总数 40。
- 芯片与板面采用放大展示尺度。锡膏形状用椭球近似，热传递与熔融后的归正力使用简化模型。片中结果未用实物标定，不能用作设备精度、点膏量或焊接质量证明。

### v2 的历史运行步骤

已使用 Windows、Python、MuJoCo 3.3.7、NumPy、Pillow、FFmpeg 与 ffprobe 测试视频导出。所选 Python 环境需可直接导入上述 Python 库。运行原生交互窗口可使用 `python mujoco_sim/run_sim.py --viewer`。模型在启动时由 `build_model.py` 生成，机臂使用项目内已有的 UR5e 网格。

```powershell
python mujoco_sim/record.py
python mujoco_sim/film.py --proof
python mujoco_sim/film.py
python scripts/narrate-rework-v2.py --source "deliverables/EdgeSolder_MuJoCo_全过程_v2.mp4"
python scripts/clip-rework-v2.py
python scripts/verify-rework-v2.py
```

录制会写入 `scratch/rework-v2/motion.npz` 与同名 JSON。只改构图或文字时可以直接从第二条命令开始。改变物理流程后需重新录制，并按新时间修改 `scripts/narrate-rework-v2.json` 的解说位置与验证脚本中的帧数。旧的 `run_sim.py --out` 仍输出工程仪表盘布局。
