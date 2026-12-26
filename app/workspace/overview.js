// All references are resolved against the current scan. No remote HTML or diagrams.
const reader=$('reader');
let lastFile=null, readerScroll=0;
const suggestedRepo=new URLSearchParams(location.search).get('repo');
if(suggestedRepo && /^[\w-]+\/[\w.-]+$/.test(suggestedRepo))$('repoUrl').value=suggestedRepo;
$('quickOpen').onsubmit=event=>{
  event.preventDefault();
  let source=$('repoUrl').value.trim().replace(/\/$/,'').replace(/\.git$/,'');
  if(/^https:\/\/github\.com\/[^/]+\/[^/]+\/pull\//i.test(source)){
    openPull(source);
    return;
  }
  if(/^[\w-]+\/[\w.-]+$/.test(source))source='https://github.com/'+source;
  if(!/^https:\/\/github\.com\/[\w-]+\/[\w.-]+$/.test(source)){
    notice('Paste a public GitHub repository or pull request URL, or enter owner/repo.');return;
  }
  const host=source.split('/').pop().toLowerCase().replace(/^[.-]+/,'')||'project';
  $('repoUrl').value='';
  load([{source,host}],false);
};
function setView(view){
  const reading=view==='overview', source=view==='sourceView';
  if(!reader.hidden)readerScroll=reader.scrollTop;
  reader.hidden=!reading;
  const reviewing=view==='prImpact';
  if(!reviewing)leavePull();
  $('tryPull').hidden=!reviewing||$('reviewShop').classList.contains('github');
  $('reviewShop').hidden=!reviewing;
  if(!reviewing && view!=='loading' && location.hash.startsWith('#impact/'))history.replaceState(null,'',location.pathname+location.search);
  $('details').hidden=reading||reviewing||view==='loading';
  $('canvas').hidden=reading||source||reviewing;
  $('focus').hidden=reading||source||reviewing||view==='loading';
  $('details').classList.toggle('fullSource',source);
  for(const tab of document.querySelectorAll('nav button')){
    tab.classList.toggle('active',tab.id===view);
    if(tab.id===view)tab.setAttribute('aria-current','page');
    else tab.removeAttribute('aria-current');
  }
  if(view==='loading'){lastFile=null;readerScroll=0;}
  if(innerWidth<=780)window.scrollTo(0,0);
}
function showSource(i,site){
  lastFile={i,site};
  mode='source';
  $('sourceView').hidden=false;
  setView('sourceView');
  graph=null;
  openFile(i,site);
  const active=$('tree').querySelector('.selected');
  if(active){
    for(let parent=active.parentElement;parent&&parent!==$('tree');parent=parent.parentElement){
      if(parent.tagName==='DETAILS')parent.open=true;
    }
    active.scrollIntoView({block:'nearest',inline:'nearest'});
  }
}
$('sourceView').onclick=()=>{if(lastFile)showSource(lastFile.i,lastFile.site);};
$('overview').onclick=()=>showOverview();

function suggestedFiles(r){
  const choices=[
    [/^readme\.(mdx?|rst)$/i,'Project documentation'],
    [/(?:^|\/)(?:main|app|server|index|__main__)\.(?:py|[jt]sx?|go|rs|java|rb|php|kt|cs|swift)$/i,'Possible entry point'],
    [/(?:^|\/)(?:pyproject\.toml|package\.json|go\.mod|cargo\.toml|pom\.xml|gemfile)$/i,'Project configuration'],
    [/(?:^|\/)(?:dockerfile|docker-compose\.ya?ml|compose\.ya?ml)$/i,'Container setup'],
    [/(?:^|\/)(?:tests?\/|test_|[^/]+\.test\.)/i,'Example test']
  ];
  const items=[];
  for(const [pattern,label] of choices){
    const path=r.files.filter(p=>pattern.test(p)).sort((a,b)=>a.length-b.length)[0];
    if(path)items.push({path,label});
  }
  if(!items.length)items.push({path:r.files[0],label:'First indexed file'});
  return items;
}

