// Shop is a sandbox. The workspace tree, guide and map retain the original scan.
const shopEdits = {
  rename: ['Rename user route', 'Rename the user endpoint', 'route'],
  alias: ['Keep both routes', 'Keep the old URL as an alias', 'plus'],
  prefix: ['Change API prefix', 'Move accounts from /v1 to /v2', 'layers'],
  unknown: ['Unknown host', 'Point payments to a new host', 'network'],
  shift: ['Shift line numbers', 'Insert two blank lines', 'file'],
  baseline: ['No changes', 'Compare identical snapshots', 'repo']
};
let shopEdit='rename', reviewVersion=0;
const reviewResult=$('reviewResult');
for(const [id,[name,,glyph]] of Object.entries(shopEdits)){
  $('chooseEdit').add(new Option(name,id));
  const b=document.createElement('button');
  b.dataset.edit=id;
  b.innerHTML=icon(glyph,17)+name;
  b.onclick=()=>openReview(id);
  $('editList').append(b);
}
$('chooseEdit').onchange=e=>openReview(e.target.value);
$('prImpact').onclick=()=>{
  if(!$('backWorkspace').hidden)return;
  if(lastPull)openPull(lastPull.pr.url,lastPull);
  else openReview(shopEdit);
};

async function openReview(id){
  leavePull();
  lastPull=null;
  shopEdit=Object.hasOwn(shopEdits,id)?id:'rename';
  const token=++reviewVersion;
  $('files').classList.remove('open');
  setView('prImpact');
  history.replaceState(null,'','#impact/'+shopEdit);
  $('chooseEdit').value=shopEdit;
  for(const b of $('editList').children)b.setAttribute('aria-pressed',b.dataset.edit===shopEdit);
  reviewResult.innerHTML='<p class="empty">Comparing Shop routes…</p>';
  try{
    const report=await request('impact/shop/'+shopEdit);
    if(token===reviewVersion)renderReview(report);
  }catch(error){
    if(token!==reviewVersion)return;
    reviewResult.innerHTML=`<p class="empty">${esc(error.message)}<button>Try again</button></p>`;
    reviewResult.querySelector('button').onclick=()=>openReview(shopEdit);
  }
}

