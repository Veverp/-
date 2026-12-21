// Real MediaPipe + trained classifier, with a recorded Slovo video as camera.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');let browser;
(async()=>{
browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,args:['--autoplay-policy=no-user-gesture-required']});
const context=await browser.newContext({viewport:{width:1440,height:1100}});
await context.addInitScript(()=>{
 navigator.mediaDevices.getUserMedia=async()=>{
  const video=document.createElement('video');video.muted=true;video.loop=true;video.playsInline=true;
  video.src='/static/slovo_examples/08.mp4';await video.play();window.__referenceVideo=video;
  const canvas=document.createElement('canvas');canvas.width=video.videoWidth;canvas.height=video.videoHeight;
  const c=canvas.getContext('2d');setInterval(()=>{if(video.readyState>=2){const t=window.__transform||{scale:1,x:0,y:0,mirror:false};c.fillStyle='#777';c.fillRect(0,0,canvas.width,canvas.height);c.save();c.translate(t.x,t.y);c.scale(t.scale,t.scale);if(t.mirror){c.translate(canvas.width,0);c.scale(-1,1);}c.drawImage(video,0,0,canvas.width,canvas.height);c.restore();}},40);
  const stream=canvas.captureStream(24);window.lastTrack=stream.getVideoTracks()[0];return stream;
 };
});
const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
const site=process.env.TEST_URL || 'http://127.0.0.1:8012';
await page.goto(site);
await page.getByRole('link',{name:'Жесты'}).click();
await page.waitForURL(site+'/lab');
assert.equal(await page.locator('button').count(),1);
assert.equal(await page.locator('a').count(),1);
assert.equal(await page.locator('#video').evaluate(v=>v.srcObject),null);
const toggle=page.locator('#recognize');
for(const [width,height] of [[320,568],[390,824],[738,371],[1366,768]]){
  await page.setViewportSize({width,height});
  const fits=await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth &&
     document.querySelector('#recognize').getBoundingClientRect().bottom<=innerHeight);
  assert.ok(fits,'Viewport '+width+'x'+height);
  if(width===390||width===1366)await page.screenshot({path:'qa_report_dec16/stream-'+width+'.png'});
}
async function start(){
 await toggle.click();
 await page.getByRole('button',{name:'Остановить', exact:true}).waitFor({timeout:150000});
}
async function stop(){
 await toggle.click();
 assert.equal(await toggle.textContent(),'Начать распознавание');
 assert.equal(await page.locator('#video').evaluate(v=>v.srcObject),null);
 assert.equal(await page.evaluate(()=>window.lastTrack.readyState),'ended');
}
await start();
await page.waitForFunction(()=>document.querySelector('#transcript').textContent.includes('дом'),{},{timeout:20000});
await page.evaluate(async()=>{window.__referenceVideo.src='/static/slovo_examples/09.mp4';await window.__referenceVideo.play();});
await page.waitForFunction(()=>document.querySelector('#transcript').textContent.includes('школа'),{},{timeout:20000});
console.log('Transcript:',await page.locator('#transcript').textContent());
assert.equal(await page.locator('#transcript').textContent(),'дом школа');
await page.screenshot({path:'qa-live.png',fullPage:true});
await stop();
assert.equal(await page.locator('#transcript').textContent(),'дом школа');
await page.evaluate(()=>{window.__transform={scale:.8,x:30,y:20,mirror:false};});
await start();
assert.equal(await page.locator('#transcript').textContent(),'');
await page.waitForFunction(()=>document.querySelector('#transcript').textContent==='дом',{},{timeout:20000});
await stop();
await page.getByRole('link',{name:'Звонки'}).click();
await page.waitForURL(site+'/');
await page.locator('#join').waitFor();
assert.deepEqual(errors,[]);
console.log('PASS single-button start, real landmarks and model, continuous words, stop, restart, scaled gesture, responsive view and links both ways.');
await browser.close();
})().catch(async e=>{console.error(e);await browser?.close();process.exitCode=1;});
