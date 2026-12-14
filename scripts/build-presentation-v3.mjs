import fs from 'node:fs/promises';
import path from 'node:path';
import {homedir} from 'node:os';
import {fileURLToPath,pathToFileURL} from 'node:url';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const runtime=process.env.EDGESOLDER_RUNTIME_ROOT||'C:\\Program Files\\WindowsApps\\OpenAI.CodexPrimaryRuntime.v26-1210-742-0_26.1210.742.0_x64__3k8sg7r9htsxt\\dependencies';
const modules=path.join(runtime,'node','node_modules');process.env.RUNTIME_NODE_MODULES=modules;
const skill=process.env.PRESENTATIONS_SKILL_DIR||path.join(homedir(),'.codex\\plugins\\cache\\openai-primary-runtime\\presentations\\26.1210.11222\\skills\\presentations');
const {Presentation,PresentationFile,FileBlob}=await import(pathToFileURL(path.join(modules,'@oai','artifact-tool','dist','artifact_tool.mjs')).href);
const {makeSpeakerNotesParagraphs,finalizePresentation}=await import(pathToFileURL(path.join(skill,'container_tools','artifact_tool_utils.mjs')).href);
const {defineLayoutSlot,fillLayoutSlot,addSlideNumber}=await import(pathToFileURL(path.join(skill,'container_tools','native_layout_slots.mjs')).href);
const build=path.join(root,'scratch','rework-v3','slides-build');
const out=path.join(root,'scratch','rework-v3','slides');await fs.mkdir(build,{recursive:true});await fs.mkdir(out,{recursive:true});
const content=JSON.parse(await fs.readFile(path.join(root,'scripts','presentation-v3-content.json'),'utf8'));
const networkPath=process.argv.find(a=>a.startsWith('--network='))?.slice(10);
const network=networkPath?JSON.parse(await fs.readFile(path.resolve(networkPath),'utf8')):null;
const draft=process.argv.includes('--draft');
const firstThree=process.argv.includes('--first-three');
const C={bg:'#09131F',panel:'#122735',ink:'#EFF6FD',muted:'#A5B6C8',cyan:'#38D6FF',orange:'#FFA34D',violet:'#BCA0FF',line:'#30485A',green:'#68E7B1',red:'#FF7385'};
const F='Microsoft YaHei', no={style:'solid',fill:'none',width:0};

// Inspect the original deck as a content/style source. The v3 brief authorizes
// replacing its nine-slide structure and every old browser-era exhibit.
const original=await PresentationFile.importPptx(await FileBlob.load(path.join(root,'deliverables','EdgeSolder_Demo.pptx')));
const sourceInspect=await original.inspect({select:'$.slides[*]',include:['id','index','layout','title','elements.name','elements.text','elements.style']});
await fs.writeFile(path.join(build,'source-inspect.ndjson'),sourceInspect.ndjson);
if(original.slides.items.length!==9)throw new Error('Original deck changed; inspect before adapting');
const p=Presentation.create({slideSize:{width:1280,height:720}});
const master=p.masters.add('EdgeSolder v3 body');master.background.fill=C.bg;
addSlideNumber(master,{position:{left:1190,top:674,width:35,height:22},style:{typeface:F,fontSize:'10pt',color:C.muted,alignment:'right',insets:0}});
const layout=p.layouts.add('EdgeSolder v3 body');layout.setParentLayoutId(master.id);
const title=defineLayoutSlot(layout,{name:'Title',type:'title',index:0,position:{left:56,top:42,width:1168,height:64},style:{typeface:F,fontSize:'34pt',bold:true,color:C.ink,insets:0,wrap:'none',autoFit:'none'}});
const subtitle=defineLayoutSlot(layout,{name:'Subtitle',type:'subtitle',index:1,position:{left:56,top:115,width:1168,height:45},style:{typeface:F,fontSize:'20pt',color:C.muted,insets:0,wrap:'none',autoFit:'none'}});
const source=defineLayoutSlot(layout,{name:'Source',type:'body',index:2,position:{left:56,top:672,width:1115,height:27},style:{typeface:F,fontSize:'10pt',color:C.muted,insets:0,autoFit:'none'}});
function text(s,name,t,x,y,w,h,size=24,col=C.ink,bold=false,more={}){const sh=s.shapes.add({name,geometry:'textbox',position:{left:x,top:y,width:w,height:h},fill:'none',line:no});sh.text=t;sh.text.style={typeface:F,fontSize:size+'pt',color:col,bold,insets:0,autoFit:'none',verticalAlignment:'top',...more};return sh;}
function rule(s,x,y,w,col=C.line){return s.shapes.add({name:'Exhibit rule',geometry:'connector',kind:'straight',position:{left:x,top:y,width:w,height:0},line:{style:'solid',fill:col,width:1.4}});}
function rect(s,name,x,y,w,h,fill=C.panel,line=C.line){return s.shapes.add({name,geometry:'rect',position:{left:x,top:y,width:w,height:h},fill,line:{style:'solid',fill:line,width:1.4}});}
function heading(s,t,x,y,w,col=C.ink){text(s,'Panel heading',t,x,y,w,44,25,col,true);rule(s,x,y+52,w);}
function notes(s,i,extra=[]){s.speakerNotes.text=makeSpeakerNotesParagraphs({cues:[content.slides[i].script||'最终网络数据尚未导入，仅用于私有草稿。'],sources:['项目内 MuJoCo 工艺仿真与当前代码：mujoco_sim/run_sim.py、mujoco_sim/rework.py。云端诊断与规划属于预设情景，模型未实物标定。',...extra]});}
function body(i,src){const s=p.slides.add({layoutId:layout.id});fillLayoutSlot(s,title,content.slides[i].title);fillLayoutSlot(s,subtitle,content.slides[i].subtitle);fillLayoutSlot(s,source,src);notes(s,i);return s;}

