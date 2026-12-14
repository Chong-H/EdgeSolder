// Capture the ordinary requestAnimationFrame playback, preserving wall-clock frame times.
// No test advance API is used here. The encoded stream is 30 fps; capture fps is reported separately.
const {chromium}=require('playwright');
const fs=require('node:fs/promises');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const {spawn}=require('node:child_process');
const {createHash}=require('node:crypto');
const root=path.resolve(__dirname,'..');
const mode=process.argv[2]==='cloud'?'cloud':'edge';
const speed=Number(process.argv[3]||2);
const out=path.join(root,'scratch','video-build');
const framesDir=path.join(out,`capture-${mode}`);
function command(exe,args){return new Promise((resolve,reject)=>{const p=spawn(exe,args,{stdio:['ignore','ignore','pipe'],windowsHide:true});let stderr='';p.stderr.on('data',b=>stderr+=b);p.on('exit',c=>c===0?resolve():reject(new Error(stderr)));p.on('error',reject);});}
(async()=>{
 await fs.mkdir(framesDir,{recursive:true});
 const sourcePath=path.join(root,'EdgeSolder_Sim.html');
 const simulationSourceSha256=createHash('sha256').update(await fs.readFile(sourcePath)).digest('hex');
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,args:['--allow-file-access-from-files','--disable-background-timer-throttling','--disable-renderer-backgrounding']});
 try{
  const page=await browser.newPage({viewport:{width:1920,height:1080},deviceScaleFactor:1});
  const errors=[];page.on('pageerror',e=>errors.push(String(e)));
  await page.goto(pathToFileURL(path.join(root,'EdgeSolder_Sim.html')).href+`?mode=${mode}&seed=42&speed=${speed}`);
  await page.waitForFunction(()=>window.__sim);
  const gpu=await page.evaluate(()=>{const c=document.querySelector('#app canvas'),g=c.getContext('webgl2')||c.getContext('webgl');const d=g.getExtension('WEBGL_debug_renderer_info');return d?g.getParameter(d.UNMASKED_RENDERER_WEBGL):'unknown';});
  const cdp=await page.context().newCDPSession(page);
  const frames=[];const pending=[];
  cdp.on('Page.screencastFrame',e=>{
   const idx=frames.length;const file=`frame-${String(idx).padStart(6,'0')}.jpg`;
   frames.push({file,time:e.metadata.timestamp});
   pending.push(fs.writeFile(path.join(framesDir,file),Buffer.from(e.data,'base64')));
   cdp.send('Page.screencastFrameAck',{sessionId:e.sessionId}).catch(()=>{});
  });
  await cdp.send('Page.startScreencast',{format:'jpeg',quality:88,maxWidth:1920,maxHeight:1080,everyNthFrame:2});
  await page.evaluate(()=>{window.__sim.run();});
  const started=Date.now();let lastStep=-1;
  while(Date.now()-started<240000){
   const s=await page.evaluate(()=>({phase:window.__sim.phase,t:window.__sim.t,done:window.__sim.finished,error:window.__sim.error}));
   if(s.phase!==lastStep){console.log(`${mode} phase ${s.phase}, simulation ${s.t.toFixed(1)} s`);lastStep=s.phase;}
   if(s.error)throw new Error(s.error);
   if(s.done)break;
   await page.waitForTimeout(350);
  }
  const result=await page.evaluate(()=>window.__sim.result);
  if(!result)throw new Error('Normal playback did not finish within 240 wall seconds');
  await page.waitForTimeout(1600);
  await cdp.send('Page.stopScreencast');await Promise.all(pending);
  if(errors.length)throw new Error(errors.join('\n'));
  const lines=[];
  for(let i=0;i<frames.length;i++){
   lines.push(`file '${frames[i].file}'`);
   if(i<frames.length-1)lines.push(`duration ${Math.max(1/120,frames[i+1].time-frames[i].time).toFixed(6)}`);
  }
  lines.push(`file '${frames.at(-1).file}'`);
  const list=path.join(framesDir,'frames.ffconcat');await fs.writeFile(list,lines.join('\n'));
  const captureDurationS=frames.at(-1).time-frames[0].time;
  const metadata={mode,speed,normalPlayback:true,seed:42,gpu,encodedFps:30,captureFrames:frames.length,captureDurationS,averageCapturedFps:frames.length/captureDurationS,simulationDurationS:result.durationS,peakTemperatureC:result.peakTemperatureC,simulationSourceSha256};
  await fs.writeFile(path.join(out,`capture-${mode}.json`),JSON.stringify(metadata,null,2));
  await command('ffmpeg',['-y','-hide_banner','-f','concat','-safe','0','-i',list,'-vf','fps=30,scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2','-c:v','libx264','-preset','fast','-crf','20','-pix_fmt','yuv420p','-movflags','+faststart',path.join(out,`simulation-${mode}.mp4`)]);
  metadata.recordingSha256=createHash('sha256').update(await fs.readFile(path.join(out,`simulation-${mode}.mp4`))).digest('hex');
  await fs.writeFile(path.join(out,`capture-${mode}.json`),JSON.stringify(metadata,null,2));
  const deliveryDir=path.join(root,'deliverables','video');
  await fs.mkdir(deliveryDir,{recursive:true});
  const label=mode==='edge'?'云边协同':'纯云端';
  await fs.copyFile(path.join(out,`simulation-${mode}.mp4`),path.join(deliveryDir,`EdgeSolder_${label}_程序实录_1080p30.mp4`));
  await fs.copyFile(path.join(out,`capture-${mode}.json`),path.join(deliveryDir,`EdgeSolder_${mode}_录制元数据.json`));
  console.log(JSON.stringify(metadata,null,2));
 }finally{await browser.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
