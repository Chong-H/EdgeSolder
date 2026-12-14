import fs from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL, fileURLToPath } from 'node:url';
import { execFileSync } from 'node:child_process';

// Usage: node scripts/build-presentation.mjs <presentation-input.json> [--draft]
// Paths are discovered from the installed desktop runtime, not copied dependencies.
const workspaceDir=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const inputPath=path.resolve(process.argv[2]||path.join(workspaceDir,'scratch','presentation-input.json'));
const input=JSON.parse((await fs.readFile(inputPath,'utf8')).replace(/^\uFEFF/,''));
const content=JSON.parse(await fs.readFile(path.join(workspaceDir,'scripts','presentation-content.json'),'utf8'));
const runtimeRoot=input.runtimeRoot;
if(!runtimeRoot)throw new Error('runtimeRoot is required');
const runtimeModules=path.join(runtimeRoot,'node','node_modules');
const runtimePython=path.join(runtimeRoot,'python','python.exe');
process.env.RUNTIME_NODE_MODULES=runtimeModules;
const {Presentation,PresentationFile}=await import(pathToFileURL(path.join(runtimeModules,'@oai','artifact-tool','dist','artifact_tool.mjs')).href);
const skillDir=input.skillDir;
const {makeSpeakerNotesParagraphs,finalizePresentation,applyPresentationChartFont}=await import(pathToFileURL(path.join(skillDir,'container_tools','artifact_tool_utils.mjs')).href);
const {defineLayoutSlot,fillLayoutSlot,addSlideNumber}=await import(pathToFileURL(path.join(skillDir,'container_tools','native_layout_slots.mjs')).href);
const buildDir=path.join(workspaceDir,'scratch','presentation-build');
const outDir=path.join(workspaceDir,'deliverables');
await fs.mkdir(buildDir,{recursive:true});await fs.mkdir(outDir,{recursive:true});
for(const f of [input.overview,input.product,input.thermal]) await fs.access(f);
const imageBytes=new Map(await Promise.all([...new Set([input.overview,input.product,input.thermal])].map(async f=>[f,await fs.readFile(f)])));
const F='Microsoft YaHei';
const C={bg:'#09131F',ink:'#F0F6FC',muted:'#9FB0C2',cyan:'#38D6FF',orange:'#FF9B3D',violet:'#B48CFF',green:'#64E6A4',red:'#FF6B78',line:'#304357',panel:'#102536'};
const presentation=Presentation.create({slideSize:{width:1280,height:720}});
const invisible={style:'solid',fill:'none',width:0};
const titleStyle={typeface:F,fontSize:'32pt',color:C.ink,bold:true,insets:0,autoFit:'none',wrap:'none'};
const subtitleStyle={typeface:F,fontSize:'17pt',color:C.muted,insets:0,autoFit:'none'};
const master=presentation.masters.add('EdgeSolder body master');
master.background.fill=C.bg;
addSlideNumber(master,{position:{left:1190,top:674,width:35,height:20},style:{typeface:F,fontSize:'10pt',color:C.muted,alignment:'right',insets:0}});
const layout=presentation.layouts.add('EdgeSolder body');layout.setParentLayoutId(master.id);
const titleSlot=defineLayoutSlot(layout,{name:'Title',type:'title',index:0,position:{left:56,top:44,width:1170,height:62},style:titleStyle});
const subtitleSlot=defineLayoutSlot(layout,{name:'Subtitle',type:'subtitle',index:1,position:{left:56,top:116,width:1170,height:44},style:subtitleStyle});
const footerSlot=defineLayoutSlot(layout,{name:'Source',type:'body',index:2,position:{left:56,top:668,width:1090,height:30},style:{typeface:F,fontSize:'10pt',color:C.muted,insets:0,autoFit:'none'}});

