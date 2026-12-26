const esc=escapeText;
const demo=['orders','payments','inventory','accounts'].map(host=>({source:'example:'+host,host}));
let repos=[], edges=[], missing=[], mode='services', focusRepo=-1, isDemo=true;
let selectedFile=null, inputs=[], generation=0;
let links=[];
const fileCache=new Map();
const count=(n,word)=>n+' '+word+(n===1?'':'s');
document.querySelectorAll('[data-icon]').forEach(el=>el.insertAdjacentHTML('afterbegin',icon(el.dataset.icon)));
document.querySelectorAll('[data-close]').forEach(el=>el.onclick=()=>el.closest('dialog').close());

async function request(url,body) {
  const res=await fetch('/architecture/'+url,body?{
    method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)
  }:{});
  const data=await res.json();
  if(!res.ok) throw new Error(typeof data.detail==='string'?data.detail:'Check the source URL and host.');
  return data;
}

function openSetup(){
  $('urls').value=isDemo?'':inputs.map(i=>i.source).join('\n');
  $('formError').textContent='';
  renderHosts();
  $('setup').showModal();
}
function sources(){
  return [...new Set($('urls').value.split(/[\s,]+/).filter(Boolean).map(url=>url.replace(/\/$/,'').replace(/\.git$/,'')))];
}
function renderHosts(){
  const old=new Map([...$('hosts').querySelectorAll('input')].map(el=>[el.dataset.source,el.value]));
  $('hosts').innerHTML=sources().slice(0,8).map(source=>{
    const name=source.split('/').pop();
    const host=old.get(source)??inputs.find(i=>i.source===source)?.host??name;
    return `<label>${esc(name)}<input required maxlength="253" data-source="${esc(source)}" value="${esc(host)}" aria-label="HTTP host for ${esc(name)}"></label>`;
  }).join('');
}
$('urls').oninput=renderHosts;
$('add').onclick=openSetup;
$('restore').onclick=()=>load(demo,true);
$('form').onsubmit=e=>{
  e.preventDefault();
  const fields=[...$('hosts').querySelectorAll('input')];
  const items=fields.map(el=>({source:el.dataset.source,host:el.value.trim().toLowerCase()}));
  if(!items.length||sources().length>8||items.some(i=>!/^https:\/\/github\.com\/[\w-]+\/[\w.-]+$/.test(i.source))){
    $('formError').textContent='Enter 1–8 public GitHub repository URLs.';return;
  }
  if(items.some(i=>!/^\w[\w.-]*(:\d{1,5})?$/.test(i.host)||Number(i.host.split(':')[1])>65535)){
    $('formError').textContent='Use a hostname and optional port without the scheme or path.';return;
  }
  $('setup').close();
  load(items,false);
};
function notice(message){
  $('notice').textContent=message;
  $('notice').hidden=!message;
}
async function load(items,example){
  const token=++generation;
  lastPull=null;
  $('files').classList.remove('open');
  resetGuide();
  links=[];
  inputs=items; isDemo=example;
  const initialReview=token===1 && location.hash.startsWith('#impact/') && location.hash.slice(8);
  $('prImpact').hidden=true;
  $('restore').hidden=example;
  setView('loading');
  $('sourceView').hidden=true;
  $('reader').replaceChildren();
  $('overview').disabled=true;
  $('query').value='';
  $('issues').hidden=true;
  $('focus').innerHTML='';
  $('services').disabled=$('modules').disabled=true;
  $('tree').innerHTML=$('scene').innerHTML=$('details').innerHTML=$('totals').innerHTML=$('legend').innerHTML='';
  graph=null; repos=[]; edges=[]; missing=[]; fileCache.clear(); selectedFile=null;
  focusRepo=-1;mode='services';
  notice('');
  $('loading').hidden=false;
  $('loading').querySelector('span').textContent='Reading source files…';
  const loaded=await Promise.allSettled(items.map(async item=>{
    const result=await request('scan',{source:item.source});
    if(token!==generation) return;
    repos.push({...result,host:item.host});
    renderTree();
    $('loading').querySelector('span').textContent=`Read ${repos.length} of ${items.length} repositories…`;
  }));
  if(token!==generation)return;
  const errors=[];
  loaded.forEach((r,i)=>{if(r.status==='rejected')errors.push(items[i].source+' — '+r.reason.message);});
  repos.sort((a,b)=>items.findIndex(i=>i.source===a.source)-items.findIndex(i=>i.source===b.source));
  renderTree();
  if(!repos.length){
    $('loading').hidden=true;
    notice(errors.join(' · '));
    $('restore').hidden=false;
    $('tree').innerHTML='<p class="empty">Check the URL or open the demo to try a local project.</p>';
    return;
  }
  try{
    const result=await request('map',{services:repos.map(({id,host})=>({id,host}))});
    if(token!==generation)return;
    edges=result.edges; missing=result.unresolved;
    links=[...edges,...result.local];
    startGuide(result.provider);
  }catch(error){if(token!==generation)return;errors.push(error.message);}
  const issues=missing.length+repos.reduce((n,r)=>n+r.warnings.length,0);
  $('issues').hidden=!issues;
  $('issues').innerHTML=icon('alert')+count(issues,'note');
  notice(errors.join(' · '));
  $('loading').hidden=true;
  $('overview').disabled=false;
  $('services').disabled=$('modules').disabled=!repos.some(r=>r.files.some(p=>p.endsWith('.py')));
  if(repos.length===1 && !edges.length)mode='modules';
  $('prImpact').hidden=!example;
  if(!$('backWorkspace').hidden){$('prImpact').hidden=false;return;}
  const initialPull=token===1 && pullFromHash();
  if(initialPull)openPull(initialPull);
  else if(example && initialReview)openReview(initialReview);
  else showOverview();
}