// The compact preview is either a four-service diamond or a real one-hop fan.
function previewGraph(){
  const http=edges.length>0;
  const available=http?edges:links.filter(e=>e.call.path!==e.handler.path);
  if(!available.length)return '';
  const from=e=>http?e.source:e.source+'/'+e.call.path;
  const to=e=>http?e.target:e.target+'/'+e.handler.path;
  const groups=new Map();
  for(const e of available){
    if(!groups.has(from(e)))groups.set(from(e),new Map());
    const targets=groups.get(from(e));
    if(!targets.has(to(e)))targets.set(to(e),e);
  }
  const roots=[...groups.keys()].sort((a,b)=>groups.get(b).size-groups.get(a).size);
  const root=(!http&&roots.find(path=>path.endsWith('/main.py')))||roots[0];
  const candidates=[...groups.get(root).values()];
  if(!http)candidates.sort((a,b)=>Number(a.handler.path.includes('/errors/'))-Number(b.handler.path.includes('/errors/')));
  const pairs=candidates.slice(0,3);
  const common=pairs.length===2&&[...(groups.get(to(pairs[0]))||new Map()).keys()].find(t=>
    t!==root && !pairs.some(e=>to(e)===t) && groups.get(to(pairs[1]))?.has(t));
  const diamond=pairs.length===2&&common!==undefined;
  const nodes=new Map(), paths=[];
  function put(id,x,y,e,left=false){
    const i=left?e.source:e.target, site=left?e.call:e.handler;
    const title=http?repos[i].name:site.path.split('/').slice(-2).join('/');
    nodes.set(id,{x,y,title,i,site});
  }
  put(root,diamond?93:164,150,pairs[0],true);
  pairs.forEach((e,j)=>{
    const y=150+(j-(pairs.length-1)/2)*(pairs.length===2?144:94);
    put(to(e),diamond?345:520,y,e);
    paths.push(e);
    if(diamond){
      const next=groups.get(to(e)).get(common);
      put(common,597,150,next);
      paths.push(next);
    }
  });
  const wires=paths.map(e=>{
    const a=nodes.get(from(e)), b=nodes.get(to(e));
    const x1=a.x+37,x2=b.x-41,x=(x1+x2)/2,y=(a.y+b.y)/2;
    const d=`M${x1},${a.y} C${x+20},${a.y} ${x-20},${b.y} ${x2},${b.y}`;
    const label=http?e.call.method:e.kind;
    return `<g class="connection" role="button" tabindex="0" aria-label="${esc(linkTitle(e))}" data-edge="${e.id}">
      <path class="hitbox" d="${d}"/><path class="thread" d="${d}"/><path class="pulse" d="${d}"/>
      <path d="M${x2-6} ${b.y-4}l6 4-6 4" class="thread"/>
      <g transform="translate(${x} ${y})"><rect x="-31" y="-12" width="62" height="24" rx="7"/>
      <text text-anchor="middle" y="4">${esc(label)}</text></g></g>`;
  }).join('');
  const tiles=[...nodes.values()].map(({x,y,title,i,site},j)=>{
    const label=title.length>19?'…'+title.slice(-18):title;
    return `<g class="component" role="button" tabindex="0" aria-label="${esc(repos[i].name+' / '+site.path)}" data-tile="${i}" data-file="${esc(site.path)}" transform="translate(${x} ${y})" style="${colors(http?i:j)}">
      <rect class="base" x="-30" y="-22" width="60" height="60" rx="17"/>
      <rect class="base" x="-30" y="-26" width="60" height="60" rx="17"/>
      <rect class="tile" x="-30" y="-30" width="60" height="60" rx="17"/>
      <g transform="translate(-15 -15)" color="white">${icon(http?symbol(title):'file',30)}</g>
      <text class="caption" text-anchor="middle" y="59">${esc(label)}</text>
      <title>${esc(repos[i].name+' / '+site.path)}</title></g>`;
  }).join('');
  const action=http?'Services':'Modules';
  return `<div class="preview">
    <svg viewBox="0 0 690 310" role="group" aria-label="${action} preview">${wires}${tiles}</svg>
    <button data-edge="${pairs[0].id}">${icon('expand',14)}Open map</button></div>`;
}