function renderReview(report){
  const {before,after,removed,added,warnings,diff,scenario}=report;
  const callers=removed.flatMap(r=>r.callers);
  const affected=new Set(callers.map(c=>c.service));
  const direct=callers.filter(c=>c.depth===1);
  const partial=warnings.length>0 || after.unresolved>direct.length;
  const status=direct.length?'Potential breaking change':partial?'Incomplete analysis':'No lost connections';
  const tone=direct.length?'risk':partial?'uncertain':'ok';
  const clients=[...new Set(direct.map(c=>c.service))].join(' and ');
  const upstream=[...affected].filter(name=>!direct.some(c=>c.service===name)).join(' and ');
  const intro=direct.length
    ?'The '+clients+(direct.length===1?' service still calls a removed route.':' services still call removed routes.')+
      (upstream?' This could affect '+upstream+'.':'')
    :partial?'The directory host is outside this workspace. Check its mapping to verify the call.':'All previously matched HTTP calls still resolve.';
  let side='after';
  const refs=[];
  function reference(site,revision,label,cls=''){
    const n=refs.push({site,revision})-1;
    return `<button data-site="${n}" class="${cls}">${label}</button>`;
  }
  function diffBlock(){
    if(!diff)return '<p class="same">The original and proposed files are identical.</p>';
    const {service,path,changes}=diff;
    let rows='';
    for(const change of changes){
      for(const revision of ['before','after']){
        const [line,end]=change[revision];
        const lines=report[revision].files[service][path].split(/\r?\n/);
        for(let i=line;i<=end;i++){
          const content=lines[i-1];
          rows+=reference({service,path,line:i,end:i},revision,
            `<span>${i}</span><b>${revision==='before'?'−':'+'}</b><code>${esc(content)||'↵'}</code>`,revision);
        }
      }
    }
    return `<div class="changeBlock"><div>${icon('file',15)} ${service}/${esc(path)}</div>${rows}</div>`;
  }
  const routeRows=[...removed,...added].map(r=>{
    const lost=removed.includes(r);
    return reference(r,lost?'before':'after',
      `<b>${lost?'−':'+'}</b> ${esc(r.method)} ${esc(r.route)}`,lost?'removed':'added');
  }).join('');
  const findings=[...affected].map(name=>{
    const sites=callers.filter(c=>c.service===name);
    return sites.map((c,i)=>reference(c,'after',
      `<span>${i?'':esc(name)} <small>${c.depth===1?'Direct':'Via '+esc(c.target)}</small>
      <code>${esc(c.function)} · L${c.line}–${c.end}</code></span>${icon('down',15)}`,'finding')).join('');
  }).join('');
  const checks={
    rename:['Should existing clients keep working during the rollout?', 'Call GET /v1/users/42 on the new accounts service. If compatibility is required, expect HTTP 200 and the original user ID.'],
    alias:['Do both paths return the same account?', 'Compare status and response body for GET /v1/users/42 and GET /v1/members/42.'],
    prefix:['Can payments and inventory migrate together?', 'Exercise both original /v1 paths against the updated accounts service before switching clients to /v2.'],
    unknown:['Which service handles the directory host?', 'Confirm the host mapping before deciding whether the user lookup still works.'],
    shift:['Did the public API change?', 'Compare the route definitions across versions. Only the source line numbers should move.'],
    baseline:['What does the original Shop cover?', 'Follow the two paths from orders to accounts. Each uses a different endpoint.']
  };
  const [question,check]=checks[scenario];
  reviewResult.innerHTML=`<div class="reviewMain">
    <div class="verdict ${tone}">${icon(tone==='ok'?'network':'alert')}${status}</div>
    <h1>${shopEdits[scenario][1]}</h1><p>${esc(intro)}</p>
    ${diffBlock()}
    <div class="mapHeading"><h2>Service calls</h2><div class="revision">
      <button data-side="before">Before</button><button data-side="after">After</button></div></div>
    <div id="shopGraph"></div>
    <div id="shopEvidence"></div>
  </div><div class="reviewNotes">
    <h2>Review notes</h2>
    <h3>Route changes</h3>${routeRows||'<p>No routes added or removed.</p>'}
    <h3>Potential impact${affected.size?' · '+count(affected.size,'service'):''}</h3>
    ${findings||`<p>${partial?'A dependency could not be verified.':'No callers lost a matching route.'}</p>`}
    ${warnings.map(w=>`<p class="caution">${esc(w)}</p>`).join('')}
    <h3>Question for the author</h3><p>${question}</p>
    <h3>Suggested check</h3><p>${check}</p>
    <div class="scope">Static analysis of four Shop services. No requests or tests were run.</div>
  </div>`;
  const baseRefs=refs.length;
  let selected=direct[0]||after.calls.find(c=>!c.target)||added[0]||after.routes.find(r=>r.service==='accounts');
  function showEvidence(site,revision){
    const {service,path,line,end}=site;
    const lines=report[revision].files[service][path].split(/\r?\n/);
    const file=lines.map((text,i)=>`<div class="${i+1>=line&&i+1<=end?'highlight':''}"><b>${i+1}</b>${syntax(text)}</div>`).join('');
    $('shopEvidence').innerHTML=`<div class="evidenceTitle">${icon('file',16)}<span>${esc(service)}/${esc(path)} · L${line}${end>line?'–'+end:''}</span>
      <small>${revision==='after'?'After':'Before'}</small></div><div class="code" tabindex="0">${file}</div>`;
    const code=$('shopEvidence').querySelector('.code');
    const first=code.querySelector('.highlight');
    if(first)code.scrollTop=Math.max(0,first.offsetTop-code.firstElementChild.offsetTop-32);
    for(const b of reviewResult.querySelectorAll('[data-site]')){
      const ref=refs[b.dataset.site];
      b.classList.toggle('picked',ref.revision===revision&&ref.site.service===service&&ref.site.path===path&&ref.site.line===line);
    }
  }
  function drawShop(){
    refs.length=baseRefs;
    const data=report[side];
    for(const b of reviewResult.querySelectorAll('[data-side]'))b.setAttribute('aria-pressed',b.dataset.side===side);
    // Fixed positions keep the Shop diamond stable across revisions. Wires come from the scan.
    const points={orders:[85,112],payments:[345,53],inventory:[345,171],accounts:[605,112]};
    const wires=data.calls.map(c=>{
      const target=c.target||before.calls.find(o=>o.service===c.service&&o.function===c.function)?.target;
      if(!target)return '';
      const [x,y]=points[c.service],[tx,ty]=points[target];
      const mid=(x+tx)/2, cy=(y+ty)/2;
      const gap=!c.target;
      const unknown=c.reason==='Unknown or dynamic host';
      const label=gap?(unknown?'?':'×'):esc(c.method);
      const curve=unknown?`M${x+58} ${y} Q${mid} ${y} ${mid} ${cy}`:
        `M${x+58} ${y} C${mid+12} ${y} ${mid-12} ${ty} ${tx-62} ${ty}`;
      return `<g class="${gap?'lost':''}">
        <path d="${curve}" marker-end="url(#${gap?'lostHead':'callHead'})"/>
        <rect x="${mid-21}" y="${cy-11}" width="42" height="22" rx="6"/>
        <text x="${mid}" y="${cy+4}" text-anchor="middle">${label}</text></g>`;
    }).join('');
    const nodes=Object.entries(points).map(([name,[x,y]])=>{
      const call=data.calls.find(c=>c.service===name&&!c.target)||data.calls.find(c=>c.service===name);
      const site=call||data.routes.find(r=>r.service===name);
      const n=refs.push({site,revision:side})-1;
      return `<button style="left:${x/6.9}%;top:${y/2.24}%;${colors(demo.findIndex(d=>d.host===name))}" data-site="${n}" aria-label="Inspect ${name}">
        <span>${icon(symbol(name),21)}</span>${name}</button>`;
    }).join('');
    $('shopGraph').innerHTML=`<div class="shopCanvas"><svg viewBox="0 0 690 224" aria-hidden="true">
      <defs>${['callHead','lostHead'].map((id,i)=>`<marker id="${id}" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><polygon points="0,0 6,3 0,6" fill="${i?'#c03249':'#7788ae'}"/></marker>`).join('')}</defs>
      ${wires}</svg>${nodes}</div>
      <div class="graphKey">${count(data.matched,'matched call')}${data.unresolved?`<strong>${data.unresolved} unresolved</strong>`:''}</div>`;
    showEvidence(selected,side);
  }
  reviewResult.onclick=e=>{
    const b=e.target.closest('button');
    if(!b)return;
    if(b.dataset.side){
      const next=b.dataset.side;
      if(next===side)return;
      const sameFile=c=>c.service===selected.service&&c.path===selected.path;
      const current=report[side].calls.find(c=>sameFile(c)&&c.line===selected.line);
      const route=report[side].routes.find(r=>sameFile(r)&&r.line===selected.line);
      const change=diff&&sameFile(diff)&&diff.changes.find(d=>selected.line>=d[side][0]&&selected.line<=d[side][1]);
      side=next;
      if(current)selected=report[side].calls.find(c=>sameFile(c)&&c.line===current.line)||current;
      else if(route)selected=report[side].routes.find(r=>sameFile(r)&&r.route===route.route)
        ||report[side].routes.find(r=>sameFile(r)&&r.function===route.function)||route;
      else if(change){
        const [line,end]=change[side];
        selected={...selected,line,end:Math.max(line,end)};
      }
      drawShop();
    }else if(b.dataset.site!=null){
      const ref=refs[b.dataset.site];
      selected=ref.site;
      if(ref.revision!==side){side=ref.revision;drawShop();}
      else showEvidence(selected,side);
      $('shopEvidence').scrollIntoView({block:'nearest'});
    }
  };
  drawShop();
}
