# EdgeSolder

EdgeSolder 是一个可在单机运行的多臂返修机器人仿真原型，用于研究反馈延迟如何影响控温。仓库提供可执行的 MuJoCo 仿真程序、离线网页版和实验数据。**目前尚未搭建实体返修机器人，也未部署相互通信的云端、边缘和设备节点。**

## 已实现与未实现

| 模块 | 已实现的仿真功能 | 预设条件与尚未实现的功能 |
| --- | --- | --- |
| 故障诊断与任务规划 | [流程控制程序](mujoco_sim/run_sim.py) 按预设顺序执行返修任务 | 程序预设目标芯片 U3 和工序。未实现视觉语言模型（VLM）诊断、基于器件手册的检索增强生成（RAG）或自动编制标准操作规程（SOP） |
| 三臂运动与返修 | [MuJoCo 工作站](mujoco_sim/build_model.py) 模拟三台 UR5e，通过逆运动学和关节控制完成拆片、清洁、点膏和贴装 | 未连接实体机械臂、夹具、焊接工具或工业总线，未验证实机伺服和安全联锁 |
| 热场与轻触反馈 | [控制器](mujoco_sim/run_sim.py) 计算二维温度场并调节加热功率，检测到模拟芯片位移后撤回镊子 | 热像由模型温度生成，回弹采用简化力学模型。未接入红外相机或微力传感器 |
| 锡膏检测与补膏 | [v4 仿真](mujoco_sim/episode_v4.py) 使用[虚拟深度相机](mujoco_sim/episode_v3.py)逐点检查 40 个焊盘，定位欠量点后补膏、复检 | 场景预设第 36 号焊盘提前关阀。检测器按已知焊盘位置测量高度，未用真实相机和实物样本验证 |
| 对位与质量检查 | 读取模型中的芯片姿态进行校正，按[引脚与焊盘投影](scripts/check-placement-v4.py)检查对位 | 未实现真实视觉定位、焊后自动光学检测（AOI）或电气测试，无法判断虚焊、连锡及导通情况 |
| 云边反馈对照 | [独立实验](mujoco_sim/network_v3.py) 模拟反馈延迟和中断，计算停热时刻与峰值温度 | 未部署云服务器或边缘计算设备。没有实际收发网络数据包、测量往返时延或测试丢包率 |

