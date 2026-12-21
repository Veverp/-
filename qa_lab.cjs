const {chromium}=require('playwright');
const assert=require('node:assert/strict');
let browser;
(async()=>{
browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,args:['--autoplay-policy=no-user-gesture-required']});
const context=await browser.newContext({acceptDownloads:true,viewport:{width:1440,height:1100}});
await context.addInitScript(()=>{
 navigator.mediaDevices.getUserMedia=async()=>{
 const video=document.createElement('video');video.muted=true;video.loop=true;video.src='/static/slovo_examples/08.mp4';await video.play();
 const canvas=document.createElement('canvas');canvas.width=video.videoWidth;canvas.height=video.videoHeight;const c=canvas.getContext('2d');
 setInterval(()=>{if(video.readyState>=2)c.drawImage(video,0,0,canvas.width,canvas.height);},40);return canvas.captureStream(24);
 };
});
const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
await page.goto((process.env.TEST_URL || 'http://127.0.0.1:8012')+'/static/training.html');await page.waitForFunction(()=>document.querySelector('#label').options.length>=21);
assert.equal(await page.locator('#predict').isDisabled(),true);
assert.equal(await page.locator('#consent').count(),0);
await page.click('#start');
await page.click('#training summary');
await page.waitForFunction(()=>!document.querySelector('#record').disabled,{},{timeout:60000});
await page.fill('#signer','test01');await page.selectOption('#label','__none__');await page.click('#record');
try{await page.waitForFunction(()=>!document.querySelector('#export').disabled,{},{timeout:20000});}catch(e){console.log('Recording state:',await page.locator('#status').textContent(),'error:',await page.locator('#error').textContent());throw e;}
const download=page.waitForEvent('download');await page.click('#export');const file=await download;
const fs=require('node:fs');const data=JSON.parse(fs.readFileSync(await file.path(),'utf8'));
assert.equal(data.samples.length,1);assert.equal(data.samples[0].frames[0].length,260);assert.ok(data.samples[0].frames.length>=10);
assert.equal(data.samples[0].schema,3);assert.ok(data.samples[0].aspect>0);assert.ok(data.samples[0].frames.some(frame=>frame[126]||frame[127]));
await page.screenshot({path:'qa-lab.png',fullPage:true});
await page.click('#undo');assert.equal(await page.locator('#export').isDisabled(),true);
await page.click('#stop');assert.equal(await page.locator('#record').isDisabled(),true);
assert.deepEqual(errors,[]);
console.log('PASS real MediaPipe WASM/model initialization; body-anchor detection; direct camera start; capture; JSON export; undo; stop; disabled inference before camera start. Recorded Slovo video used as test camera.');
await browser.close();
})().catch(async e=>{console.error(e);await browser?.close();process.exitCode=1;});