// 1. A concrete process failure introduces the product.
{
 const s=p.slides.add();s.background.fill=C.bg;
 const bytes=await fs.readFile(path.join(build,'mujoco-paste.png'));
 s.images.add({blob:bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength),contentType:'image/png',fit:'cover',crop:{left:.42,right:.17,top:.07,bottom:.1},alt:'MuJoCo原生仿真中的针筒逐点挤膏',position:{left:555,top:0,width:725,height:720}});
 rect(s,'Cover solid panel',0,0,555,720,C.bg,C.bg);
 text(s,'Title','EdgeSolder',55,140,520,100,48,C.cyan,true);
 text(s,'Subtitle','36号焊盘点膏不足\n能否在贴片前补齐？',60,312,475,132,30,C.ink,true);
 text(s,'Audience','云边协同具身返修仿真',60,507,455,43,20,C.muted);
 text(s,'Date','2026年12月14日',60,648,410,27,13,C.muted,false,{italic:true});
 notes(s,0,['封面图来自 deliverables/EdgeSolder_MuJoCo_全过程_v2.mp4 的73.9秒实录帧，仅作本项目点膏工序的视觉引子；第36点欠量检测与补做由v3新工序演示。']);
}
// 2. Delineate expert judgement and measurable, repeatable execution.
{
 const s=body(1,'来源：EdgeSolder v3 工序设计；尚无人工作业对照实测，不声明良率或效率提升');
 heading(s,'熟练工程师',56,212,450,C.orange);
 text(s,'Human responsibility','故障判断与工艺设定\n异常处置与最终验收',56,309,450,140,27,C.ink,true);
 text(s,'Human role','决定做什么、何时应停下',56,526,450,76,22,C.muted);
 heading(s,'机器执行与过程记录',616,212,608,C.cyan);
 const rows=[['统一执行','轨迹与落点使用同一基准'],['逐点计量','分别记录每点出膏量'],['检查补做','深度图检出欠量，补膏后复扫'],['过程留痕','记录落点、剂量与复检结果']];
 rows.forEach((r,i)=>{text(s,'Machine action',r[0],616,302+i*80,155,43,23,C.cyan,true);text(s,'Machine detail',r[1],786,304+i*80,438,60,22,C.ink);});
 notes(s,1,['v3故障注入：第36号焊盘初始出膏量为目标量的16%。欠量检测按模拟深度图高度低于目标高度80%判定，体积/出膏量比例与高度比例不可混写。','贴片放行条件：检查40点、定位欠量、补膏，再重新扫描确认。']);
}
// 3. Native editable diagram showing different time scales and feedback ownership.
{
 const s=body(2,'来源：MuJoCo 当前源程序；频率按仿真时间计，250 Hz 指热场与关节目标更新');
 const xs=[56,461,866], ws=[358,358,358];
 const cs=[C.orange,C.cyan,C.violet];
 const names=['云端：任务级','边缘：工艺级','端侧：物理执行'];
 const sub=['诊断与工序规划','读取温度与位置','关节运动与接触'];
 const lines=['当前为预设情景','决定启停、补膏与放行','执行器跟随目标'];
 const nodes=[];
 for(let i=0;i<3;i++){heading(s,names[i],xs[i],211,ws[i],cs[i]);text(s,'Role',sub[i],xs[i],303,ws[i],50,25,C.ink,true);text(s,'Role detail',lines[i],xs[i],375,ws[i],90,22,C.muted);nodes.push(rect(s,'Flow node '+i,xs[i],491,ws[i],61,C.panel,cs[i]));}
 text(s,'Message','工序与参数',75,507,320,40,23,C.orange);
 text(s,'Message','现场状态与判断',480,507,320,40,23,C.cyan);
 text(s,'Message','目标与执行反馈',885,507,320,40,23,C.violet);
 for(let i=0;i<2;i++)s.shapes.connect(nodes[i],nodes[i+1],{kind:'straight',fromSide:'right',toSide:'left',line:{style:'solid',fill:cs[i],width:2},tail:{type:'triangle',width:'sm',length:'sm'}});
 text(s,'Time-scale consequence','网络延迟让反馈滞后，启停与针头开阀判断留在现场',56,574,1168,45,24,C.ink,true);
 text(s,'Simulation rates','500 Hz 物理步进，250 Hz 热场与关节目标更新',56,624,1168,35,18,C.muted);
 // Compact implementation facts live in editable notes as well as an explicit footer.
 notes(s,2,['物理步长0.002秒，即500Hz mj_step；热场积分和关节目标每两个物理步更新一次，即250Hz。250Hz不是温控更新率，不代表实物实时性测量。']);
}
// 4. Reserved for the independently controlled network experiment only.
if(!firstThree){
 const s=body(3,'来源：独立网络对照仿真；无真实网络测速，未替代硬件工艺验证');
 if(!network){
  text(s,'Draft data issue','[待导入当前网络对照试验结果，禁止使用旧浏览器数据]',56,290,1168,70,25,C.red);
  if(!draft)throw new Error('Verified v3 network input is required for finalization');
 } else {
  // The parent supplies a compact, source-checked summary so this deck does not
  // silently select different intervals or thresholds from the raw experiment.
  for(const k of ['title','subtitle','panels','script','source'])if(network[k]===undefined)throw new Error('Missing network deck input: '+k);
  s.placeholders.getItem('title').text=network.title;s.placeholders.getItem('subtitle').text=network.subtitle;
  content.slides[3].title=network.title;content.slides[3].subtitle=network.subtitle;content.slides[3].script=network.script;
  const frame=[{x:56,w:550},{x:674,w:550}];
  network.panels.forEach((pn,j)=>{const f=frame[j];heading(s,pn.title,f.x,212,f.w,j===0?C.cyan:C.orange);const tb=s.tables.add({rows:pn.values.length,columns:pn.values[0].length,left:f.x,top:294,width:f.w,height:pn.values.length*65,columnWidths:pn.widths||[250,150,150],values:pn.values});tb.cells.block({row:0,column:0,rowCount:pn.values.length,columnCount:pn.values[0].length}).assign({fill:C.bg,textStyle:{typeface:F,fontSize:'21pt',color:C.ink},borders:{style:'solid',fill:C.line,width:1},margins:{left:10,right:10,top:10,bottom:10},anchor:'center'});for(let c=0;c<pn.values[0].length;c++){tb.getCell(0,c).fill=C.panel;tb.getCell(0,c).text.bold=true;}for(let r=1;r<pn.values.length;r++)for(let c=1;c<pn.values[0].length;c++)tb.getCell(r,c).text.alignment='right';if(pn.note)text(s,'Panel detail',pn.note,f.x,531,f.w,50,19,C.muted);});
  text(s,'Experiment boundary',network.caveat,56,600,1168,52,18,C.muted);
  notes(s,3,[network.source,...(network.notes||[])]);
 }
}