**怎样解读实验数据**　例如，独立实验将本地和远程反馈延迟分别设为 4 ms 和 300 ms。在反馈不中断时，程序计算出的峰值温度分别为 240.9°C 和 294.6°C。延迟是实验输入，温度是模型输出。模型未经实物标定，结果仅用于比较给定条件下的控制行为，不能据此推算实际设备精度、焊接良率或云平台性能。详见[实验条件与复现方法](mujoco_sim/README.md#独立反馈实验)和[原始数据](scratch/rework-v3/network.json)。

## 快速开始

- **原生仿真**　基础交互版不含第 36 号焊盘欠量案例，该案例使用 [v4 专用入口](mujoco_sim/README.md#仿真入口)。安装 Python、MuJoCo 3.3.7、NumPy 和 Pillow 后，在项目根目录运行 `python mujoco_sim/run_sim.py --viewer`。Windows 也可双击 `start_mujoco.bat`，通过 `EDGESOLDER_PYTHON` 指定 Python 解释器。
- **离线网页版**　下载项目后用 Chrome 或 Edge 打开 [EdgeSolder_Sim.html](EdgeSolder_Sim.html)，选择控制架构，按空格开始。网页版保留早期工序。
- **课堂汇报**　查看 [四页技术演示稿](deliverables/EdgeSolder_技术精简版_v3.pptx)、[分镜与实验说明](deliverables/EdgeSolder_分镜与实验说明_v4.md) 和 [验证记录](deliverables/verification/v4.json)。

仓库保留源代码、模型、实验数据、静态分镜、讲稿和字幕。视频与含视频的压缩包只保存在本地。下文的时长和文件名用于对应本地成片，生成步骤见 [MuJoCo 复现说明](mujoco_sim/README.md)。

## 当前汇报 · MuJoCo v4

![拆焊前涂焊油、轻触探测、点膏和对位等关键分镜](deliverables/EdgeSolder_关键分镜_v4.jpg)

旧芯片只在侧面被轻触一次，镊子撤离后再夹起。点完锡膏后，机械臂对齐四排引脚再垂直落片，随后直接加热回流。可对照 [几何检查](scratch/rework-v4/placement-check.json) 和 [网络实验数据](scratch/rework-v3/network.json) 查看结果。

本地成片的解说字幕包括 [主片（5 分 37 秒）](deliverables/EdgeSolder_云边协同返修_v4.srt)、[仿真专辑（3 分 48 秒）](deliverables/EdgeSolder_仿真专辑_v4.srt) 与 [修改片段（45 秒）](deliverables/EdgeSolder_拆焊轻触与对位_v4.srt)。

## 历史汇报

- **MuJoCo v3**　[分镜和实验说明](deliverables/EdgeSolder_分镜与实验说明_v3.md)、[关键分镜](deliverables/EdgeSolder_关键分镜_v3.jpg)、[主片字幕](deliverables/EdgeSolder_云边协同返修_v3.srt) 和 [仿真专辑字幕](deliverables/EdgeSolder_仿真专辑_v3.srt)。
- **MuJoCo v2**　[解说字幕](deliverables/EdgeSolder_返修全过程_中文解说_v2.srt) 与 [四格分镜](deliverables/EdgeSolder_清洁与点膏_分镜_v2.jpg) 记录 11 步仿真。清洁工序从第 26 秒开始，逐点挤锡膏从第 44 秒开始。
- **早期浏览器版**　提供 [可编辑演示稿](deliverables/EdgeSolder_Demo.pptx)、[讲稿与分镜](deliverables/EdgeSolder_讲稿与分镜.txt) 和 [离线翻页版](deliverables/EdgeSolder_演示稿.html)。在本地打开翻页版后，用方向键翻页、S 显示讲稿、F 全屏。`deliverables/video/` 仅收录采集元数据和制作说明。

## 网页版操作

- 空格：开始。
- H：隐藏侧面板和录制控件。
- 鼠标左键拖动：旋转；右键拖动：平移；滚轮：缩放。
- “导出数据”：完成后导出该次结果、事件日志和温度轨迹 JSON。
- 架构在一次运行开始后锁定；重置后可切换，避免混合两种模式的统计。
- 页面录屏按钮需要浏览器允许选择共享画面。

直接定位模式也可以在文件地址后添加 `?auto&mode=edge&speed=2&seed=42` 或 `?auto&mode=cloud&speed=2&seed=42`。

## 文件

| 路径 | 用途 |
| --- | --- |
| `EdgeSolder_Sim.html` | 已内嵌 three.js 的离线成品 |
| `src/app.html` | 仿真源程序；修改后运行构建 |
| `lib/three.module.min.js` | 已有 three.js r160 依赖 |
| `build.ps1` | 将源程序与依赖合成单个 HTML |
| `test.ps1` | Chrome 集成验证；`-Full` 增加随机种子组合 |
| `scripts/verify.cjs` | 完整流程、控制计数、重复性、IK 和正常播放检查 |
| `scripts/presentation-content.json` | 演示稿与配音内容源 |
| `scripts/package.ps1` | 重新生成包含源码与交付文件的 ZIP 包 |
| `deliverables/` | 演示稿、讲稿、分镜、字幕及实验记录 |
| `deliverables/verification/comparison.json` | 六组实验汇总与验证状态 |
| `deliverables/verification/{mode}-seed{seed}.json` | 每组完整时序与日志 |
| `PROGRESS.md` | 项目进度、结果及尚未建模的范围 |
| `scratch/` | 仿真状态、测量数据、时间表和静态幻灯片，其余构建缓存保留在本地 |

```powershell
.\build.ps1
.\test.ps1 -Full
```

测试需要 Node.js、Playwright 和 Chrome。本机 Codex 的捆绑 Playwright 可自动发现；在其他机器可先安装 `npm install --no-save playwright`，或设置 `NODE_PATH`。Chrome 路径可通过环境变量 `CHROME_PATH` 指定。

重新生成早期演示稿时，将 [示例配置](scripts/presentation-input.example.json) 复制到 `scratch/presentation-input.json`，配置本机的 `runtimeRoot` 和 `skillDir`。v3 演示稿构建脚本可用 `EDGESOLDER_RUNTIME_ROOT` 和 `PRESENTATIONS_SKILL_DIR` 指定相应目录。直接查看 PPT 或运行仿真无需这些构建工具。

## 网页版比较口径

两种模式共享二维热场、热源、P 控制律、温度目标、工具几何和任务调度规则。云边协同在每个 5 ms 仿真步更新控制，纯云端每 500 ms 更新控制。控制延迟采用独立、可设种子的随机数，画面粒子不影响它。

边缘延迟参数为 3–4.5 ms，但历史温度按 5 ms 离散采样，因此实际取用的样本约为 5 ms 旧；云端延迟参数为 350–850 ms。JSON 同时保留延迟参数和实际取用样本的年龄。这里没有真实网络请求或网络测速。

峰值与超阈值时长只统计芯片在板期间的中央 22×22 mm 区域。拆除芯片后，烙铁直接接触裸焊盘时的热区温度可高于芯片在位峰值；界面分别显示这两个量。260°C 是当前场景比较阈值。

200 Hz 表示网页版按仿真时间计算的边缘控制更新率。浏览器刷新率和实机实时性需分别测量。播放速度、显卡和后台状态会影响实际播放时长，固定步长下的物理结果应保持一致。

## 网页版模型范围

热场为未标定的 80×80 网格二维扩散模型。触探、回弹、自对中为理想弹簧阻尼等效模型；没有求解完整工具碰撞、接触、三维材料热传导或实际焊接化学过程。固化滞回也是本模型设定。

程序从模型状态计算残锡高度和助焊剂轨迹覆盖率，并根据假设的消息大小及原始视频流码率估算通信流量。
