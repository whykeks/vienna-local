'use strict';
const $=id=>document.getElementById(id);
const token=document.querySelector('meta[name="vienna-token"]').content;
const photo=/\.(jpe?g|png|webp|bmp|gif|tiff?|ico)$/i;
let mode='one',running=false,stopped=false,report=null,previewUrl=null;
const controls=['mode-one','mode-folder','mode-batch','file','folder','level','top'];
let batch={state:'idle'}, batchTimer=null;
const batchActive=()=>['choosing','scanning','running','stopping'].includes(batch.state);
function chosen(){
  if(mode==='batch')return [];
  return mode==='one' ? Array.from($('file').files) :
    Array.from($('folder').files).filter(f=>photo.test(f.name) && !f.name.startsWith('._'))
    .sort((a,b)=>a.webkitRelativePath.localeCompare(b.webkitRelativePath));
}
function sync(){
  const background=mode==='batch';
  $('start').textContent=background?'Выбрать папку и запустить':'Классифицировать';
  $('start').disabled=background?batchActive():running||!chosen().length;
  $('export').hidden=background;
  $('export').disabled=!report||!report.results.length;
  $('cancel').hidden=background?!['scanning','running','stopping'].includes(batch.state):!running;
  $('cancel').disabled=background&&batch.state==='stopping';
  controls.forEach(id=>$(id).disabled=running||(background&&batchActive()&&['level','top'].includes(id)));
}
function pick(newMode){
  if(running)return;
  mode=newMode;
  $('mode-one').setAttribute('aria-pressed',mode==='one');
  $('mode-folder').setAttribute('aria-pressed',mode==='folder');
  $('file-wrap').hidden=mode!=='one';
  $('folder-wrap').hidden=mode!=='folder';
  $('mode-batch').setAttribute('aria-pressed',mode==='batch');
  $('batch-help').hidden=mode!=='batch';
  if(mode==='batch'){
    reset();
    showBatch();
    pollBatch();
  }else selection();
}
function reset(){
  report=null;
  $('results').replaceChildren();
  $('results-panel').hidden=true;
  $('preview').hidden=true;
  $('preview').removeAttribute('src');
  $('progress').hidden=true;
  if(previewUrl){URL.revokeObjectURL(previewUrl);previewUrl=null;}
}
function selection(){
  reset();
  const files=chosen();
  $('status').textContent=files.length ? (mode==='one'? files[0].name : 'Изображений в папке: '+files.length) :
    (mode==='one'?'Выберите изображение.':'Выберите папку с изображениями.');
  if(mode==='one'&&files.length){
    previewUrl=URL.createObjectURL(files[0]);
    $('preview').src=previewUrl;
    $('preview').hidden=false;
    $('results-panel').hidden=false;
  }
  sync();
}
function elem(tag,text,cls){
  const n=document.createElement(tag); n.textContent=text;
  if(cls)n.className=cls; return n;
}
function render(row){
  const box=elem('details','','item');
  box.open=mode==='one';
  box.append(elem('summary',row.file+' · '+row.predictions.map(p=>p.status==='ok'?p.classes.length+' кодов':'ошибка').join(' / ')));
  function renderCodes(){
    if(box.querySelector('.compare-grid'))return;
    const grid=elem('div','','compare-grid');
    for(const prediction of row.predictions){
      const section=elem('div','','prediction');
      section.append(elem('h3',prediction.name));
      if(prediction.error)section.append(elem('p',prediction.error,'error'));
      if(prediction.status==='ok'){
        section.append(elem('small',(prediction.elapsed_ms/1000).toFixed(1)+' с · '+prediction.classes.length+' кодов'));
        if(!prediction.classes.length)section.append(elem('p','Подходящие коды не предложены.'));
      }
      const list=elem('ol','');
      for(const c of prediction.classes){
        const li=elem('li','');
        li.append(elem('span',c.code,'code'),document.createTextNode('  '+c.title+(c.auxiliary?' · вспомогательный':'')+(c.score==null?'':' · '+c.score.toFixed(3))));
        if(c.path.length>1)li.append(elem('small',c.path.slice(0,-1).join(' › ')));
        if(c.applies_to.length)li.append(elem('small','Связан с основными кодами: '+c.applies_to.join(', ')));
        for(const note of c.notes)li.append(elem('small',note));
        list.append(li);
      }
      if(list.childElementCount)section.append(list);
      if(prediction.details?.length){
        const details=elem('details','');
        details.append(elem('summary','Детали изображения · '+prediction.details.length));
        const items=elem('ul','');
        for(const detail of prediction.details){
          const item=elem('li',detail.object);
          const attributes=[detail.position,detail.shape,detail.colors,detail.features].filter(Boolean);
          if(attributes.length)item.append(elem('small',attributes.join(' · ')));
          if(detail.interpretation)item.append(elem('small','Возможная трактовка — '+detail.interpretation));
          items.append(item);
        }
        details.append(items);
        section.append(details);
      }
      grid.append(section);
    }
    box.append(grid);
  }
  if(box.open)renderCodes();
  else box.addEventListener('toggle',()=>{if(box.open)renderCodes();});
  $('results').append(box); $('results-panel').hidden=false;
}
function showBatch(){
  if(mode!=='batch')return;
  const {state,total,done,saved,skipped,failed,current,error,last_error}=batch;
  const labels={idle:'Выберите папку.',choosing:'Выберите папку в окне Windows.',
    scanning:'Поиск изображений в папке и подпапках.',running:'Обработка',
    stopping:'Остановка после текущего файла',complete:total?'Готово':'Изображения не найдены',
    cancelled:'Остановлено',error:'Обработка прервана'};
  const counts=total?done+'/'+total+' · JSON сохранено: '+saved+' · пропущено: '+skipped+' · ошибок: '+failed:'';
  $('status').textContent=[labels[state],counts,current,error||last_error].filter(Boolean).join(' · ');
  $('progress').hidden=!batchActive()&&!total;
  $('progress').max=total||1;
  if(batchActive()&&!total)$('progress').removeAttribute('value');
  else $('progress').value=done||0;
  sync();
}
async function batchRequest(path,method='GET'){
  const response=await fetch('/api/batch'+path,{method,headers:{'X-Vienna-Token':token}});
  const result=await response.json();
  if(!response.ok)throw Error(result.error||'Фоновая обработка недоступна.');
  return result;
}
async function pollBatch(restore=false){
  clearTimeout(batchTimer);
  try{
    batch=await batchRequest('');
    if(restore&&batchActive()&&mode==='one'&&!running&&!chosen().length){
      pick('batch');
      return;
    }
    showBatch();
    if(batchActive())batchTimer=setTimeout(pollBatch,1000);
  }catch(error){
    if(mode==='batch')$('status').textContent=error.message;
    if(batchActive())batchTimer=setTimeout(pollBatch,3000);
  }
}
async function startBatch(){
  if(batchActive()||!$('top').reportValidity())return;
  clearTimeout(batchTimer);
  batch={state:'choosing'};
  showBatch();
  const options=new URLSearchParams({top:$('top').value,level:$('level').value});
  try{
    batch=await batchRequest('/start?'+options,'POST');
    showBatch();
    pollBatch();
  }catch(error){
    batch={state:'error',error:error.message};
    showBatch();
  }
}
async function stopBatch(){
  try{
    batch=await batchRequest('/stop','POST');
    showBatch();
    pollBatch();
  }catch(error){
    $('status').textContent=error.message;
  }
}
async function classify(){
  const files=chosen();
  if(running||!files.length||!$('top').reportValidity())return;
  selection();
  const top=Number($('top').value),level=$('level').value;
  const engines=['qwen'];
  running=true; stopped=false; sync();
  $('progress').hidden=false; $('progress').max=files.length; $('progress').value=0;
  $('status').textContent='Подготовка. В первый раз модель загружается на компьютер.';
  let info;
  try{
    const response=await fetch('/api/info');
    if(!response.ok)throw Error('Сервис недоступен.');
    info=await response.json();
  }catch(e){running=false;sync();$('status').textContent='Не удалось подключиться к локальному сервису.';return;}
  report={schema_version:2,created_at:new Date().toISOString(),mode,taxonomy:{file:info.source,sha256:info.sha256},
    models:engines.map(id=>({engine:id,...info.models[id]})),level,top_k:top,total_files:files.length,state:'running',results:[]};
  let failures=0,broken=false;
  const disabled={};
  for(const file of files){
    if(stopped||broken)break;
    const rel=mode==='folder'?(file.webkitRelativePath||file.name):file.name;
    const row={file:rel,status:'ok',predictions:[]};
    for(const engine of engines){
      const entry={engine,...info.models[engine],status:'ok',classes:[]};
      row.predictions.push(entry);
      if(disabled[engine]){entry.status='error';entry.error=disabled[engine];continue;}
      $('status').textContent=report.results.length+'/'+files.length+' · '+rel+' · '+entry.name;
      try{
        const response=await fetch('/api/classify?'+new URLSearchParams({top,level,model:engine}),{
          method:'POST',headers:{'Content-Type':'application/octet-stream','X-Vienna-Token':token},body:file});
        const result=await response.json();
        if(!response.ok){
          if(![413,422].includes(response.status))disabled[engine]=result.error||'Модель недоступна.';
          throw Error(result.error||'Не удалось обработать файл.');
        }
        const {width,height,...prediction}=result;
        row.width=width;row.height=height;
        Object.assign(entry,prediction);
      }catch(error){entry.status='error';entry.error=error.message;}
    }
    const ok=row.predictions.filter(p=>p.status==='ok');
    row.status=ok.length===engines.length?'ok':ok.length?'partial':'error';
    if(row.status!=='ok')failures++;
    report.results.push(row); render(row); sync();
    $('progress').value=report.results.length;
    broken=engines.every(id=>disabled[id]);
  }
  report.state=broken?'error':(stopped&&report.results.length<files.length?'stopped':failures?'complete_with_errors':'complete');
  $('status').textContent=(report.state==='error'?'Обработка прервана из-за ошибки модели. ':report.state==='stopped'?'Остановлено. ':'Готово. ')+
    'Обработано: '+report.results.length+' из '+files.length+'. Файлов с ошибками: '+failures+'.';
  running=false;sync();
}
function download(){
  if(!report?.results.length)return;
  const data={...report,exported_at:new Date().toISOString(),processed_files:report.results.length};
  const link=document.createElement('a');
  const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)+'\n'],{type:'application/json;charset=utf-8'}));
  link.href=url;link.download='vienna-'+new Date().toISOString().slice(0,10)+'.json';
  document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),2000);
}
$('mode-one').onclick=()=>pick('one');
$('mode-folder').onclick=()=>pick('folder');
$('mode-batch').onclick=()=>pick('batch');
$('file').onchange=selection;
$('folder').onchange=selection;
$('start').onclick=()=>mode==='batch'?startBatch():classify();
$('cancel').onclick=()=>{
  if(mode==='batch'){stopBatch();return;}
  stopped=true;
  $('status').textContent='Остановка после текущего изображения…';
};
$('export').onclick=download;
sync();
pollBatch(true);
