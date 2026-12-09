import {WordStream} from '/static/word-stream.js';
const $=id=>document.getElementById(id);
let detector,stream,running=false,busy=false,frames=[],times=[],collecting=false,origin=0,lastSample=-1;
let vocabulary=[],samples=[],modelAvailable=false,modelReady=false;
let liveAspect=1,lastDetection=-Infinity,lastAnchorState=null;
let auto=false,autoTimer,autoBusy=false,autoGeneration=0,liveFrames=[],liveTimes=[],lastLive=-1;
let predictController=null;
const wordStream=new WordStream();
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const edges=[[0,1],[1,2],[2,3],[3,4],[0,5],[5,6],[6,7],[7,8],[5,9],[9,10],[10,11],[11,12],[9,13],[13,14],[14,15],[15,16],[13,17],[0,17],[17,18],[18,19],[19,20]];
function controls(){
  $('start').parentElement.hidden=running;
  $('start').disabled=running||busy;
  $('stop').hidden=!running;
  $('stop').disabled=!running||busy;
  $('record').disabled=!running||busy||auto;
  $('predict').disabled=!running||busy||!modelReady||auto;
  $('autoStart').disabled=!running||busy||!modelReady||auto;
  $('autoStart').hidden=auto;
  $('autoStop').disabled=!auto;
  $('autoStop').hidden=!auto;
  $('clearText').disabled=!$('transcript').textContent&&!$('result').textContent;
  $('undo').disabled=$('export').disabled=busy||!samples.length;
  for(const id of ['label','signer','importWords','wordfile'])$(id).disabled=busy;
}
function counts(){ $('counts').replaceChildren(); for(const v of vocabulary){const p=document.createElement('p');p.textContent=`${v.word}: ${samples.filter(s=>s.label===v.id && s.signer===$('signer').value.trim()).length}`;$('counts').append(p);}controls(); }
async function init(){
  try{
    const response=await fetch('/api/gestures/vocabulary');
    if(!response.ok)throw Error('Не удалось загрузить словарь');
    vocabulary=await response.json();
    $('label').replaceChildren(...vocabulary.map(v=>new Option(v.word,v.id)));
    counts();
    const status=await fetch('/api/gestures/status');
    if(!status.ok)throw Error('Не удалось проверить модель');
    const info=await status.json();
    modelAvailable=info.available&&info.schema===3;
    if(modelAvailable)await prepareModel();
    else $('autoStatus').textContent='Модель недоступна';
  }catch(e){$('error').textContent=e.message;}
}
function vector(result){return result.row;}
function loop(){
  if(!running)return;
  const video=$('video'),now=performance.now();
  if(video.readyState>=2 && video.currentTime!==lastSample && now-lastDetection>=60){
    lastSample=video.currentTime;lastDetection=now;
    try{
      const result=detector.detect(video,now);liveAspect=result.aspect;
      if(auto && now-lastLive>=60){lastLive=now;liveFrames.push(vector(result));liveTimes.push(now/1000);while(liveTimes.length&&now/1000-liveTimes[0]>2.7){liveTimes.shift();liveFrames.shift();}}
      const canvas=$('overlay');if(canvas.width!==video.videoWidth||canvas.height!==video.videoHeight){canvas.width=video.videoWidth;canvas.height=video.videoHeight;}
      const c=canvas.getContext('2d');c.clearRect(0,0,canvas.width,canvas.height);
      const line=(a,b)=>{c.beginPath();c.moveTo(a.x*canvas.width,a.y*canvas.height);c.lineTo(b.x*canvas.width,b.y*canvas.height);c.stroke();};
      for(const hand of result.landmarks){c.strokeStyle='#52f0b5';c.lineWidth=3;for(const [a,b] of edges)line(hand[a],hand[b]);c.fillStyle='#ffce66';for(const point of hand){c.beginPath();c.arc(point.x*canvas.width,point.y*canvas.height,4,0,Math.PI*2);c.fill();}}
      if(result.pose){c.strokeStyle='#73bfff';c.lineWidth=3;for(const [a,b] of [[2,5],[11,12],[11,13],[12,14]])if(result.pose[a].visibility>=.4&&result.pose[b].visibility>=.4)line(result.pose[a],result.pose[b]);
        if(result.bodyValid){const eye={x:(result.pose[2].x+result.pose[5].x)/2,y:(result.pose[2].y+result.pose[5].y)/2};c.fillStyle='#ff77dd';c.beginPath();c.arc(eye.x*canvas.width,eye.y*canvas.height,7,0,Math.PI*2);c.fill();}}
      if(!busy&&!collecting&&result.bodyValid!==lastAnchorState){$('status').textContent=result.bodyValid?'Камера включена':'Держите глаза и оба плеча в кадре';lastAnchorState=result.bodyValid;}
      if(collecting&&(!times.length||(now-origin)/1000-times.at(-1)>=.055)){frames.push(vector(result));times.push((now-origin)/1000);$('progress').value=Math.min(100,(now-origin)/25);}
    }catch(e){$('error').textContent='Ошибка отслеживания: '+e.message;stop();}
  }
  if(running)requestAnimationFrame(loop);
}
$('start').onclick=async()=>{
  busy=true;controls();$('error').textContent='';$('status').textContent='Загружаю камеру:';
  let localStream=null;
  let localDetector=null;
  try{
    if(!navigator.mediaDevices?.getUserMedia)throw Error('Нужен localhost или HTTPS');
    const {createTracker}=await import('/static/body-tracker.js');localDetector=await createTracker();
    localStream=await navigator.mediaDevices.getUserMedia({video:{width:{ideal:640},height:{ideal:480},frameRate:{ideal:24}},audio:false});
    detector=localDetector;
    stream=localStream;
    $('video').srcObject=stream;await $('video').play();running=true;lastSample=-1;lastDetection=-Infinity;lastAnchorState=null;
    stream.getVideoTracks()[0].onended=()=>{stop();$('error').textContent='Камера отключилась. Перезапусти по кнопке.';};
    $('status').textContent='Наведи руки, плечи и кисти в кадр.';loop();
  }catch(e){
    localStream?.getTracks().forEach(t=>t.stop());
    if(localDetector && localDetector!==detector) localDetector.close();
    stop();
    $('status').textContent='Не удалось запустить камеру';
    $('error').textContent=e.message;
  }
  finally{busy=false;controls();}
};
function stop(){
  stopAuto();
  running=false;
  collecting=false;
  predictController?.abort();
  predictController=null;
  stream?.getTracks().forEach(t=>t.stop());
  stream=null;
  $('video').srcObject=null;
  const canvas=$('overlay');
  canvas.getContext('2d').clearRect(0,0,canvas.width,canvas.height);
  detector?.close();
  detector=null;
  $('status').textContent='Держите лицо, плечи и руки в кадре.';
  controls();
}
$('stop').onclick=stop;
async function capture(){for(let n=3;n>0;n--){$('status').textContent=`Приготовьтесь: ${n}`;await sleep(1000);if(!running)throw Error('Запись прервана');}frames=[];times=[];origin=performance.now();collecting=true;$('progress').hidden=false;$('progress').value=0;$('status').textContent='Показывайте жест…';try{await sleep(2500);}finally{collecting=false;$('progress').hidden=true;}$('progress').value=100;if(!running||frames.length<10)throw Error('Слишком мало кадров. Закройте тяжёлые вкладки и повторите.');return {schema:3,aspect:liveAspect,id:crypto.randomUUID(),signer:$('signer').value.trim(),label:$('label').value,frames,times,source:'mediapipe-hands-pose-0.10.21',created:new Date().toISOString()};}
async function action(predictMode){if(!predictMode&&!/^[a-zA-Z0-9_-]{1,40}$/.test($('signer').value.trim())){$('error').textContent='Нужен ID исполнителя: латинские буквы, цифры, тире или подчёркивание.';return;}busy=true;controls();$('error').textContent='';if(predictMode)$('result').textContent='';try{const sample=await capture();const coverage=sample.frames.filter(f=>f[126]||f[127]).length/sample.frames.length;const bodyCoverage=sample.frames.filter(f=>[2,5,11,12].every(i=>f[131+i*4]>=.4)).length/sample.frames.length;if(!predictMode&&bodyCoverage<.6)throw Error('Не видно плеч, нужен кадр по грудь и руки в кадре. Повтори запись.');if(!predictMode && sample.label!=='__none__' && coverage<0.3)throw Error('В записи почти не видно рук. Повтори пример.');if(predictMode){$('status').textContent='Распознаю:';predictController?.abort();predictController=new AbortController();const response=await fetch('/api/gestures/predict',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(sample),signal:AbortSignal.any([predictController.signal,AbortSignal.timeout(120000)])});const result=await response.json();if(!response.ok)throw Error(result.detail||'Ошибка сервера');if(!running) return;$('result').textContent=result.accepted?result.word:'Жест не ясен';
  $('status').textContent=result.reason||'Жест записан';
  }else{samples.push(sample);$('status').textContent=`Записан - ${vocabulary.find(v=>v.id===sample.label).word}`;counts();}}catch(e){if(e.name==='AbortError') return;$('error').textContent=e.message;}finally{busy=false;controls();}}