function text(s,name,t,x,y,w,h,size=20,color=C.ink,bold=false,other={}){
 const e=s.shapes.add({name,geometry:'textbox',position:{left:x,top:y,width:w,height:h},fill:'none',line:invisible});
 e.text=t;e.text.style={typeface:F,fontSize:size+'pt',color,bold,insets:0,verticalAlignment:'top',autoFit:'none',...other};return e;
}
function rect(s,name,x,y,w,h,fill=C.panel,line=C.line){return s.shapes.add({name,geometry:'rect',position:{left:x,top:y,width:w,height:h},fill,line:{style:'solid',fill:line,width:1}});}
function line(s,x,y,w,color=C.line){return s.shapes.add({name:'Exhibit rule',geometry:'connector',kind:'straight',position:{left:x,top:y,width:w,height:0},line:{style:'solid',fill:color,width:1.2}});}
function heading(s,t,x,y,w,color=C.ink){text(s,'Panel heading',t,x,y,w,35,20,color,true);line(s,x,y+44,w);}
function image(s,p,x,y,w,h,fit='contain',alt='EdgeSolder 简化三维仿真'){
 const bytes=imageBytes.get(p);if(!bytes)throw new Error('Image was not preloaded: '+p);
 return s.images.add({blob:bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength),contentType:'image/png',fit,alt,position:{left:x,top:y,width:w,height:h}});
}
function notes(s,i,extra=[]){s.speakerNotes.text=makeSpeakerNotesParagraphs({cues:[content.slides[i].script,...(content.slides[i].cue?[content.slides[i].cue]:[])],sources:['项目源代码 src/app.html；本项目简化模型与概念方案，非硬件实测。',...extra]});}
function body(i,source='来源：EdgeSolder 项目方案与仿真源程序'){
 const d=content.slides[i];if(/[。.]$/.test(d.title)||/[。.]$/.test(d.subtitle))throw new Error('Heading punctuation');
 const s=presentation.slides.add({layoutId:layout.id});fillLayoutSlot(s,titleSlot,d.title);fillLayoutSlot(s,subtitleSlot,d.subtitle);fillLayoutSlot(s,footerSlot,source);notes(s,i);return s;
}
function para(s,t,x,y,w,h,size=20,color=C.ink){return text(s,'Body',t,x,y,w,h,size,color,false);}
function table(s,values,x,y,w,h,widths){
 const tb=s.tables.add({rows:values.length,columns:values[0].length,left:x,top:y,width:w,height:h,columnWidths:widths,values});
 tb.cells.block({row:0,column:0,rowCount:values.length,columnCount:values[0].length}).assign({fill:C.bg,textStyle:{typeface:F,fontSize:'17pt',color:C.ink},borders:{style:'solid',fill:C.line,width:1},margins:{left:12,right:12,top:10,bottom:10},anchor:'center'});
 for(let j=0;j<values[0].length;j++){tb.getCell(0,j).fill=C.panel;tb.getCell(0,j).text.bold=true;}
 for(let i=1;i<values.length;i++)for(let j=1;j<values[0].length;j++)tb.getCell(i,j).text.alignment='right';
 return tb;
}