const candidate=path.join(build,firstThree?'candidate-first-three.pptx':'candidate.pptx');
await (await PresentationFile.exportPptx(p)).save(candidate);
for(const [i,s]of p.slides.items.entries()){
 const stem=`slide-${String(i+1).padStart(2,'0')}`;
 const png=await p.export({slide:s,format:'png',scale:1.5});await fs.writeFile(path.join(out,stem+'.png'),new Uint8Array(await png.arrayBuffer()));
 const l=await s.export({format:'layout'});await fs.writeFile(path.join(build,stem+'.layout.json'),await l.text());
}
await fs.writeFile(path.join(build,'content-used.json'),JSON.stringify(content,null,2));
console.log(JSON.stringify({candidate,slides:p.slides.items.length,pngDirectory:out}));
if(!draft&&!firstThree){
 const target=path.join(root,'deliverables','EdgeSolder_技术精简版_v3.pptx');
 const receipt=await finalizePresentation({workspaceDir:root,candidatePath:candidate,finalPath:target,pythonExecutable:path.join(runtime,'python','python.exe'),integrityValidatorPath:path.join(skill,'container_tools','inspect_presentation_package_integrity.py'),layoutValidatorPath:path.join(skill,'container_tools','inspect_presentation_layout_geometry.py'),layoutArgs:['--expected-slide-size-emu','12192000,6858000','--validate-bullet-geometry','--require-native-table-slide','4'],explicitTotalSlideCount:4,requiredNativeTableOwnerSlides:[4],requiredNativeChartOwnerSlides:[],fontPolicy:{basis:'design',families:[F]},verifyArtifactToolImport:true,receiptPath:path.join(build,'validation.json')});
 console.log(JSON.stringify({finalPath:receipt.finalPath,sha256:receipt.finalSha256,bytes:receipt.byteCount}));
}