$('record').onclick=()=>action(false);$('predict').onclick=()=>action(true);
$('undo').onclick=()=>{samples.pop();counts();};$('signer').oninput=counts;
$('export').onclick=()=>{const blob=new Blob([JSON.stringify({schema:3,samples})],{type:'application/json'});const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=`rsl-points-${Date.now()}.json`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);$('status').textContent='Записи скачаны';};
window.addEventListener('beforeunload',event=>{if(samples.length){event.preventDefault();event.returnValue='';}});
$('importWords').onclick=async()=>{
  const file=$('wordfile').files[0];
  if(!file){$('importStatus').textContent='Выберите файл .txt или .json.';return;}
  if(file.size>262144){$('importStatus').textContent='Максимум 256 КБ.';return;}
  if(!/\.(txt|json)$/i.test(file.name)){$('importStatus').textContent='Поддерживаются только .txt и .json.';return;}
  busy=true;controls();
  try{
    const text=(await file.text()).replace(/^\uFEFF/,'');
    if(text.includes('\uFFFD'))throw Error('Сохраните файл в кодировке UTF-8 и повторите импорт.');
    const words=/\.json$/i.test(file.name)?JSON.parse(text):text.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
    const response=await fetch('/api/gestures/vocabulary',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(words)});
    const result=await response.json();
    if(!response.ok)throw Error(result.detail||'Не удалось сохранить слова');
    const selected=$('label').value;
    vocabulary=result.vocabulary;$('label').replaceChildren();
    for(const v of vocabulary){const option=document.createElement('option');option.value=v.id;option.textContent=v.word;$('label').append(option);}
    $('label').value=selected;
    $('importStatus').textContent=`Добавлено: ${result.added.length}. Дубликатов: ${result.skipped}.`;
    counts();
  }catch(e){$('importStatus').textContent=e.message;}
  finally{busy=false;controls();}
};
function stopAuto(){
  auto=false;autoGeneration++;clearTimeout(autoTimer);liveFrames=[];liveTimes=[];
  if(modelReady)$('autoStatus').textContent='';
  controls();
}
$('autoStart').onclick=()=>{
  auto=true;autoGeneration++;lastLive=-1;liveFrames=[];liveTimes=[];$('error').textContent='';
  $('result').textContent='';
  $('autoStatus').textContent='Показывайте жесты';
  controls();tickAuto(autoGeneration);
};
$('autoStop').onclick=stopAuto;
$('clearText').onclick=()=>{
  wordStream.clear();
  $('transcript').textContent=$('result').textContent='';
  liveFrames=[];liveTimes=[];
  if(auto){
    clearTimeout(autoTimer);
    tickAuto(++autoGeneration);
  }
  controls();
};
async function prepareModel(){
  $('autoStatus').textContent='Загрузка модели…';
  $('demoModel').disabled=true;
  try{
    const response=await fetch('/api/gestures/warmup',{method:'POST'});
    if(!response.ok)throw Error('Не удалось запустить подготовку модели');
    for(;;){
      const status=await (await fetch('/api/gestures/status')).json();
      if(status.warmup==='ready'){modelReady=true;$('autoStatus').textContent='';break;}
      if(status.warmup==='error')throw Error(status.warmup_error||'Ошибка подготовки модели');
      await sleep(1000);
    }
  }catch(e){$('autoStatus').textContent=e.message;}
  finally{$('demoModel').disabled=!modelReady;controls();}
}
async function loadReferences(){
  try{
    const response=await fetch('/static/slovo_examples/index.json');if(!response.ok)return;
    const references=await response.json();
    for(const item of references){const option=document.createElement('option');option.value=item.url;option.textContent=item.word;$('reference').append(option);}
    $('reference').onchange=()=>{$('referenceVideo').src=$('reference').value;};
    if(references.length)$('referenceVideo').src=references[0].url;
  }catch{}
}
$('demoModel').onclick=async()=>{
  if(auto){$('demoResult').textContent='Остановите распознавание.';return;}
  $('demoModel').disabled=true;$('demoResult').textContent='Проверка…';
  try{
    const response=await fetch('/static/slovo_examples/points.json');if(!response.ok)throw Error('Эталонные записи не найдены');
    const data=await response.json();const results=[];
    for(const index of [0,8,9]){
      const sample=data.samples[index];
      const answer=await fetch('/api/gestures/predict',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(sample)});
      const result=await answer.json();if(!answer.ok)throw Error(result.detail||'Ошибка модели');
      results.push(`${sample.label} → ${result.word}`);$('demoResult').textContent=results.join(' · ');
    }
  }catch(e){$('demoResult').textContent=e.message;}finally{$('demoModel').disabled=false;}
};
async function tickAuto(generation){
  if(!auto||generation!==autoGeneration)return;
  if(liveFrames.length<12 || liveTimes.at(-1)-liveTimes[0]<.8){autoTimer=setTimeout(()=>tickAuto(generation),150);return;}
  if(autoBusy){autoTimer=setTimeout(()=>tickAuto(generation),150);return;}
  autoBusy=true;const started=performance.now();
  try{
    const response=await fetch('/api/gestures/predict',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({schema:3,aspect:liveAspect,frames:liveFrames.slice(),times:liveTimes.slice(),continuous:true}),signal:AbortSignal.timeout(120000)});
    const result=await response.json();if(!response.ok)throw Error(result.detail||'Ошибка распознавания');
    if(!auto||generation!==autoGeneration)return;
    wordStream.push(result,performance.now());$('transcript').textContent=wordStream.words.join(' ');
    $('transcript').scrollTop=$('transcript').scrollHeight;
    $('autoStatus').textContent=result.reason||'Показывайте жесты';
    $('clearText').disabled=!$('transcript').textContent;
  }catch(e){if(auto&&generation===autoGeneration){$('error').textContent=e.message;stopAuto();}}
  finally{autoBusy=false;if(auto&&generation===autoGeneration)autoTimer=setTimeout(()=>tickAuto(generation),Math.max(30,350-(performance.now()-started)));}
}
$('examples').addEventListener('toggle',()=>{
  if(!$('examples').open)$('referenceVideo').pause();
});
init();
loadReferences();