function showOverview(){
  if(!repos.length)return;
  setView('overview');
  mode='overview';
  selectedFile=null;markFile();
  if(reader.firstElementChild){reader.scrollTop=readerScroll;return;}
  const files=repos.flatMap(r=>r.files), routes=repos.flatMap((r,i)=>r.routes.map((site,route)=>({i,site,route})));
  const flows=repos.flatMap((r,i)=>(r.workflows||[]).map(w=>({...w,i})));
  const multi=repos.length>1;
  const heading=isDemo?'Shop demo':multi?'Service overview':repos[0].name;
  const intro=isDemo?'Follow an order from checkout to payment, inventory and account checks.':
    multi?repos.length+' repositories with '+count(edges.length,'matched HTTP call')+'.':
    count(files.length,'indexed file')+(repos[0].commit?' · '+repos[0].source.split('/')[3]+' · Commit '+repos[0].commit.slice(0,7):'');
  const diagram=previewGraph();
  const actions=[];
  function button(html,action,cls='ref'){
    const idx=actions.push(action)-1;
    return `<button class="${cls}" data-action="${idx}">${html}</button>`;
  }
  const fileLink=(i,site,text)=>button(esc(text),()=>showSource(i,site),'location');
  const filesList=repos.flatMap((r,i)=>suggestedFiles(r).map(({path,label})=>
    button(`${icon('file')}<span>${esc(multi?r.name+' / '+path:path)}</span><small>${label}</small>${icon('down',14)}`,
      ()=>showSource(i,{path}))));
  const routeList=routes.map(({i,site,route})=>button(
    `<b class="badge ${site.method==='POST'?'post':''}">${esc(site.method)}</b><span>${esc(site.route)}${site.dynamic?' (partial)':''}</span>
    <small>${esc(multi?repos[i].name:site.path)} · L${site.line}</small>${icon('down',14)}`,
    ()=>{guideHome({repo:i,path:site.path,route});showSource(i,site);}));
  function list(title,rows,limit=6){
    if(!rows.length)return '';
    return `<section><h2>${title}</h2>${rows.slice(0,limit).join('')}${rows.length>limit?
      `<details><summary>Show ${rows.length-limit} more</summary>${rows.slice(limit).join('')}</details>`:''}</section>`;
  }
  const callList=edges.map(e=>button(`<b class="badge ${e.call.method==='POST'?'post':''}">${esc(e.call.method)}</b>
    <span>${esc(e.handler.route)}</span><small>${esc(linkTitle(e))}</small>${icon('down',14)}`,()=>revealEdge(e)));
  const ci=flows.map(({i,path,name,line,events,jobs,partial})=>{
    const jump=(n,label)=>fileLink(i,{path,line:n},label);
    const triggers=events.map(e=>jump(e.line,[e.name,...e.filters].join(' · '))).join('');
    return `<details class="workflow"><summary>${icon('down',14)}<strong>${esc(name)}</strong>
      <small>${esc(multi?repos[i].name+' / '+path:path)}</small></summary>
      <div>${partial?jump(line,'Inspect workflow source'):'<p>Triggers</p>'+triggers}
      ${jobs.map(job=>`<p>Job ${jump(job.line,job.name)}</p>
        <ol>${job.steps.map(step=>`<li>${jump(step.line,step.name+' · L'+step.line)}</li>`).join('')}</ol>`).join('')}</div></details>`;
  }).join('');
  const summary=flows.length?`<section id="ci"><h2>CI/CD workflows</h2>
    <p>Open a workflow to check its triggers and steps. Follow a link for the full YAML and conditions.</p>${ci}</section>`:'';
  reader.innerHTML=`<div class="spread">
    <h1>${esc(heading)}</h1><p class="intro">${esc(intro)}</p>
    <div class="chapters"></div>
    ${diagram}
    ${list('Service calls',callList)}
    ${!files.some(path=>path.endsWith('.py'))?'<p class="hint">This project supports file browsing and text search. Dependency maps require Python source.</p>':''}
    ${list('Where to start',filesList)}
    ${summary}
    ${list('FastAPI endpoints',routeList)}
    <p class="footnote">Based on indexed files only. Static links can miss dynamic calls. Workflow outlines show selected fields and do not reflect run status.</p></div>`;
  reader.querySelectorAll('[data-action]').forEach(b=>b.onclick=actions[b.dataset.action]);
  reader.querySelectorAll('[data-edge]').forEach(b=>b.onclick=()=>revealEdge(links[+b.dataset.edge]));
  reader.querySelectorAll('[data-tile]').forEach(b=>b.onclick=()=>{
    const i=+b.dataset.tile;
    if(edges.length){mode='services';focusRepo=i;showMap();inspectService(i);}
    else showSource(i,{path:b.dataset.file});
  });
  reader.querySelectorAll('g[role="button"]').forEach(b=>b.onkeydown=e=>{
    if(e.key==='Enter'||e.key===' '){e.preventDefault();b.onclick();}
  });
  const chapters=reader.querySelector('.chapters');
  for(const section of reader.querySelectorAll('section')){
    const jump=document.createElement('button');
    jump.textContent=section.querySelector('h2').textContent;
    jump.onclick=()=>{section.scrollIntoView({block:'start'});section.querySelector('button,summary')?.focus({preventScroll:true});};
    chapters.append(jump);
  }
  reader.scrollTop=0;
}
document.addEventListener('keydown',e=>{if(e.key==='Escape')$('files').classList.remove('open');});
$('layout').addEventListener('click',e=>{if(e.target===$('layout'))$('files').classList.remove('open');});