function renderTree(){
  const query=$('query').value.toLowerCase();
  const tree=$('tree');
  const closed=new Set([...tree.querySelectorAll('details:not([open])')].map(d=>d.dataset.key));
  function branch(key,text,content,open){
    return `<details data-key="${esc(key)}" ${open?'open':''}><summary>${icon('down',13)}${text}</summary>${content}</details>`;
  }
  function directory(files,depth,i,prefix){
    const dirs=new Map(), leaves=[];
    for(const path of files){
      const parts=path.split('/');
      if(parts.length===depth+1)leaves.push(path);
      else{
        const folder=parts[depth];
        if(!dirs.has(folder))dirs.set(folder,[]);
        dirs.get(folder).push(path);
      }
    }
    return [...dirs].map(([name,children])=>{
      const key=prefix+'/'+name;
      return branch(key,icon('folder')+esc(name),directory(children,depth+1,i,key),
        query || (depth<1&&!closed.has(key)));
    }).join('')+leaves.map(path=>`<button class="file" title="${esc(path)}" data-repo="${i}" data-path="${esc(path)}">${icon('file',15)}<span class="ellipsis">${esc(path.split('/').pop())}</span></button>`).join('');
  }
  tree.innerHTML=repos.map((r,i)=>{
    const files=r.files.filter(p=>p.toLowerCase().includes(query));
    if(!files.length)return '';
    const title=`<span class="repoIcon" style="${colors(i)}">${icon('repo',17)}</span><span class="ellipsis" title="${esc(r.source)}">${esc(r.name)}</span><small>${r.commit?r.commit.slice(0,7):files.length}</small>`;
    return branch(r.id,title,directory(files,0,i,r.id),query||!closed.has(r.id));
  }).join('')||'<p class="empty">No matching files</p>';
  $('totals').textContent=count(repos.length,'repo')+' · '+count(repos.reduce((n,r)=>n+r.files.length,0),'indexed file');
  markFile();
}
function markFile(){
  for(const el of $('tree').querySelectorAll('.file'))el.classList.toggle('selected',
    selectedFile?.repo===+el.dataset.repo&&selectedFile.path===el.dataset.path);
}
$('tree').onclick=e=>{
  const file=e.target.closest('.file');
  if(file){$('files').classList.remove('open');showSource(+file.dataset.repo,{path:file.dataset.path});}
};
$('query').oninput=renderTree;
$('collapse').onclick=()=>{
  const folders=[...$('tree').querySelectorAll('details')];
  const open=!folders.some(d=>d.open);
  folders.forEach(d=>d.open=open);
  $('collapse').title=open?'Collapse all':'Expand all';
  $('collapse').setAttribute('aria-label',$('collapse').title);
};
$('filesToggle').onclick=()=>$('files').classList.toggle('open');
$('reader').addEventListener('click',()=>$('files').classList.remove('open'));
$('canvas').addEventListener('click',()=>$('files').classList.remove('open'));
$('services').onclick=()=>{mode='services';focusRepo=-1;showMap();};
$('modules').onclick=()=>{mode='modules';showMap();};
$('focus').onchange=()=>{focusRepo=+$('focus').value;showMap();};