// 1: Full-bleed product image; the source has quiet dark space at upper left.
{
 const s=presentation.slides.add();s.background.fill=C.bg;
 image(s,input.overview,0,0,1280,720,'cover','EdgeSolder 三臂工作站程序仿真总览');
 s.shapes.add({name:'Cover contrast gradient',geometry:'rect',position:{left:0,top:0,width:620,height:720},fill:{type:'gradient',gradientKind:'linear',angleDeg:0,stops:[{offset:0,color:'#09131F/92'},{offset:62000,color:'#09131F/75'},{offset:100000,color:'#09131F/0'}]},line:invisible});
 text(s,'Title','EdgeSolder',56,66,500,90,44,C.cyan,true);
 text(s,'Subtitle','云边协同多臂\n具身返修机器人',60,175,470,105,28,C.ink,true);
 text(s,'Audience','产品概念演示',60,315,260,40,18,C.muted);
 text(s,'Date',content.date,60,630,430,28,13,C.muted,false,{italic:true});
 notes(s,0,['封面为本项目程序仿真截图，不是实物产品照片。']);
}
// 2: Different timescales, concrete examples.
{
 const s=body(1);heading(s,'任务理解',58,210,500,C.orange);heading(s,'现场反馈',690,210,528,C.cyan);
 text(s,'Planning question','换哪个器件？\n采用什么工序？',58,288,500,124,28,C.ink,true);
 para(s,'器件识别与资料检索\n返修步骤与工艺参数建议',58,464,500,100,20,C.muted);
 text(s,'Control question','焊锡熔了吗？\n现在能拆了吗？',690,288,528,124,28,C.ink,true);
 para(s,'连续观察各焊点温度\n让工具动作跟随当前状态',690,464,528,100,20,C.muted);
}
// 3: Product anatomy with separate text and screenshot.
{
 const s=body(2);image(s,input.product,55,210,760,425,'contain');
 const items=[['Arm-A 镊子臂','触探、拆除、贴装',C.cyan],['Arm-B 烙铁臂','平整残锡，换刀涂焊油',C.orange],['Arm-C 热风枪臂','拆焊加热与回流',C.violet],['RGB 显微与红外','定位器件，观察热场',C.green]];
 items.forEach((a,i)=>{text(s,'Panel heading',a[0],855,208+i*105,365,37,19,a[2],true);para(s,a[1],855,249+i*105,365,36,17,C.muted);});
}
// 4: Native, editable architecture diagram.
{
 const s=body(3);const xs=[56,458,860],ws=[354,354,364];
 const cols=[['云端','任务理解与工序规划',C.orange,'视觉语言模型定位器件\n知识检索获取参数\n生成工序与归档报告'],['边缘','本地感知与控制',C.cyan,'读取热场与焊点状态\n运行控温闭环\n调度三臂动作'],['端侧','工具与执行器',C.violet,'伺服与末端工具\n力传感与接触反馈\n真实设备安全联锁']];
 const boxes=cols.map((a,i)=>{heading(s,a[0],xs[i],205,ws[i],a[2]);text(s,'Panel heading',a[1],xs[i],276,ws[i],50,20,C.ink,true);para(s,a[3],xs[i],353,ws[i],144,18,C.muted);return rect(s,'Architecture flow node '+i,xs[i],537,ws[i],57,C.panel,a[2]);});
 text(s,'Command','SOP 与参数',xs[0]+16,551,320,30,17,C.orange);
 text(s,'Command','闭环指令与状态',xs[1]+16,551,320,30,17,C.cyan);
 text(s,'Command','动作与传感',xs[2]+16,551,320,30,17,C.violet);
 s.shapes.connect(boxes[0],boxes[1],{kind:'straight',fromSide:'right',toSide:'left',line:{style:'solid',fill:C.orange,width:2},tail:{type:'triangle',width:'sm',length:'sm'}});
 s.shapes.connect(boxes[1],boxes[2],{kind:'straight',fromSide:'right',toSide:'left',line:{style:'solid',fill:C.cyan,width:2},tail:{type:'triangle',width:'sm',length:'sm'}});
}
// 5: Nine operation steps, genuine process graph.
{
 const s=body(4);const stepNames=['热风加热','识别熔点','触探回弹','拆下旧片','平整残锡','贴装新片','涂覆焊油','热风回流','冷却检查'];
 const ys=[210,350,490],x=[56,460,864],nodes=[];
 stepNames.forEach((a,i)=>{const r=Math.floor(i/3),c=i%3,b=rect(s,'Process '+(i+1),x[c],ys[r],360,92,C.panel,(i===1||i===2||i===7)?C.cyan:C.line);nodes.push(b);text(s,'Step number',String(i+1).padStart(2,'0'),x[c]+15,ys[r]+20,54,40,22,C.cyan,true);text(s,'Step label',a,x[c]+78,ys[r]+25,260,40,21,C.ink,true);});
 for(let i=0;i<8;i++){const same=Math.floor(i/3)===Math.floor((i+1)/3);if(same)s.shapes.connect(nodes[i],nodes[i+1],{kind:'straight',fromSide:'right',toSide:'left',line:{style:'solid',fill:C.muted,width:1.5},tail:{type:'triangle',width:'sm',length:'sm'}});}
 para(s,'温度反馈决定熔融时刻，接触模型决定回弹与自对中',56,607,1160,37,18,C.muted);
}
// 6: Computed vs scripted scope.
{
 const s=body(5);image(s,input.thermal,56,204,680,420,'contain');
 heading(s,'已经计算',795,205,425,C.cyan);
 para(s,'80 × 80 网格二维热扩散\n高斯热风与局部接触热源\n弹簧阻尼回弹与自对中',795,273,425,135,18,C.ink);
 heading(s,'当前范围',795,440,425,C.orange);
 para(s,'未按实物标定模型参数\nVLM、RAG 与 AOI 为流程示意\n尚未验证硬件精度与焊接质量',795,508,425,130,18,C.muted);
}
// 7: Controlled comparison assumptions.
{
 const s=body(6);table(s,input.assumptions||[
  ['实验条件','云边协同','纯云端控制'],['热积分步长','5 ms','5 ms'],['控制更新周期','5 ms（200 Hz）','500 ms（2 Hz）'],['反馈数据龄期设定','3–4.5 ms','350–850 ms'],['模型、控制律与路径','相同','相同'],['随机设置','同一控制随机种子','同一控制随机种子']
 ],56,212,1168,360,[310,429,429]);
 para(s,'数据龄期来自模拟链路与离散采样，未代表云平台实测性能',56,603,1168,40,18,C.orange);
}
// 8: Native temperature chart and native results table.
{
 const r=input.results;if(!r||!Number.isFinite(r.edge.peakC)||!Number.isFinite(r.cloud.peakC))throw new Error('Verified simulation results are required');
 const s=body(7,'来源：EdgeSolder 当前版本可重复仿真实验，'+(r.seedLabel||'同种子对比'));
 heading(s,'芯片在位时的区域峰值温度（°C）',56,202,610);
 const ch=s.charts.add('bar',{position:{left:56,top:260,width:610,height:344},categories:['云边协同','纯云端控制'],series:[{name:'峰值温度（°C）',values:[r.edge.peakC,r.cloud.peakC],points:[{idx:0,fill:C.cyan},{idx:1,fill:C.orange}],valuesFormatCode:'0.0"°C"'}],barOptions:{direction:'column',grouping:'clustered',gapWidth:120},hasLegend:false,chartFill:C.bg,plotAreaFill:C.bg,chartLine:invisible,plotAreaLine:invisible,xAxis:{textStyle:{typeface:F,fontSize:'17pt',fill:C.ink},line:{style:'solid',fill:C.line,width:1}},yAxis:{min:0,max:Math.max(300,Math.ceil(Math.max(r.edge.peakC,r.cloud.peakC)/50)*50),majorUnit:50,numberFormatCode:'0',textStyle:{typeface:F,fontSize:'13pt',fill:C.muted},majorGridlines:{style:'solid',fill:C.line,width:1},line:invisible},dataLabels:{showValue:true,showLegendKey:false,showCategoryName:false,showSeriesName:false,numberFormatCode:'0.0"°C"',numberFormatSourceLinked:false,position:'outEnd',textStyle:{typeface:F,fontSize:'18pt',color:C.ink,bold:true}}});applyPresentationChartFont(ch,{fontFamily:F});
 heading(s,'运行结果',725,202,499);
 table(s,[['指标','云边','纯云'],['总耗时（s）',r.edge.durationSec.toFixed(1),r.cloud.durationSec.toFixed(1)],['超阈值（s）',r.edge.overheatSec.toFixed(2),r.cloud.overheatSec.toFixed(2)],['控制更新数',String(r.edge.updates),String(r.cloud.updates)]],725,265,499,260,[240,129,130]);
 para(s,'超阈值按模型 260°C 计\n数值属于简化模型结果\n不代表真实焊接工艺验证',725,557,499,90,16,C.muted);
 notes(s,7,[`实验输入：${inputPath}；结果源：${r.source||'本地实验JSON'}。`,'峰值温度统计限于芯片在板时的区域最高温；拆除后的裸焊盘烙铁热源峰值不计入此指标。',...((r.notes)||[])]);
}
// 9: Practical validation sequence, editable diagram.
{
 const s=body(8);heading(s,'实物验证',56,212,550,C.cyan);heading(s,'拟议智能能力',694,212,530,C.orange);
 const items=[['温度标定','热电偶与红外数据校准热过程'],['动作验证','检查工具可达性、避让与接触力'],['安全联锁','独立检查过热与动作异常']];
 items.forEach((a,i)=>{text(s,'Panel heading',a[0],56,293+i*108,160,38,21,C.ink,true);para(s,a[1],235,295+i*108,370,68,18,C.muted);});
 text(s,'Cloud phase','器件识别与工序建议',694,293,530,40,23,C.ink,true);
 para(s,'在可验证的执行能力上接入云端模型\n以真实检测数据检查返修结果',694,360,530,96,19,C.muted);
 text(s,'Current scope','当前交付',694,512,530,35,18,C.cyan,true);
 para(s,'可离线运行的概念仿真\n可重复的控制架构比较',694,560,530,72,20,C.ink);
}

