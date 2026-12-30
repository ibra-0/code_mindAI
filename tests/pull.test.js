// Run with node --test tests/pull.test.js and Playwright + Chromium installed.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const path=require('node:path');
const {chromium}=require('playwright');

const host='catalog';
const snapshot=id=>({id,source:'https://github.com/example/'+(['base','head'].includes(id)?host:id),
  commit:id==='head'?'def67890':'abc12345',route_count:2,
  indexed:3,matched:1,unresolved:0});
const caller=(service,line,depth=1)=>({service,line,end:line,path:'src/client.py',depth,
  target:depth===1?host:'orders',function:'lookup'});
const old=(route,callers)=>({service:host,method:'GET',route,path:'api.py',line:4,end:5,via:[],callers});
const via=caller('store',9,2);
const retired=old('/v1/items',[via,caller('orders',3),caller('billing',6)]);
const possible={...old('/v1/prices',[caller('billing',8)]),line:7,end:8};
const dynamic={
  uncertain_removed:[possible],
  partial_added:[{...old('/{?}/prices',[]),partial:true}],
  warnings:['catalog · GET /v1/prices: unresolved prefix; removal uncertain.']
};
const cases={
  mixed:{...dynamic,removed:[retired],warnings:[...dynamic.warnings,'catalog · GET /v1/items: caller list truncated.']},
  uncertain:dynamic,
  legacy:{removed:[retired]},
  upstream:{removed:[old('/v1/items',[via])]},
  escaped:{uncertain_removed:[old('/<img src=x>',[{...via,path:'a'.repeat(90)+'<img>.py',target:'<img>'}])]}
};

async function respond(route,scenario){
  const url=new URL(route.request().url()), p=url.pathname;
  if(p==='/'||/^\/workspace\/[\w.]+\.(css|js)$/.test(p)){
    return route.fulfill({path:path.join(__dirname,'../app',p==='/'?'workspace/index.html':p)});
  }
  const reply=json=>route.fulfill({json});
  if(p==='/architecture/scan'){
    const {source}=route.request().postDataJSON();
    return reply({source,id:source,name:source,files:[],routes:[],warnings:[]});
  }
  if(p==='/architecture/map')return reply({edges:[],unresolved:[],local:[],provider:'extractive'});
  if(p==='/architecture/impact/github')return reply({
    pr:{url:'https://github.com/example/catalog/pull/42',slug:'example/catalog',number:42,
      title:'Update catalog routes',additions:1,deletions:1,changed_files:1},
    host,before:snapshot('base'),after:snapshot('head'),review_provider:'extractive',
    files:[{path:'api.py',status:'modified'}],peers:{orders:snapshot('orders'),billing:snapshot('billing'),store:snapshot('store')},
    removed:[],added:[],partial_added:[],partial_removed:[],warnings:[],...scenario
  });
  if(p==='/architecture/impact/diff')return reply({lines:['@@ api.py @@',
    ...(scenario.removed?['-@router.get("/v1/items")']:[]),
    ...(scenario.partial_added?['-@router.get("/v1/prices")','+@runtime_router.get("/prices")']:[])
  ]});
  if(p.endsWith('/file'))return reply({text:Array.from({length:12},(_,i)=>'# '+p.split('/')[2]+' line '+(i+1)).join('\n')});
  return route.abort();
}

test('GitHub PR route evidence',async t=>{
  const browser=process.env.CDP_URL?await chromium.connectOverCDP(process.env.CDP_URL):await chromium.launch();
  t.after(()=>browser.close());
  for(const width of [320,1440])for(const [name,scenario] of Object.entries(cases)){
    await t.test(name+' at '+width,async t=>{
      const page=await browser.newPage({viewport:{width,height:1000},isMobile:width===320});
      t.after(()=>page.close());
      page.setDefaultTimeout(4000);
      const errors=[];
      page.on('pageerror',e=>errors.push(e.message));
      await page.route('**/*',route=>respond(route,scenario));
      await page.goto('http://workspace.test/#pr/example/catalog/42');
      await page.locator('#pullCode .hunk').waitFor();
      const notes=page.locator('.reviewNotes'), neutral=notes.locator('.dynamicRoutes');
      const risk=name==='mixed'||name==='legacy';
      assert.equal(await page.locator('.verdict.risk').count(),Number(risk));
      assert.equal(await neutral.count(),Number(!!scenario.uncertain_removed));
      assert.equal(await notes.locator('img').count(),0);
      assert.equal(await notes.getByText(/lists may be incomplete/).count(),Number(name==='mixed'));
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth));
      assert.ok(await notes.evaluate(el=>el.scrollWidth<=el.clientWidth));
      if(process.env.SHOTS && ['mixed','uncertain','legacy'].includes(name)){
        await page.screenshot({path:path.join(process.env.SHOTS,name+'-'+width+'.png'),fullPage:true});
      }
      async function open(button,id,line){
        await button.press('Enter');
        await page.locator('#pullCode .highlight').filter({hasText:'# '+id+' line '+line}).waitFor();
        assert.match(await page.locator('#pullCode a').getAttribute('href'),new RegExp('#L'+line+'-'));
      }
      if(scenario.uncertain_removed){
        assert.doesNotMatch(await neutral.innerText(),/removed|risk/i);
        assert.match(await neutral.innerText(),/The route may still exist\. Check the runtime prefix\./);
        await open(neutral.locator('.baseRoute'),'base',scenario.uncertain_removed[0].line);
        if(name==='escaped')assert.match(await neutral.innerText(),/<img>/);
        else{
          await open(neutral.locator('.finding'),'billing',8);
          await open(notes.locator('.added'),'head',4);
        }
      }
      if(risk){
        const group=notes.getByRole('group',{name:'GET /v1/items'});
        const callers=group.locator('.finding');
        assert.equal(await callers.count(),3);
        await open(group.locator('.removed'),'base',4);
        await page.keyboard.press('Tab');
        assert.ok(await callers.first().evaluate(el=>el===document.activeElement));
        for(const [i,service,line] of [[0,'orders',3],[1,'billing',6],[2,'store',9]]){
          const text=await callers.nth(i).innerText();
          assert.ok(text.includes(service)&&text.includes(i===2?'Via orders':'Direct')&&text.includes('src/client.py · L'+line));
          await open(callers.nth(i),service,line);
        }
      }
      if(name==='mixed'){
        await page.route('**/architecture/billing/file?*',route=>route.fulfill({status:404,json:{detail:'Source unavailable'}}));
        await neutral.locator('.finding').press('Space');
        await page.locator('#pullCode .code',{hasText:'Source unavailable'}).waitFor();
        await open(neutral.locator('.baseRoute'),'base',7);
      }
      assert.deepEqual(errors,[]);
    });
  }
});
