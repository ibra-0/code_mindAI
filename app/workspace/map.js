const $ = id => document.getElementById(id);
const escapeText = value => String(value).replaceAll('&','&amp;').replaceAll('<','&lt;')
    .replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;');
const paths = {
  guide:'M12 21s-4-3-10-2V4c6-1 10 2 10 2s4-3 10-2v15c-6-1-10 2-10 2ZM12 6v15',
  route:'M9 6a3 3 0 1 1-6 0 3 3 0 0 1 6 0Zm12 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM9 6h9a3 3 0 0 1 0 6H6a3 3 0 0 0 0 6h9',
  impact:'M9 12a3 3 0 1 0-6 0 3 3 0 0 0 6 0Zm12-6a3 3 0 1 0-6 0 3 3 0 0 0 6 0Zm0 12a3 3 0 1 0-6 0 3 3 0 0 0 6 0ZM9 12h3V6h3m-3 6v6h3',
  plus:'M12 5v14M5 12h14', minus:'M5 12h14', close:'M6 6l12 12M18 6 6 18',
  expand:'M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5',
  search:'M18 10a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0Zm-2 6 5 5',
  collapse:'M8 4h12v12M4 8h12v12H4zM7 14h6',
  folder:'M3 6q0-2 2-2h5l2 3h8q1 0 1 2v10H3z',
  file:'M5 3h9l5 5v13H5zM14 3v6h5M9 13l-2 2 2 2m6-4 2 2-2 2',
  down:'m9 6 6 6-6 6', alert:'m12 3 10 17H2zM12 9v4m0 3v.2',
  network:'M9 3h6v5H9zM3 16h6v5H3zm12 0h6v5h-6zM12 8v4m-6 4v-4h12v4',
  box:'m12 2 10 5v10l-10 5-10-5V7zM2 7l10 5 10-5m-10 5v10M7 4.5l10 5',
  repo:'M5 20V5a2 2 0 0 1 2-2h12v14H7a2 2 0 0 0 0 4h12v-4M9 3v7l2-2 2 2V3',
  card:'M4 5h16q2 0 2 2v10q0 2-2 2H4q-2 0-2-2V7q0-2 2-2ZM2 10h20M6 15h4',
  user:'M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM4 21v-2q0-5 8-5t8 5v2',
  layers:'m12 3 10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5',
  link:'M13 4h7v7m0-7L10 14m0-9H5v15h15v-6',
  arrow:'M3 12h18m-6-6 6 6-6 6', back:'M21 12H3m6-6-6 6 6 6'
};
function icon(name,size=16) {
  return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]}"/></svg>`;
}
const palette = [['#5345d7','#eeebff'],['#087d69','#dff7ef'],['#b96116','#fff0da'],['#2467c8','#e4f0ff'],['#ab3b71','#ffe8f1']];
function colors(i) {
  const [ink,tint] = palette[i%palette.length];
  return '--accent:'+ink+';--tint:'+tint;
}
function symbol(name) {
  if (/pay|billing/i.test(name)) return 'card';
  if (/user|auth|account/i.test(name)) return 'user';
  if (/order|shop/i.test(name)) return 'box';
  if (/inventory|stock/i.test(name)) return 'layers';
  return 'repo';
}

let zoom = 1;
let graph;
const W=174, H=86;

// Rank acyclic components from caller to provider. Cycles share a fallback grid.
function layout(nodes, groups, narrow) {
  const ranks = new Map(), pending = new Set(nodes.map(n=>n.id));
  if(!groups.length){
    const cols=Math.min(nodes.length,narrow?2:3);
    const positions=new Map(nodes.map((n,i)=>[n.id,{x:18+i%cols*201,y:20+Math.floor(i/cols)*114}]));
    return {positions,width:cols*201+9,height:Math.ceil(nodes.length/cols)*114+12};
  }
  while (pending.size) {
    const before = pending.size;
    for (const id of pending) {
      const parents = groups.filter(g=>g.to===id && g.from!==id).map(g=>g.from);
      if (parents.every(p=>ranks.has(p))) {
        ranks.set(id, Math.max(0,...parents.map(p=>ranks.get(p)+1)));
        pending.delete(id);
      }
    }
    if (pending.size===before) {
      const rank = Math.max(-1,...ranks.values())+1;
      let offset = 0;
      for (const id of pending) ranks.set(id, rank + offset++%3);
      break;
    }
  }
  const columns = [];
  for (const id of ranks.keys()) (columns[ranks.get(id)] ??= []).push(id);
  const positions = new Map();
  const rows = Math.max(...columns.map(c=>c.length));
  const width = narrow ? Math.min(rows,2)*195+16 : (columns.length-1)*332+W+48;
  const spacing = rows>3 ? 111 : 178;
  let height = narrow ? 26 : (rows-1)*spacing+H+68;
  columns.forEach((col,i)=>{
    col.forEach((id,j)=>{
      const x = narrow ? (width-W)/2 + (Math.min(2,col.length)-1)*((j%2)-.5)*195 : 24+i*332;
      const y = narrow ? height+Math.floor(j/2)*144 : (height-H)/2+(j-(col.length-1)/2)*spacing;
      positions.set(id,{x,y});
    });
    if(narrow) height += Math.ceil(col.length/2)*144;
  });
  return {positions,width,height};
}