const candidate=path.join(buildDir,'candidate.pptx');
if(!process.argv.includes('--finalize-only')){
await (await PresentationFile.exportPptx(presentation)).save(candidate);
execFileSync(runtimePython,[path.join(workspaceDir,'scripts','chart-provenance.py'),candidate,'EdgeSolder simulation, seed 42. Chip-present ROI peak temperature in degrees Celsius. Source: deliverables/verification/edge-seed42.json and cloud-seed42.json. Uncalibrated model, not hardware measurements.',F],{stdio:'inherit'});
console.log('Saved candidate '+candidate);
for(const [i,s]of presentation.slides.items.entries()){
 const png=await presentation.export({slide:s,format:'png',scale:1.5});
 await fs.writeFile(path.join(buildDir,`slide-${String(i+1).padStart(2,'0')}.png`),new Uint8Array(await png.arrayBuffer()));
 const l=await s.export({format:'layout'});await fs.writeFile(path.join(buildDir,`slide-${String(i+1).padStart(2,'0')}.layout.json`),await l.text());
 console.log('Rendered '+(i+1));
}
await fs.writeFile(path.join(buildDir,'presentation.proto.json'),JSON.stringify(presentation.toProto()));
}
let t=0;
const story=['EdgeSolder 视频讲解与分镜','预计成片 5分50秒；每页时间含切换与仿真插片，可按实际语速调整。',''];
for(const [i,d]of content.slides.entries()){
 const fmt=n=>`${String(Math.floor(n/60)).padStart(2,'0')}:${String(n%60).padStart(2,'0')}`;
 story.push(`${String(i+1).padStart(2,'0')}  ${fmt(t)}–${fmt(t+d.duration)}  ${d.title}`,'画面：'+(['工作站总览，标题淡入','两种时间尺度的任务对照','三臂工作站，按工具逐一指示','云、边、端原生架构图','先显示九步流程，再插入仿真操作素材','红外热场特写与计算范围','相同模型与不同延迟设定对照','原生实验图表与结果表','真实设备验证计划'][i]),'讲解：'+d.script,...(d.cue?['剪辑提示：'+d.cue]:[]),'');t+=d.duration;
}
story.push('素材使用说明','仿真画面来自程序渲染，不使用视频生成模型。','建议保留模型假设与范围说明。禁止把VLM/RAG/AOI示意写成已接入服务，也不把模型残差写成硬件精度。','声音：可直接录制本稿配音；背景音乐为可选项，需自行选用有授权的素材。');
await fs.writeFile(path.join(outDir,'EdgeSolder_讲稿与分镜.txt'),story.join('\n'),'utf8');
if(!process.argv.includes('--draft')){
 const finalPath=path.join(outDir,input.outputName||'EdgeSolder_Demo.pptx');
 const final=await finalizePresentation({workspaceDir,candidatePath:candidate,finalPath,pythonExecutable:runtimePython,integrityValidatorPath:path.join(skillDir,'container_tools','inspect_presentation_package_integrity.py'),layoutValidatorPath:path.join(skillDir,'container_tools','inspect_presentation_layout_geometry.py'),layoutArgs:['--expected-slide-size-emu','12192000,6858000','--validate-bullet-geometry','--require-native-table-slide','7','--require-native-table-slide','8'],explicitTotalSlideCount:9,requiredNativeTableOwnerSlides:[7,8],requiredNativeChartOwnerSlides:[8],fontPolicy:{basis:'design',families:[F]},verifyArtifactToolImport:true,receiptPath:path.join(buildDir,'validation.json')});
 console.log(JSON.stringify(final));
}
function rSource(input){return input.results.source||'presentation-input.json';}
