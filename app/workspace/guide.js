// Only server-issued indices within the current ordered workspace can select graph links.
let guideVersion=0, provider='extractive', startAt=null;
const explanations=new Map();
const body=$('guideBody');
const workspaceBody=()=>({services:repos.map(({id,host})=>({id,host}))});
const aiEnabled=()=>provider!=='extractive';

function toggleGuide(open){
  $('guide').hidden=!open;
  $('toggleGuide').setAttribute('aria-expanded',String(open));
  if(open && window.innerWidth<=780)$('guide').scrollIntoView({block:'start'});
}
$('toggleGuide').onclick=()=>toggleGuide($('guide').hidden||window.innerWidth<=780);
$('closeGuide').onclick=()=>toggleGuide(false);

function resetGuide(){
  guideVersion++;
  explanations.clear();
  startAt=null;
  $('provider').textContent=$('question').value='';
  $('send').disabled=$('question').disabled=true;
  $('askMode').value='graph';
  $('askMode').disabled=true;
  $('askService').replaceChildren(new Option('Choose a service',''));
  updateAskMode();
  body.innerHTML='<p>Load a workspace to explore its code.</p>';
}
function startGuide(name){
  provider=name;
  $('provider').textContent=aiEnabled()?(provider==='ollama'?'Local AI':'API'):'Source only';
  $('provider').classList.toggle('online',aiEnabled());
  $('question').disabled=$('send').disabled=false;
  $('askMode').disabled=false;
  repos.forEach((repo,i)=>{
    const duplicate=repos.some((other,j)=>j!==i&&other.name===repo.name);
    const name=duplicate?repo.source.replace('https://github.com/',''):repo.name;
    $('askService').add(new Option(name+(repo.host!==repo.name?' · '+repo.host:''),String(i)));
  });
  if(repos.length===1)$('askService').value='0';
  updateAskMode();
  guideHome();
}
function updateAskMode(){
  const selected=$('askMode').value, graph=selected==='graph';
  const service=$('askService');
  $('askLabel').textContent=graph?'Ask the graph':'Ask one service';
  $('evidenceScope').hidden=graph;
  service.disabled=graph;
  service.required=!graph;
  $('send').disabled=$('question').disabled||(!graph&&service.value==='');
  $('scopeHint').textContent=selected==='ranked'?
    'Ranks by meaning, keywords and code names. No classifier filter.':selected==='strict'?
    'Checks up to five snippets. Answers only if both checks pass.':
    'Checks up to five snippets from the selected service.';
  if($('prompts'))$('prompts').hidden=!graph;
}
$('askMode').onchange=$('askService').onchange=updateAskMode;
function routeAt(anchor){
  return repos[anchor.repo].routes[anchor.route];
}
function anchorTitle(anchor){
  const route=routeAt(anchor);
  return repos[anchor.repo].name+' / '+(route?route.method+' '+route.route:anchor.path);
}
function entryPoints(){
  const targets=new Set(), weights=new Map();
  for(const e of links){
    const key=[e.source,e.call.path,e.call.scope].join('/');
    weights.set(key,(weights.get(key)||0)+1);
    targets.add([e.target,e.handler.path,e.handler.scope||e.handler.line].join('/'));
  }
  const options=[];
  repos.forEach((r,repo)=>{
    r.routes.forEach((site,route)=>{
      const key=[repo,site.path,site.scope].join('/');
      const score=(weights.get(key)||0)+(targets.has(key)?0:1);
      options.push({anchor:{repo,path:site.path,route},score});
    });
  });
  options.sort((a,b)=>b.score-a.score);
  repos.forEach((r,repo)=>{
    const path=r.files.find(p=>/(^|\/)main\.py$/.test(p))||r.imports[0]?.source.path||
      r.files.find(p=>p.endsWith('.py'))||r.files[0];
    options.push({anchor:{repo,path}});
  });
  return options.map(o=>o.anchor);
}
function guideHome(anchor=startAt){
  guideVersion++;
  const entries=entryPoints();
  if(anchor && !entries.some(e=>e.repo===anchor.repo&&e.path===anchor.path&&e.route===anchor.route))entries.unshift(anchor);
  startAt=anchor||entries[0];
  const choices=entries.map((e,i)=>`<option value="${i}" ${e.repo===startAt.repo&&e.path===startAt.path&&e.route===startAt.route?'selected':''}>${esc(anchorTitle(e))}</option>`);
  body.innerHTML=`<label for="entry">Start from</label>
    <select id="entry">${choices.join('')}</select>
    <button id="walk" class="guideAction"><span>${icon('route',22)}</span>
      <div><strong>${aiEnabled()?'AI Walkthrough':'Code walkthrough'}</strong><p>Follow the code step by step.</p></div>${icon('down')}</button>
    <button id="impact" class="guideAction"><span>${icon('impact',22)}</span>
      <div><strong>Change impact</strong><p>Find who depends on this code.</p></div>${icon('down')}</button>
    <div id="prompts"></div>`;
  function suggest(){
    const site=routeAt(startAt);
    const topic=site?.function||startAt.path;
    const questions=[`How does ${topic} work?`, `What does ${topic} depend on?`];
    if(site)questions[1]=`What does ${topic} return?`;
    if(repos.length===1&&repos[0].workflows?.length)questions.push('Which workflows run on a push?');
    $('prompts').innerHTML='<h3>Try a question</h3>'+questions.map(q=>
      `<button>${esc(q)}${icon('arrow',15)}</button>`).join('');
    $('prompts').querySelectorAll('button').forEach((el,i)=>el.onclick=()=>ask(questions[i]));
  }
  suggest();
  $('prompts').hidden=$('askMode').value!=='graph';
  function supported(){
    $('walk').hidden=$('impact').hidden=!startAt.path.endsWith('.py');
  }
  supported();
  $('entry').onchange=()=>{startAt=entries[+$('entry').value];supported();suggest();};
  $('walk').onclick=()=>runTrail(startAt,false);
  $('impact').onclick=()=>runTrail(startAt,true);
  body.scrollTop=0;
}
function heading(title){
  toggleGuide(true);
  body.innerHTML=`<button class="return">${icon('back',15)}Start over</button><h3>${esc(title)}</h3><div id="result"></div>`;
  body.querySelector('.return').onclick=()=>guideHome();
  body.scrollTop=0;
  return ++guideVersion;
}
function busy(message){
  return `<div class="pending" role="status"><i></i>${esc(message)}</div>`;
}
function fail(el,error){
  el.innerHTML=`<p role="alert">${esc(error.message)}</p>`;
}
function revealEdge(e){
  mode=e.kind==='http'?'services':'modules';
  focusRepo=mode==='services'?-1:e.source;
  showMap(e.call.path,e);
  centerMap();
}
function centerMap(){
  requestAnimationFrame(()=>{
    const el=$('scene').querySelector('.wire.active rect,.node.current');
    if(!el)return;
    const view=$('viewport'), a=el.getBoundingClientRect(), b=view.getBoundingClientRect();
    view.scrollBy({left:a.left+a.width/2-b.left-b.width/2,top:a.top+a.height/2-b.top-b.height/2});
  });
}
function revealFile(i,site,service=false){
  mode=service?'services':'modules';
  focusRepo=service?-1:i;
  showMap(site.path);
  openFile(i,site);
  centerMap();
}
function linkTitle(e){
  if(e.kind==='http')return repos[e.source].name+' → '+repos[e.target].name;
  if(e.kind==='call'||e.kind==='depends')return e.call.function+' → '+e.handler.function;
  return e.call.path.split('/').pop()+' → '+e.handler.path.split('/').pop();
}
function linkInfo(e){
  if(e.kind==='http')return e.call.method+' '+e.handler.route;
  if(e.kind==='call')return 'Function call · L'+e.call.line;
  if(e.kind==='depends')return 'FastAPI Depends · L'+e.call.line;
  return 'Import · L'+e.call.line;
}
function stepFact(e,step,impact){
  if(!e){
    if(impact)return 'Inspect incoming links before editing this code. Indirect callers may need review too.';
    if(step.site.function)return 'Start in '+step.site.function+' to see how the request is handled.';
    return 'Start in '+step.site.path+' and follow its dependencies.';
  }
  const prefix=impact?(step.depth===1?'Direct dependency. ':'Indirect dependency. '):'';
  if(e.kind==='import')return prefix+e.call.path+' imports '+e.handler.path+'.';
  if(e.kind==='call')return prefix+e.call.function+' calls '+e.handler.function+' in '+e.handler.path+'.';
  if(e.kind==='depends')return prefix+'FastAPI uses '+e.handler.function+' to supply an argument to '+e.call.function+'.';
  return prefix+e.call.function+' sends a '+e.call.method+' request to '+e.handler.function+' in '+repos[e.target].name+'.';
}