function showMap(file,preferred){
  if(!repos.length)return;
  setView(mode);
  const modules=mode==='modules';
  if(modules&&focusRepo<0)focusRepo=0;
  $('focus').innerHTML=(modules?'':'<option value="-1">All services</option>')+
    repos.map((r,i)=>`<option value="${i}">${esc(r.name)}</option>`).join('');
  $('focus').value=focusRepo;
  $('focus').hidden=repos.length===1;
  $('services').classList.toggle('active',!modules);
  $('modules').classList.toggle('active',modules);
  const nodes=[], groups=[];
  function add(from,to,title,item){
    let group=groups.find(g=>g.from===from&&g.to===to);
    if(!group){group={from,to,title,items:[]};groups.push(group);}
    group.items.push(item);
  }
  if(modules){
    const i=focusRepo, repo=repos[i];
    const entry=repo.imports.find(link=>/(^|\/)main\.py$/i.test(link.source.path));
    const center=file||entry?.source.path||repo.imports[0]?.source.path||repo.files.find(p=>p.endsWith('.py'))||repo.files[0];
    const local=links.filter(e=>e.kind!=='http'&&e.source===i&&(e.call.path===center||e.handler.path===center));
    const paths=[...new Set([center,...(preferred?[preferred.handler.path]:[]),...local.flatMap(e=>[e.call.path,e.handler.path])])];
    const visible=new Set(paths.slice(0,8));
    for(const path of visible){
      nodes.push({id:path,name:path.split('/').pop(),title:path,color:i,icon:'file',
        info:path.includes('/')?path.slice(0,path.lastIndexOf('/')):'Repository root',
        open:()=>{showMap(path);openFile(i,{path});}});
    }
    for(const e of local){
      const from=e.call.path,to=e.handler.path;
      if(visible.has(from)&&visible.has(to))
        add(from,to,from+' → '+to,{...e,method:e.kind});
    }
    $('legend').textContent=paths.length>8?'8 of '+paths.length+' modules':count(groups.reduce((n,g)=>n+g.items.length,0),'link');
  }else{
    const visible=new Set();
    for(const e of edges){
      if(focusRepo>=0 && focusRepo!==e.source && focusRepo!==e.target)continue;
      visible.add(e.source);visible.add(e.target);
      add(e.source,e.target,repos[e.source].name+' → '+repos[e.target].name+' '+e.call.method+' '+e.handler.route,{...e,method:e.call.method});
    }
    repos.forEach((r,i)=>{
      if(focusRepo>=0&&i!==focusRepo&&!visible.has(i))return;
      nodes.push({id:i,name:r.name,title:r.source+' · '+r.host,icon:symbol(r.name),color:i,
        info:count(r.routes.length,'route')+'  ·  '+count(r.files.length,'file'),open:()=>inspectService(i)});
    });
    $('legend').innerHTML='<i></i>'+count(groups.reduce((n,g)=>n+g.items.length,0),'HTTP call')+(isDemo?' · Demo':'');
  }
  graph={nodes,groups};zoom=1;
  $('viewport').scrollTo(0,0);
  const target=preferred&&groups.find(g=>g.items.some(e=>e.id===preferred.id));
  if(target)selectGroup(target,target.items.findIndex(e=>e.id===preferred.id));
  else if(groups.length)selectGroup(groups[0]);
  else if(modules)openFile(focusRepo,{path:nodes[0].id});
  else inspectService(focusRepo<0?0:focusRepo);
  draw();
}

