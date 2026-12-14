// Browser integration checks use the same fixed-step engine as normal playback.
const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname,'..');
const out = path.join(root,'deliverables','verification');
fs.mkdirSync(out,{recursive:true});
async function simulate(browser,mode,seed,{chunk=1,subChunk=0,screens=false}={}){
 const page=await browser.newPage({viewport:{width:1920,height:1080}});
 const errors=[];page.on('pageerror',e=>errors.push(String(e)));
 await page.goto(pathToFileURL(path.join(root,'EdgeSolder_Sim.html')).href+`?test&mode=${mode}&seed=${seed}`);
 await page.waitForFunction(()=>window.__sim);
 const seen=new Set();let maxIKError=0;
 for(let n=0;n<300/chunk;n++){
  const snap=await page.evaluate(async ([s,sub])=>{
   if(!sub)return window.__sim.advance(s);
   for(let elapsed=0;elapsed<s-1e-9;elapsed+=sub)await window.__sim.advance(Math.min(sub,s-elapsed));
   return window.__sim.snapshot();
  },[chunk,subChunk]);
  maxIKError=Math.max(maxIKError,snap.maxIKErrorMm);
  if(snap.simulationError)console.error(JSON.stringify(snap,null,2));
  assert.equal(snap.simulationError,null,`${mode}: ${snap.simulationError}`);
  if(screens&&!seen.has(snap.phase)&&snap.phase>=0&&snap.phase<10){
   seen.add(snap.phase);await page.evaluate(()=>window.__sim.capture());
   await page.screenshot({path:path.join(out,`${mode}-step${snap.phase}.png`)});
  }
  if(snap.finished)break;
 }
 const data=await page.evaluate(()=>({result:window.__sim.result,errors:window.__errors,metrics:document.getElementById('metrics').innerText,done:document.querySelectorAll('#steps .done').length}));
 assert.deepEqual([...errors,...data.errors],[]);
 assert.ok(data.result,`${mode} did not finish in 300 simulation seconds`);
 assert.equal(data.done,10);assert.ok(maxIKError<.01,`IK error ${maxIKError}`);
 assert.ok(Math.abs(data.result.effectiveControlHz-(mode==='edge'?200:2))<.05);
 assert.ok(data.result.probe.zeroCrossings>=1&&data.result.probe.returnDisplacement<.15&&data.result.probe.liquid);
 assert.ok(data.result.telemetry.every(x=>Number.isFinite(x.maxC)&&x.maxC>=24));
 assert.ok(data.metrics.includes(data.result.controlUpdates+' 次'));
 fs.writeFileSync(path.join(out,`${mode}-seed${seed}.json`),JSON.stringify({...data.result,maxIKErrorMm:maxIKError},null,2));
 console.log(`Verified ${mode} seed=${seed}, duration=${data.result.durationS.toFixed(3)}s, peak=${data.result.peakTemperatureC.toFixed(3)}C, Hz=${data.result.effectiveControlHz.toFixed(3)}`);
 await page.close();return {...data.result,maxIKErrorMm:maxIKError};
}
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,args:['--use-angle=swiftshader','--enable-unsafe-swiftshader','--allow-file-access-from-files']});
 try{
  const edge=await simulate(browser,'edge',42,{screens:true});
  const cloud=await simulate(browser,'cloud',42,{screens:true});
  const repeat=await simulate(browser,'edge',42,{subChunk:.017});
  for(const key of ['durationS','peakTemperatureC','finalOffsetUm','controlUpdates'])assert.equal(edge[key],repeat[key],`render chunk dependence: ${key}`);
  const runs=[edge,cloud];
  if(process.argv.includes('--full'))for(const seed of [7,99])for(const mode of ['edge','cloud'])runs.push(await simulate(browser,mode,seed));
  const page=await browser.newPage({viewport:{width:1920,height:1080}});
  const errors=[];page.on('pageerror',e=>errors.push(String(e)));
  await page.goto(pathToFileURL(path.join(root,'EdgeSolder_Sim.html')).href+'?auto&speed=4&mode=edge');
  await page.waitForFunction(()=>window.__sim?.phase>=2,null,{timeout:45000});
  const a=await page.evaluate(()=>window.__sim.snapshot());
  await page.waitForTimeout(1500);
  const b=await page.evaluate(()=>({snap:window.__sim.snapshot(),metrics:document.getElementById('metrics').innerText}));
  assert.ok(b.snap.t>a.t&&b.snap.Tmax>25);assert.ok(/控制更新累计\n\d+ 次/.test(b.metrics));
  assert.ok(b.snap.activeStep && b.snap.phase>=2 && !b.snap.finished);assert.deepEqual(errors,[]);
  await page.screenshot({path:path.join(out,'normal-playback.png')});await page.close();
  const summary={testedAt:new Date().toISOString(),checks:{normalPlayback:true,fixedStepInvariant:true,jsErrors:0,IKToleranceMm:.01},runs:runs.map(({telemetry,events,...r})=>r)};
  fs.writeFileSync(path.join(out,'comparison.json'),JSON.stringify(summary,null,2));
  console.log(JSON.stringify(summary,null,2));
 }finally{await browser.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