function wire(group,index,positions,narrow) {
  const a=positions.get(group.from), b=positions.get(group.to);
  const horizontal = !narrow && a.x!==b.x;
  const direction = horizontal ? Math.sign(b.x-a.x) : Math.sign(b.y-a.y);
  let x1=a.x+W/2, x2=b.x+W/2, y1=a.y+H/2, y2=b.y+H/2;
  if(horizontal){ x1+=direction*W/2; x2-=direction*(W/2+6); }
  else { y1+=direction*H/2; y2-=direction*(H/2+6); }
  let x=(x1+x2)/2, y=(y1+y2)/2;
  let curve = horizontal ? `M${x1} ${y1} C${x} ${y1} ${x} ${y2} ${x2} ${y2}`
                         : `M${x1} ${y1} C${x1} ${y} ${x2} ${y} ${x2} ${y2}`;
  if(group.from===group.to || (!horizontal && y1===y2)){
    y=a.y-20;
    curve=`M${a.x+W/3} ${a.y} Q${a.x+W/3} ${y} ${x} ${y} T${b.x+2*W/3} ${b.y-5}`;
  } else if (graph.groups.some(g=>g.from===group.to && g.to===group.from)){
    if(horizontal){y+=direction*23;curve=`M${x1} ${y1} Q${x} ${y+direction*23} ${x2} ${y2}`;}
    else {x+=direction*33;curve=`M${x1} ${y1} Q${x+direction*33} ${y} ${x2} ${y2}`;}
  }
  const label=group.items.length>1 ? group.items.length+' links' : group.items[0].method;
  const size=label.length*7+21;
  const active=group===graph.selected;
  return `<g class="wire${active?' active':''}" tabindex="0" role="button" data-wire="${index}" aria-label="${escapeText(group.title)}">
    <title>${escapeText(group.title)}</title><path d="${curve}" class="hit"/>
    <path d="${curve}" class="stroke" marker-end="url(#${active?'selected':'normal'})"/>
    ${active?`<path d="${curve}" class="flow"/>`:''}
    <rect x="${x-size/2}" y="${y-12}" width="${size}" height="24" rx="6"/>
    <text x="${x}" y="${y+4}" text-anchor="middle">${escapeText(label)}</text></g>`;
}

function draw() {
  if (!graph) return;
  const {nodes,groups}=graph, view=$('viewport');
  const narrow=view.clientWidth<580;
  const {positions,width,height}=layout(nodes,groups,narrow);
  const scale=Math.max(.67,Math.min(1.25,(view.clientWidth-16)/width,(view.clientHeight-51)/height))*zoom;
  const top=Math.max(5,(view.clientHeight-height*scale-38)/2);
  $('scene').style.cssText=`width:${width*scale}px;height:${height*scale+top+48}px`;
  $('fit').textContent=Math.round(scale*100)+'%';
  const arrows=['normal','selected'].map((name,i)=>`<marker id="${name}" markerWidth="7" markerHeight="7" refX="5" refY="3" orient="auto" markerUnits="userSpaceOnUse"><path d="M0 0L6 3L0 6Z" fill="${i?'#5546d9':'#79869f'}"/></marker>`).join('');
  const lines=groups.map((g,i)=>wire(g,i,positions,narrow)).join('');
  $('scene').innerHTML=`<div id="drawing" style="top:${top}px;width:${width}px;height:${height}px;transform:scale(${scale})">
    <svg width="${width}" height="${height}" class="wires" role="group" aria-label="Dependencies"><defs>${arrows}</defs>${lines}</svg>`+
    nodes.map((node,i)=>{
      const pos=positions.get(node.id);
      const involved=graph.selected && [graph.selected.from,graph.selected.to].includes(node.id);
      return `<button class="node ${graph.selectedNode===node.id||involved?'current':''}" data-node="${i}" title="${escapeText(node.title)}"
        style="${colors(node.color)};left:${pos.x}px;top:${pos.y}px;width:${W}px;height:${H}px">
        <span class="nodeHead"><span class="nodeIcon">${icon(node.icon,20)}</span><span>${escapeText(node.name)}</span></span>
        <small>${escapeText(node.info)}</small></button>`;
    }).join('')+'</div>';
  $('scene').querySelectorAll('[data-wire]').forEach(el=>{
    el.onclick=()=>selectGroup(groups[+el.dataset.wire]);
    el.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();el.onclick();}};
  });
  $('scene').querySelectorAll('[data-node]').forEach(el=>el.onclick=()=>nodes[+el.dataset.node].open());
}
$('in').onclick=()=>{zoom=Math.min(3,zoom*1.2);draw();};
$('out').onclick=()=>{zoom=Math.max(.5,zoom/1.2);draw();};
$('fit').onclick=()=>{zoom=1;draw();$('viewport').scrollTo(0,0);};
$('expand').onclick=()=>{ $('details').hidden=!$('details').hidden; };
new ResizeObserver(draw).observe($('canvas'));