async function runTrail(anchor,impact){
  startAt=anchor;
  const token=heading(impact?'Change impact':aiEnabled()?'AI Walkthrough':'Code walkthrough');
  $('result').innerHTML=busy('Following dependencies…');
  try{
    const data=await request('trail',{...workspaceBody(),anchor,impact});
    if(token!==guideVersion)return;
    const {steps,truncated}=data;
    const direct=steps.filter(s=>s.depth===1).length, indirect=steps.length-1-direct;
    const summary=steps.length===1?(impact?'No incoming links found in this workspace.':'No outgoing links found. Read the entry code below.'):
      impact?`${direct} direct · ${indirect} indirect`:'Explore outward from the entry point.';
    $('result').innerHTML=`<p>${esc(summary)}${truncated?' Showing the first 12 links.':''}</p>
      <div id="trail">${steps.map((step,i)=>{
        const e=links[step.edge];
        const label=e?linkTitle(e):repos[step.repo].name+' / '+(step.site.function||step.site.path);
        const sub=e?linkInfo(e):step.site.route?step.site.method+' '+step.site.route:impact?'Change target':'Entry file';
        return `<button class="stop" data-stop="${i}"><b>${i+1}</b><span>${esc(label)}<small>${esc(sub)}</small></span>${step.depth>1?`<em>${step.depth} hops</em>`:''}</button>`;
      }).join('')}</div>
      <div id="stepControls"><button id="prev" aria-label="Previous step">${icon('back')}</button>
      <span id="progress"></span><button id="next">Next ${icon('arrow')}</button></div>
      <div id="stepCopy" aria-live="polite"></div>
      <p class="limit">The map shows static dependencies. Runtime behavior may differ.</p>`;
    function select(pos){
      const step=steps[pos], e=links[step.edge];
      const version=++guideVersion;
      if(e)revealEdge(e);
      else revealFile(step.repo,step.site,Boolean(step.site.function&&edges.length));
      $('trail').querySelectorAll('.stop').forEach((button,i)=>{
        button.setAttribute('aria-current',i===pos?'step':'false');
        button.onclick=()=>select(i);
      });
      $('prev').disabled=pos===0;
      $('prev').onclick=()=>select(pos-1);
      $('next').disabled=pos===steps.length-1;
      $('next').onclick=()=>select(pos+1);
      $('progress').textContent=`Step ${pos+1} of ${steps.length}`;
      $('stepCopy').innerHTML=`<p>${esc(stepFact(e,step,impact))}</p><div id="explanation"></div>`;
      body.scrollTop=0;
      const active=$('trail').querySelector('[aria-current="step"]');
      $('trail').scrollTop=active.offsetTop-$('trail').clientHeight/2+active.offsetHeight/2;
      if(!impact&&aiEnabled())explain(e?{edge:e.id}:{anchor:{...anchor,line:step.site.line}},version);
    }
    select(0);
  }catch(error){if(token===guideVersion)fail($('result'),error);}
}
function explainLink(e){
  const token=heading(linkTitle(e));
  $('result').innerHTML=`<p>${esc(linkInfo(e))}</p><p>${esc(stepFact(e,{},false))}</p><div id="explanation"></div>`;
  explain({edge:e.id},token);
}
async function explain(selection,version){
  const key=JSON.stringify(selection);
  $('explanation').innerHTML=busy('Reading this step…');
  if(!explanations.has(key))explanations.set(key,request('explain',{...workspaceBody(),...selection}));
  const pending=explanations.get(key);
  try{
    const data=await pending;
    if(data.status==='unavailable'&&explanations.get(key)===pending)explanations.delete(key);
    if(version===guideVersion)renderAnswer($('explanation'),data,true);
  }catch(error){
    if(explanations.get(key)===pending)explanations.delete(key);
    if(version===guideVersion)fail($('explanation'),error);
  }
}
function renderAnswer(el,data,step=false){
  const reason={
    offline:'Source-only mode. Connect Ollama or an API for generated explanations.',
    empty:'No matching evidence. Try a function name or a path from the tree.',
    insufficient:'The model could not support its answer. Inspect the source below.',
    unavailable:'The model did not return a usable reply. You can still inspect the code.'
  };
  const answer=esc(data.answer||reason[data.status]).replace(/`([^`\n]+)`/g,'<code>$1</code>');
  const sources=data.sources.filter(s=>!step||s.label||!data.answer);
  el.innerHTML=`<div class="reply">${data.answer?'<strong>AI explanation</strong>':''}<p>${answer}</p></div>`;
  if(!step&&data.edges.length){
    el.insertAdjacentHTML('beforeend','<h4>Related links</h4>');
    for(const id of data.edges){
      const e=links[id];
      const button=document.createElement('button');
      button.className='evidence';
      button.innerHTML=`${icon('route')}<span>${esc(linkTitle(e))}<small>${esc(linkInfo(e))}</small></span>`;
      button.onclick=()=>revealEdge(e);
      el.append(button);
    }
  }
  renderSources(el,sources,'Source evidence');
}
function renderSources(el,sources,title){
  if(sources.length)el.insertAdjacentHTML('beforeend',`<h4>${esc(title)}</h4>`);
  for(const s of sources){
    const button=document.createElement('button');
    button.className='evidence';
    button.innerHTML=`<b>${s.label?esc(s.label):icon('file')}</b><span>${esc(repos[s.repo].name)} / ${esc(s.path)} · L${s.line}–${s.end}<small>${esc(s.reason)}</small></span>`;
    button.onclick=()=>showSource(s.repo,s);
    el.append(button);
  }
}
function renderCheckedAnswer(el,data,repo,strict){
  const title=$('askService').options[repo+1]?.text||repos[repo].name;
  const heading=strict?'Evidence required':'Evidence check';
  const checks=[
    ['Answer in repository',data.predictions?.answerable,'Likely available','Unclear'],
    ['Retrieved source coverage',data.predictions?.covered,'Likely complete','May be incomplete']
  ];
  const estimates=checks.every(([,prediction])=>prediction)?
    '<dl>'+checks.map(([label,prediction,high,low])=>
      `<div><dt>${label}</dt><dd ${prediction.positive?'':'data-low'}>${prediction.positive?high:low}</dd></div>`
    ).join('')+'</dl>':'<p>Classifier estimates unavailable.</p>';
  const messages={
    blocked:'Answer skipped. Inspect the ranked source or ask a more specific question.',
    offline:'Source-only mode. Open the ranked code to inspect the match.',
    insufficient:'The model could not support its answer. Inspect the source below.',
    unavailable:'The answer is unavailable. Inspect any source matches below.'
  };
  const answered=data.status==='answered'&&data.answer;
  const answer=esc(answered||messages[data.status]||messages.unavailable).replace(/`([^`\n]+)`/g,'<code>$1</code>');
  el.innerHTML=`<div class="assessment">
    <strong>${heading} · ${esc(title)}</strong>
    <p>One service · Dense retrieval · Up to five snippets</p>
    ${estimates}</div>
    <div class="reply">${answered?'<strong>AI explanation</strong>':''}<p>${answer}</p></div>`;
  renderSources(el,data.sources.map(source=>({...source,repo})),'Ranked source');
}
async function askWithEvidence(question,repo,strict,expand=false){
  const ranked=expand||$('askMode').value==='ranked';
  const token=heading(question);
  $('question').value='';
  const result=$('result');
  result.setAttribute('aria-live','polite');
  result.innerHTML=busy(expand?'Reading short files in full…':ranked?'Ranking source matches…':'Preparing the search index and checking source evidence…');
  try{
    const id=repos[repo].id;
    const data=ranked?await request('ranked-ask',{id,question,expand}):await request('checked-ask',{id,question,strict});
    if(token!==guideVersion)return;
    if(ranked){
      renderAnswer(result,{...data,edges:[],sources:data.sources.map(s=>({...s,repo}))});
      if(data.sources.length){
        const first=data.sources.find(s=>s.label)||data.sources[0];
        showSource(repo,first);
        if(expand){
          result.insertAdjacentHTML('afterbegin','<p>Second attempt with more context. Check the highlighted code before using the answer.</p>');
        }else if(data.status==='insufficient'){
          result.querySelector('.reply').insertAdjacentHTML('afterend',
            '<div class="assessment"><p>Retry with files up to 100 lines and 4,000 characters. More context can still lead to an incorrect answer.</p><button class="primary" id="widen">Retry with full short files</button></div>');
          $('widen').onclick=()=>askWithEvidence(question,repo,false,true);
        }
      }
    }else renderCheckedAnswer(result,data,repo,strict);
  }catch(error){if(token===guideVersion)fail(result,error);}
}
async function ask(question){
  const token=heading(question);
  $('question').value='';
  $('result').innerHTML=busy('Searching source and graph neighbors…');
  try{
    const data=await request('ask',{...workspaceBody(),question});
    if(token!==guideVersion)return;
    renderAnswer($('result'),data);
    if(data.edges.length)revealEdge(links[data.edges[0]]);
    else if(data.sources.length)showSource(data.sources[0].repo,data.sources[0]);
  }catch(error){if(token===guideVersion)fail($('result'),error);}
}
$('askForm').onsubmit=e=>{
  e.preventDefault();
  const q=$('question').value.trim();
  if(q.length<3)return;
  if($('askMode').value==='graph')ask(q);
  else if($('askService').value!=='')askWithEvidence(q,+$('askService').value,$('askMode').value==='strict');
};
$('question').onkeydown=e=>{
  if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();$('askForm').requestSubmit();}
};
load(demo,true);