function syntax(line){
  return line.split(/("[^"]*"|'[^']*'|#.*$|\b(?:def|class|async|await|if|in|from|import|return|as|with|raise|else|for|True|False|None)\b|\b\w+(?=\())/g)
    .map((part,i)=>{
      if(i%2===0)return esc(part);
      const type=part.startsWith('#')?'comment':/^["']/.test(part)?'string':
        line.includes(part+'(')?'fn':'keyword';
      return `<span class="${type}">${esc(part)}</span>`;
    }).join('');
}
async function pane(container,i,site,label,fn=''){
  const repo=repos[i], path=site.path;
  const start=site.line||1, end=site.end||start;
  const url=repo.commit?repo.source+'/blob/'+repo.commit+'/'+path.split('/').map(encodeURIComponent).join('/')+'#L'+start+'-L'+end:'';
  const location=esc(path)+(site.line?' · L'+start+(end!==start?'–'+end:''):'');
  container.innerHTML=`<div class="paneTitle"><span>${esc(label)}</span>${esc(repo.name)} <span class="ellipsis">${esc(fn)}</span></div>
    ${url?`<a href="${esc(url)}" target="_blank" rel="noopener" class="path">${location}${icon('link',13)}</a>`:`<div class="path">${location}</div>`}
    <div class="code">Loading…</div>`;
  const code=container.querySelector('.code');
  const key=repo.id+'/'+path;
  try{
    if(!fileCache.has(key))fileCache.set(key,request(repo.id+'/file?path='+encodeURIComponent(path)));
    const {text}=await fileCache.get(key);
    if(!container.isConnected)return;
    const lines=text.split(/\r\n?|\n/);
    const first=label==='File'?1:Math.max(1,start-4);
    const last=label==='File'?lines.length:Math.min(lines.length,end+10);
    code.innerHTML=lines.slice(first-1,last).map((line,j)=>{
      const n=j+first;
      return `<div class="${site.line&&n>=start&&n<=end?'highlight':''}"><b>${n}</b>${syntax(line)}</div>`;
    }).join('');
    requestAnimationFrame(()=>{code.scrollTop=Math.max(0,(start-first-1)*21);});
  }catch(error){fileCache.delete(key);code.textContent=error.message;}
}
function details(html){
  const area=$('details');
  area.hidden=false;
  area.innerHTML=html;
  area.scrollTop=0;
  selectedFile=null;markFile();
}
function openFile(i,site){
  if(!$('reader').hidden){showSource(i,site);return;}
  if(mode==='modules' && graph && (!graph.nodes.some(n=>n.id===site.path)||i!==focusRepo)){
    focusRepo=i;
    showMap(site.path);
  }
  if(graph){graph.selected=null;graph.selectedNode=mode==='modules'?site.path:i;draw();}
  details(`<div class="inspectHead"><h2>Source file</h2>
    <button id="relate">${icon('layers')}Modules</button><button id="fileImpact">${icon('impact')}Change impact</button></div><div class="panes"><div class="pane"></div></div>`);
  selectedFile={repo:i,path:site.path};markFile();
  $('relate').hidden=$('fileImpact').hidden=!site.path.endsWith('.py');
  $('relate').onclick=()=>{mode='modules';focusRepo=i;showMap(site.path);};
  $('fileImpact').onclick=()=>runTrail({repo:i,path:site.path},true);
  pane($('details').querySelector('.pane'),i,site,'File');
}
function selectGroup(group,index=0){
  graph.selected=group;graph.selectedNode=null;
  draw();
  const item=group.items[index], http=mode==='services';
  const options=group.items.map((e,i)=>`<option value="${i}">${esc(e.method)} ${esc(e.handler.route||e.call.path)} · L${e.call.line}</option>`).join('');
  const prefix=item.handler.via||[];
  const localLabel={call:'Python call',import:'Python import',depends:'FastAPI Depends'};
  const meta=http?`<span class="badge ${item.method==='POST'?'post':''}">${esc(item.method)}</span><span class="ellipsis">${esc(item.handler.route)}</span>`:localLabel[item.kind];
  details(`<div class="inspectHead"><div class="endpoint">${meta}</div>
    <span class="sub">${http?esc(repos[item.source].name)+' → '+esc(repos[item.target].name):esc(item.call.path)+' → '+esc(item.handler.path)}</span>
    ${group.items.length>1?`<select id="calls" aria-label="Choose call site">${options}</select>`:''}
    ${prefix.length?'<button id="via">Route prefixes</button>':''}
    <button id="explainLink">${icon('guide')}Explain</button></div>
    <div class="panes"><div class="pane"></div><div class="pane"></div></div>`);
  $('explainLink').onclick=()=>explainLink(item);
  if($('calls')){
    $('calls').value=index;
    $('calls').onchange=()=>selectGroup(group,+$('calls').value);
  }
  if($('via'))$('via').onclick=()=>{
    showNotes('Route registration',prefix.map(site=>({i:item.target,site,text:site.path+' · L'+site.line})));
  };
  const panels=$('details').querySelectorAll('.pane');
  pane(panels[0],item.source,item.call,item.kind==='import'?'Importer':'Caller',item.call.function);
  pane(panels[1],item.target,item.handler,http?'Handler':item.kind==='import'?'Module':'Function',item.handler.function);
}
function inspectService(i){
  graph.selected=null;graph.selectedNode=i;draw();
  const repo=repos[i];
  details(`<div class="inspectHead"><h2 class="ellipsis">${esc(repo.name)}</h2>
    <span class="sub">Host ${esc(repo.host)} · ${count(repo.routes.length,'route')}</span>
    <button id="internal">${icon('layers')}Show modules</button></div><div id="routes"></div>`);
  $('internal').onclick=()=>{focusRepo=i;mode='modules';showMap();};
  const list=$('routes');
  if(!graph.groups.length)list.innerHTML='<p class="empty">No HTTP calls matched in this view. Check hostnames or explore Python modules.</p>';
  for(const route of repo.routes){
    const callers=graph.groups.flatMap(g=>g.items.map((e,index)=>({g,e,index}))).filter(({e})=>
      e.target===i&&e.method===route.method&&e.handler.path===route.path&&e.handler.line===route.line&&e.handler.route===route.route);
    const row=document.createElement('button');
    row.className='lineRef';
    const status=route.dynamic?'Unknown prefix':count(callers.length,'call site');
    row.innerHTML=`<span class="badge">${esc(route.method)}</span> ${esc(route.route)} <small>${status} · ${esc(route.path)}:${route.line}</small>`;
    row.onclick=()=>{openFile(i,route);guideHome({repo:i,path:route.path,route:repo.routes.indexOf(route)});};
    list.append(row);
    for(const {g,e,index} of callers){
      const caller=document.createElement('button');
      caller.className='lineRef';
      caller.textContent='↳ '+repos[e.source].name+' / '+e.call.path+':'+e.call.line;
      caller.onclick=()=>selectGroup(g,index);
      list.append(caller);
    }
  }
}
function showNotes(title,notes){
  $('warnings').querySelector('h2').textContent=title;
  $('notes').replaceChildren();
  for(const {i,site,text} of notes){
    const el=document.createElement(site?'button':'p');
    el.textContent=repos[i].name+' · '+text;
    if(site){
      el.className='lineRef';
      el.onclick=()=>{$('warnings').close();openFile(i,site);};
    }
    $('notes').append(el);
  }
  $('warnings').showModal();
}
$('issues').onclick=()=>showNotes('Analysis notes',[
  ...missing.map(({source,call,reason})=>({i:source,site:call,text:reason+' · '+call.method+' '+call.url+' · '+call.path+':'+call.line})),
  ...repos.flatMap((r,i)=>r.warnings.map(text=>({i,text})))
]);
