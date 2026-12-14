# EdgeSolder 原生仿真与视频

## 从 GitHub 下载后运行

仓库不含视频。只需观看交互仿真时，在项目根目录运行 `python mujoco_sim/run_sim.py --viewer`。若只想分析数据，可直接打开 `scratch/rework-v4/` 中的轨迹、测量数据与几何检查结果。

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

仅改镜头时可复用本轮状态，从 `direct_v4.py` 开始。修改运动时长后需更新对应的解说窗口、短片切点、分镜截帧和验证脚本帧数。交互演示使用 `python mujoco_sim/run_sim.py --viewer`。该入口也按新顺序涂焊油、轻触和对位，36 号焊盘的欠量案例由 `episode_v4.py` 加入。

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

## 计算范围

- 三台机械臂由关节伺服与逆运动学驱动，MuJoCo 的物理步长为 0.002 秒。热场和工艺状态每两个物理步更新一次。诊断和云端规划属于预设情景。
- 第 7 步沿板面往返四次。程序用 B 臂实际末端姿态计算矩形海绵覆盖范围，以压缩量和切向行程更新 160 处样本。画面中的焊油残留百分比是样本按初始体积加权的剩余比例。模型不模拟溶剂、海绵的内部孔隙流动或实际板面化学反应。
- 第 8 步先确认已整平，按针头实际位置、高度和阀门状态积分归一化出膏量。各点独立生成银灰色膏体。针头随出膏量增加而上移，随后关阀并抬离。小时标和地图均来自这一轮的仿真状态。每个焊盘计满一次，目标总数 40。
- 芯片与板面采用放大展示尺度。锡膏形状用椭球近似，热传递与熔融后的归正力使用简化模型。片中结果未用实物标定，不能用作设备精度、点膏量或焊接质量证明。

## 在原项目根目录运行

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
