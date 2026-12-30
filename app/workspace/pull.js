// Real PRs use their own pinned sources. Leaving the report restores the previous workspace.
let lastPull=null;
const examplePull='https://github.com/fastapi/full-stack-fastapi-template/pull/1179';
const reviewPanel=$('reviewShop');
const pullFiles=$('prFiles');
function pullFromHash(){
  const match=location.hash.match(/^#pr\/([\w-]+\/[\w.-]+)\/(\d+)$/);
  return match && 'https://github.com/'+match[1]+'/pull/'+match[2];
}
window.addEventListener('hashchange',()=>{
  const url=pullFromHash();
  if(url)openPull(url);
  else if(isDemo&&location.hash.startsWith('#impact/'))openReview(location.hash.slice(8));
});
$('tryPull').onclick=()=>openPull(examplePull);
$('backWorkspace').onclick=()=>isDemo?openReview(shopEdit):showOverview();

function leavePull(){
  if(!reviewPanel.classList.contains('github'))return;
  reviewVersion++;
  reviewPanel.classList.remove('github');
  pullFiles.hidden=true;
  $('backWorkspace').hidden=true;
  $('prImpact').hidden=!isDemo&&!lastPull;
  if(location.hash.startsWith('#pr/'))history.replaceState(null,'',location.pathname+location.search);
  $('repoUrl').value='';
}

async function openPull(url,cached=null){
  const token=++reviewVersion;
  $('files').classList.remove('open');
  notice('');
  reviewPanel.classList.add('github');
  $('backWorkspace').hidden=$('prImpact').hidden=false;
  $('backWorkspace').lastChild.textContent=isDemo?'Shop demo':'Workspace';
  $('repoUrl').value=url;
  setView('prImpact');
  history.replaceState(null,'',location.pathname+location.search);
  pullFiles.hidden=true;
  reviewResult.onclick=null;
  reviewResult.innerHTML='<div class="pullStatus" role="status"><h2>Comparing pull request…</h2><p>Reading the merge base and proposed commit from GitHub.</p></div>';
  try{
    const sameRepo=repos.some(r=>url.toLowerCase().startsWith(r.source.toLowerCase()+'/pull/'));
    const services=!isDemo&&sameRepo?workspaceBody().services:[];
    const report=cached||await request('impact/github',{url,services});
    if(token!==reviewVersion)return;
    lastPull=report;
    $('repoUrl').value=report.pr.url;
    history.replaceState(null,'',`#pr/${report.pr.slug}/${report.pr.number}`);
    renderPull(report);
  }catch(error){
    if(token!==reviewVersion)return;
    reviewResult.innerHTML=`<div class="pullStatus" role="alert">
      <h2>Could not review this pull request</h2><p>${esc(error.message)}</p>
      <button class="primary">Try again</button></div>`;
    reviewResult.querySelector('button').onclick=()=>openPull($('repoUrl').value.trim());
  }
}

function reviewDetails(trace){
  if(!trace)return '';
  const list=items=>items.length?`<ul>${items.map(item=>`<li>${esc(item)}</li>`).join('')}</ul>`:'None reported';
  const cost=trace.cost_usd==null?'Unknown':'$'+esc(trace.cost_usd);
  return `<details class="agentDetails">
    <summary>${icon('down',14)}Review details</summary>
    <dl>
      <dt>Checks planned</dt><dd>${list(trace.plan)}</dd>
      <dt>Findings linked to source</dt><dd>${esc(trace.checked)}</dd>
      <dt>Candidates discarded</dt><dd>${esc(trace.rejected)}</dd>
      <dt>Limitations</dt><dd>${list(trace.limitations)}</dd>
      <dt>Duration</dt><dd>${esc(trace.elapsed_ms)} ms</dd>
      <dt>Model calls</dt><dd>${esc(trace.model_calls)}</dd>
      <dt>Cost</dt><dd>${cost}</dd>
    </dl>
    <p>Review each claim against its source.</p>
  </details>`;
}

function renderPull(report){
  const {pr,before,after,host,files,peers,removed,added,partial_removed,partial_added,warnings}=report;
  const {uncertain_removed=[]}=report;
  const routes=[...removed,...added,...partial_removed,...partial_added];
  const risk=removed.some(r=>r.callers.some(c=>c.depth===1));
  const uncertain=uncertain_removed.length+partial_added.length+partial_removed.length>0;
  const incomplete=warnings.some(w=>/caller list truncated/i.test(w));
  const dynamicTitle='Review routes with a dynamic prefix';
  const headline=risk?'A direct caller still references a removed route':removed.length?'Review removed routes':
    uncertain?dynamicTitle:added.length?'New routes detected':
    !after.route_count&&!before.route_count?'No fully resolved FastAPI routes':'No detected route additions or removals';
  const tone=risk?'risk':removed.length||uncertain?'uncertain':'';
  const refs=[];
  const anchor=(url,text)=>/^https:\/\//i.test(url)?
    `<a href="${esc(url)}" target="_blank" rel="noopener">${esc(text)} ${icon('link',13)}</a>`:esc(text);
  const version=(name,repo)=>anchor(repo.source+'/commit/'+repo.commit,name+' '+repo.commit.slice(0,8));
  const fileURL=(repo,path)=>repo.source+'/blob/'+repo.commit+'/'+path.split('/').map(encodeURIComponent).join('/');
  function ref(site,side,label,cls=''){
    const index=refs.push({site,side})-1;
    return `<button class="${cls}" data-ref="${index}">${label}</button>`;
  }
  function callerRow(c){
    const relation=c.depth===1?'Direct':'Via '+c.target;
    const lines='L'+c.line+(c.end!==c.line?'–'+c.end:'');
    return ref(c,'after',
      `<span>${esc(c.service)} <small>${esc(relation)}</small>
       <code>${esc(c.path+' · '+lines)}</code></span>${icon('down',14)}`,'finding');
  }
  function routeRow(r,potential=false){
    const lost=potential||removed.includes(r)||partial_removed.includes(r);
    const side=lost?'before':'after';
    const prefix=r.partial?' · partial':'';
    const intermediate=r.via.map(via=>ref({...via,service:host},side,
      esc(via.path+' · L'+via.line),'registration')).join('');
    const label=esc(r.method+' '+r.route+prefix);
    const route=potential?ref(r,side,'Base · '+label,'baseRoute'):
      ref(r,side,`<b>${lost?'−':'+'}</b> ${label}`,lost?'removed':'added');
    const callers=r.callers||[];
    const direct=callers.filter(c=>c.depth===1).map(callerRow).join('');
    const upstream=callers.filter(c=>c.depth>1).map(callerRow).join('');
    return `<div class="routeGroup" role="group" aria-label="${label}">
      ${route}
      ${intermediate?`<details><summary>${icon('down',13)}Route registration</summary>${intermediate}</details>`:''}
      ${direct||upstream?`<div class="routeCallers"><h4>${potential?'Potential callers':'Callers'}</h4>${direct}${upstream}</div>`:''}
    </div>`;
  }
  const routeRows=routes.map(r=>routeRow(r)).join('');
  const dynamicRoutes=uncertain_removed.map(r=>routeRow(r,true)).join('');
  const highlights=routes.slice(0,3).map(r=>{
    const lost=removed.includes(r)||partial_removed.includes(r);
    const change=r.partial?(lost?'Base · partial ':'Head · partial '):(lost?'Removed ':'Added ');
    return ref(r,lost?'before':'after',esc(change+r.method+' '+r.route),'routeJump');
  }).join('');
  const peerInfo=Object.entries(peers).map(([name,peer])=>version(name,peer)).join('');
  const warningList=warnings.length?`<details><summary>${icon('down',13)}${count(warnings.length,'analysis note')}</summary>
    ${warnings.map(w=>`<p class="caution">${esc(w)}</p>`).join('')}</details>`:'';
  const list=files.map(({path,status},i)=>`<button data-file="${i}" title="${esc(path)}">
    <b class="${esc(status)}">${esc(status[0].toUpperCase())}</b><span>${esc(path.split('/').pop())}
    <small>${esc(path.includes('/')?path.slice(0,path.lastIndexOf('/')):'Repository root')}</small></span></button>`).join('');
  pullFiles.hidden=false;
  pullFiles.innerHTML=`<h2>Indexed changes <small>${files.length}</small></h2>${list||'<p class="empty">No indexed changes</p>'}`;
  reviewResult.innerHTML=`<div class="reviewMain">
    <div class="pullCrumb">${anchor(pr.url,pr.slug+' #'+pr.number)}<span>+${esc(pr.additions)}</span><b>−${esc(pr.deletions)}</b></div>
    <h1>${esc(pr.title)}</h1>
    <div class="commits">${version('Merge base',before)}${icon('arrow',15)}${version('Head',after)}</div>
    <div class="verdict ${tone}">${icon(tone?'alert':'impact',17)}${headline}</div>
    <div class="pullHighlights">${highlights}</div>
    <section id="agentReview" aria-labelledby="agentTitle">
      <div class="agentHeading"><h2 id="agentTitle">${icon('layers',17)} AI Review</h2>
        <button class="primary" type="button"></button></div>
      <p role="status"></p>
      <div class="agentFindings"></div>
    </section>
    <div class="mapHeading"><h2>Source changes</h2><div class="revision">
      <button data-rev="diff">Diff</button><button data-rev="before">Before</button><button data-rev="after">After</button>
    </div></div>
    <div id="pullCode"></div>
    <p class="pullLimit">GitHub reports ${esc(count(pr.changed_files,'changed file'))}. The comparison covers ${count(files.length,'indexed path')} with text changes. Filtered files are excluded and renames may appear as two paths. ${anchor(pr.url+'/files','Full diff')}</p>
  </div><div class="reviewNotes">
    <h2>Review notes</h2>
    ${incomplete?'<p class="caution">Caller lists may be incomplete. See analysis notes.</p>':''}
    ${routeRows||!dynamicRoutes?`<h3>FastAPI route changes</h3>
      ${routeRows||'<p>No changes detected in the recognized method and path pairs. Handler logic and request bodies are outside this check.</p>'}`:''}
    ${partial_added.length||partial_removed.length?'<p class="caution">The prefix marked {?} depends on runtime settings. Only the route suffix is known.</p>':''}
    ${dynamicRoutes?`<section class="dynamicRoutes">
      <h3>${dynamicTitle}</h3>
      <p>The route may still exist. Check the runtime prefix.</p>
      ${dynamicRoutes}
    </section>`:''}
    <h3>Analysis coverage</h3>
    <p>${esc(host)} · ${esc(after.indexed)} files at head</p>
    ${peerInfo||'<p>Only the PR repository was scanned. To check external callers, open the repository and its clients together in Repositories, then reopen this PR.</p>'}
    <p>${esc(count(after.matched,'matched HTTP call'))} · ${esc(after.unresolved)} unresolved at head</p>
    ${warningList}
    <div class="scope">Static comparison of Python and FastAPI sources. No code or tests were run.</div>
  </div>`;
  const fixedRefs=refs.length;
  const panel=$('agentReview');
  const run=panel.querySelector('button');
  const note=panel.querySelector('[role=status]');
  const body=panel.querySelector('.agentFindings');
  const offline=report.review_provider==='extractive';
  const source=offline?'Static checks only. Configure a model to enable AI.':
    report.review_provider==='ollama'?'Ollama will read selected code and test changes.':
    'Selected code and test changes will be sent to the configured model API.';
  note.textContent=files.length?source:'No indexed changes to review.';
  run.disabled=!files.length;
  run.textContent=offline?'Run checks':'Run AI review';
  function renderAgent(result){
    refs.length=fixedRefs;
    const {status,sampled,total,partial,evidence}=result;
    const messages={
      ready:'Review complete. Verify AI claims against the source.',partial:'Some AI findings could not be verified.',
      offline:'Model disabled. Showing static checks.',
      unavailable:'Model unavailable. Only static checks are shown.',
      insufficient:'No supported AI findings. Check the diff manually.'
    };
    note.textContent=messages[status]+' '+sampled+' of '+total+' indexed paths sampled'+
      (partial?' · limited excerpts.':'.')+' Tests were not run.';
    run.textContent=['unavailable','insufficient','partial'].includes(status)?'Retry':'Run again';
    const findings=[['changes','What changed'],['risks','Potential risks'],['tests','Suggested tests']].map(([key,title])=>{
      const entries=result[key].map(item=>{
        const citations=item.citations.map(label=>{
          const site=evidence[label];
          const version=site.service!==host?site.service:site.side==='before'?'Base':'Head';
          const lines='L'+site.line+(site.end!==site.line?'–'+site.end:'');
          return ref(site,site.side,icon('file',13)+esc(version+' · '+site.path.split('/').pop()+' '+lines),'agentRef');
        }).join('');
        return `<div class="agentItem"><p><small class="${item.origin==='ai'?'ai':''}">${item.origin==='ai'?'AI':'Static'}</small>${esc(item.text)}</p>
          <div class="agentSources">${citations}</div></div>`;
      }).join('');
      return entries?`<section><h3>${title}</h3>${entries}</section>`:'';
    }).join('');
    body.innerHTML=reviewDetails(result.trace)+(findings||(result.trace?'<p class="agentEmpty">No findings.</p>':''));
  }
  if(report.agentResult)renderAgent(report.agentResult);
  run.onclick=async()=>{
    if(run.disabled)return;
    if(run.dataset.reload)return openPull(pr.url);
    run.disabled=true;
    run.textContent='Reviewing…';
    panel.setAttribute('aria-busy','true');
    note.textContent='Reviewing the pinned changes and checking citations…';
    try{
      const result=await request('impact/review',{review_id:report.review_id});
      if(!panel.isConnected)return;
      report.agentResult=result;
      renderAgent(result);
    }catch(error){
      if(!panel.isConnected)return;
      note.textContent=error.message+(body.children.length?' Showing the previous review.':'');
      if(/expired/i.test(error.message))run.dataset.reload='true';
      run.textContent=run.dataset.reload?'Reload PR':'Retry';
    }finally{
      panel.removeAttribute('aria-busy');
      run.disabled=false;
    }
  };
  let current, requestId=0;
  async function show(site,side,scroll=false){
    current=site;
    const id=++requestId;
    const peer=site.service!==host?peers[site.service]:null;
    const file=peer?null:files.find(f=>f.path===site.path);
    const repo=peer||report[side==='before'?'before':'after'];
    const dest=$('pullCode');
    for(const b of reviewResult.querySelectorAll('[data-rev]')){
      const key=b.dataset.rev;
      b.hidden=peer!=null||(key==='diff'&&!file);
      b.disabled=(key==='before'&&file?.status==='added')||(key==='after'&&file?.status==='removed');
      b.setAttribute('aria-pressed',key===side);
    }
    for(const b of pullFiles.querySelectorAll('[data-file]'))b.setAttribute('aria-pressed',files[b.dataset.file]===file);
    for(const b of reviewResult.querySelectorAll('[data-ref]')){
      const ref=refs[b.dataset.ref];
      b.classList.toggle('picked',ref.side===side&&ref.site.service===site.service&&ref.site.path===site.path&&ref.site.line===site.line);
    }
    const pinpoint=site.line&&side===site.revision;
    const to=side==='diff'?pr.url+'/files':fileURL(repo,site.path)+(pinpoint?'#L'+site.line+'-L'+site.end:'');
    dest.innerHTML=`<div class="evidenceTitle">${icon('file')}${anchor(to,(peer?site.service+'/':'')+site.path+(pinpoint?' · L'+site.line:''))}</div>
      <div class="code" tabindex="0">Reading indexed code…</div>`;
    if(scroll)dest.closest('.reviewMain').querySelector('.mapHeading').scrollIntoView({block:'start'});
    const code=dest.querySelector('.code');
    try{
      const data=side==='diff'?await request('impact/diff?'+new URLSearchParams({before:before.id,after:after.id,path:site.path}))
        :await request(repo.id+'/file?path='+encodeURIComponent(site.path));
      if(id!==requestId||!dest.isConnected)return;
      if(side==='diff'){
        code.innerHTML=data.lines.map(line=>`<div class="${line.startsWith('+')?'insert':line.startsWith('-')?'delete':line.startsWith('@@')?'hunk':''}">${esc(line)}</div>`).join('')+
          (data.truncated?'<p class="empty">Preview limited. Open the full diff on GitHub.</p>':'');
      }else{
        const lines=data.text.split(/\r\n?|\n/);
        const first=pinpoint?Math.max(1,site.line-12):1;
        const last=Math.min(lines.length,first+799);
        code.innerHTML=lines.slice(first-1,last).map((line,i)=>{
          const n=i+first;
          return `<div class="${pinpoint&&n>=site.line&&n<=site.end?'highlight':''}"><b>${n}</b>${esc(line)}</div>`;
        }).join('')+(last<lines.length?'<p class="empty">Open the source link for the full file.</p>':'');
        const hit=code.querySelector('.highlight');
        if(hit)code.scrollTop=Math.max(0,hit.offsetTop-code.firstElementChild.offsetTop-55);
      }
    }catch(error){code.textContent=error.message;}
  }
  pullFiles.onclick=e=>{
    const b=e.target.closest('[data-file]');
    if(b)show({...files[b.dataset.file],service:host},'diff',true);
  };
  reviewResult.onclick=e=>{
    const b=e.target.closest('button');
    if(b?.dataset.rev)show(current,b.dataset.rev);
    if(b?.dataset.ref!=null){
      const {site,side}=refs[b.dataset.ref];
      show({...site,revision:side},side,true);
    }
  };
  const start=files.find(f=>routes.some(r=>r.path===f.path))||files[0];
  if(start)show({...start,service:host},'diff');
  else{
    $('pullCode').innerHTML='<p class="empty">No source changes passed the index filters. Review the full diff on GitHub.</p>';
    reviewResult.querySelector('.revision').hidden=true;
  }
}
