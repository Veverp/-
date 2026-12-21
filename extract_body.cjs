// Offline preprocessing uses precisely the same web tracker as the live camera.
const {chromium}=require('playwright');
const fs=require('node:fs'),path=require('node:path');
let browser;
(async()=>{
const folder=path.join(__dirname,'gestures/slovo_cache/body_points');fs.mkdirSync(folder,{recursive:true});
const manifest=JSON.parse(fs.readFileSync(path.join(__dirname,'gestures/slovo_cache/body_manifest.json'),'utf8'));
const queue=manifest.filter(s=>!fs.existsSync(path.join(folder,s.id+'.json')));let index=0,done=manifest.length-queue.length;
browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,args:['--autoplay-policy=no-user-gesture-required']});
await Promise.all(Array.from({length:4},async()=>{
 const page=await browser.newPage();await page.goto('http://127.0.0.1:8003/lab');
 await page.evaluate(async()=>{window.tracker=await (await import('/static/body-tracker.js')).createTracker();window.stamp=1;});
 while(index<queue.length){
  const sample=queue[index++];
  const record=await page.evaluate(async sample=>{
    const frames=[],times=[];let aspect=1;
    for(let i=0;i<16;i++){
      const response=await fetch('/api/dev/body-frame/'+sample.id+'/'+i);
      if(!response.ok)throw Error('Missing decoded frame '+sample.id+' '+i);
      const image=await createImageBitmap(await response.blob());
      const result=window.tracker.detect(image,window.stamp+=160);frames.push(result.row);times.push(2.5*i/15);aspect=result.aspect;image.close();
    }
    return {...sample,schema:3,frames,times,aspect,source:'Slovo video re-extracted hands+pose 0.10.21'};
  },sample);
  fs.writeFileSync(path.join(folder,sample.id+'.json'),JSON.stringify(record));done++;
  if(done%20===0)console.log(`Extracted ${done}/${manifest.length}`);
 }
 await page.close();
}));
await browser.close();console.log('Body extraction complete');
})().catch(async e=>{console.error(e);await browser?.close();process.exitCode=1;});
