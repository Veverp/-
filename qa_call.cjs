const {chromium} = require('playwright');
const assert = require('node:assert/strict');
let browser;
(async()=>{
 browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--autoplay-policy=no-user-gesture-required']});
 const a=await browser.newContext({permissions:['camera','microphone'],viewport:{width:1440,height:1000}});
 const b=await browser.newContext({permissions:['camera','microphone']});
 // Chrome's fake camera intermittently ends its track on this host. Generate stable
 // test media explicitly; real RTCPeerConnection, signaling and codecs remain in use.
 const syntheticMedia = () => {
   navigator.mediaDevices.getUserMedia = async constraints => {
     const tracks=[];
     if(constraints.video) {
       const canvas=document.createElement('canvas');canvas.width=640;canvas.height=360;
       const c=canvas.getContext('2d');
       setInterval(()=>{c.fillStyle='#187e70';c.fillRect(0,0,640,360);c.fillStyle='white';c.font='30px sans-serif';c.fillText('WebRTC '+Date.now(),30,180);},40);
       tracks.push(...canvas.captureStream(24).getVideoTracks());
     }
     if(constraints.audio) {
       const ctx=new AudioContext(), oscillator=ctx.createOscillator(), gain=ctx.createGain(), destination=ctx.createMediaStreamDestination();
       gain.gain.value=0.01;oscillator.connect(gain);gain.connect(destination);oscillator.start();await ctx.resume();tracks.push(...destination.stream.getAudioTracks());
     }
     return new MediaStream(tracks);
   };
 };
 await a.addInitScript(syntheticMedia); await b.addInitScript(syntheticMedia);
 const p=await a.newPage(),q=await b.newPage();
 const failures=[];
 for(const page of [p,q]) { page.on('pageerror',e=>failures.push(e.message)); page.on('console',m=>{if(m.type()==='error') console.log('browser:',m.text());}); }
 await p.goto(process.env.TEST_URL || 'http://127.0.0.1:8000'); await p.click('#join'); await p.waitForSelector('#call:visible');
 await q.goto(p.url()); await q.click('#join');
 async function connected(page){try {await page.waitForFunction(()=>document.querySelector('#status').textContent==='Вы на связи',{},{timeout:20000});} catch(e) {console.log(await page.evaluate(()=>({status:document.querySelector('#status').textContent,error:document.querySelector('#error').textContent,ice:pc?.iceConnectionState,connection:pc?.connectionState,signaling:pc?.signalingState})));throw e;}}
 await Promise.all([connected(p),connected(q)]);
 console.log('connected');
 async function frames(page){try { await page.waitForFunction(()=>document.querySelector('#remote').videoWidth>0, {}, {timeout:15000}); } catch(e) { console.log(await page.evaluate(async()=>({status:document.querySelector('#status').textContent,video:{paused:document.querySelector('#remote').paused,ready:document.querySelector('#remote').readyState},tracks:stream.getTracks().map(t=>({kind:t.kind,state:t.readyState,enabled:t.enabled})),stats:[...((await pc.getStats()).values())].filter(s=>s.type==='inbound-rtp'||s.type==='outbound-rtp')}))); throw e; }}
 await Promise.all([frames(p),frames(q)]);
 for(const page of [p,q]) await page.waitForFunction(async()=>{
   const stats=await pc.getStats();
   return [...stats.values()].some(s=>s.type==='inbound-rtp' && s.kind==='audio' && s.bytesReceived>0);
 });
 console.log('video/audio received');
 await p.fill('#text','Проверка связи'); await p.click('#chat button'); await q.locator('.message').filter({hasText:'Проверка связи'}).waitFor();
 await p.click('#mic'); assert.equal(await p.locator('#mic').getAttribute('aria-pressed'),'true');
 await p.click('#camera'); assert.equal(await p.locator('#camera').getAttribute('aria-pressed'),'true');
 await p.click('#camera'); await p.click('#mic');
 // A third participant is rejected without disturbing the existing call.
 const third=await browser.newContext({permissions:['camera','microphone']}); await third.addInitScript(syntheticMedia); const r=await third.newPage(); await r.goto(p.url()); await r.check('#audioOnly'); await r.click('#join'); try {await r.getByText('В комнате уже два участника.',{exact:true}).waitFor({timeout:15000});} catch(e) {console.log('third:',await r.locator('#error').textContent(),await r.locator('#status').textContent()); throw e;} await third.close();
 console.log('capacity checked');
 await q.click('#leave'); await p.waitForFunction(()=>document.querySelector('#status').textContent.includes('вышел'));
 await q.click('#join'); await Promise.all([connected(p),connected(q)]); await Promise.all([frames(p),frames(q)]);
 // Force signaling loss, exercise automatic reconnect and fresh SDP/ICE.
 await p.evaluate(()=>ws.close()); await p.waitForFunction(()=>document.querySelector('#status').textContent.includes('Переподключаемся')||document.querySelector('#status').textContent.includes('недоступен'));
 await Promise.all([connected(p),connected(q)]); await Promise.all([frames(p),frames(q)]);
 await p.click('#retry'); await p.waitForFunction(()=>document.querySelector('#status').textContent!=='Вы на связи');
 await Promise.all([connected(p),connected(q)]); await Promise.all([frames(p),frames(q)]);
 await p.screenshot({path:'qa-call.png',fullPage:true});
 assert.deepEqual(failures,[]);
 console.log('PASS: two-way video and inbound audio packets; chat; microphone/camera; room capacity; leave/rejoin; signaling reconnect; manual recovery; no JS exceptions.');
 await browser.close();
})().catch(async e=>{console.error(e);await browser?.close();process.exitCode=1;});
