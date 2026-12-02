import fs from 'node:fs/promises';
const debugUrl = process.argv[2] ?? 'http://127.0.0.1:9333';
const base = process.argv[3] ?? 'http://127.0.0.1:8081';
const outDir = process.argv[4];
if (!outDir) throw new Error('Pass screenshot directory as argument 3.');
await fs.mkdir(outDir, {recursive:true});
const create = await fetch(`${debugUrl}/json/new?${encodeURIComponent(`${base}/?action=login`)}`, {method:'PUT'});
if (!create.ok) throw new Error(`Could not create browser tab: ${create.status} ${await create.text()}`);
const target = await create.json();
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((resolve,reject)=>{ws.addEventListener('open',resolve,{once:true});ws.addEventListener('error',reject,{once:true});});
let nextId=0; const pending=new Map(); const events=[];
ws.addEventListener('message', e=>{const m=JSON.parse(e.data); if(m.id && pending.has(m.id)){const p=pending.get(m.id);pending.delete(m.id);m.error?p.reject(new Error(m.error.message)):p.resolve(m.result)}else if(m.method){events.push(m);}});
const send=(method,params={})=>new Promise((resolve,reject)=>{const id=++nextId;pending.set(id,{resolve,reject});ws.send(JSON.stringify({id,method,params}));setTimeout(()=>{if(pending.has(id)){pending.delete(id);reject(new Error(`Timeout ${method}`))}},10000)});
await send('Page.enable'); await send('Runtime.enable'); await send('Network.enable'); await send('Log.enable');
const reports=[];
for(const [name,width,height] of [['1440x900',1440,900],['768x1024',768,1024],['390x844',390,844]]){
  await send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:width<600});
  await send('Page.navigate',{url:`${base}/?action=login`});
  await new Promise(r=>setTimeout(r,700));
  const result=await send('Runtime.evaluate',{returnByValue:true,awaitPromise:true,expression:`(()=>{const sels=['html','body','.public-topbar','.auth-container','.auth-panel','.form-field input'];const boxes={};for(const s of sels){const e=document.querySelector(s);if(e){const r=e.getBoundingClientRect();boxes[s]={x:Math.round(r.x),width:Math.round(r.width),right:Math.round(r.right),display:getComputedStyle(e).display}}}return {url:location.href,viewport:innerWidth,scrollWidth:document.documentElement.scrollWidth,boxes,styles:[...document.styleSheets].map(s=>s.href),menu:!!document.querySelector('.sidebar-collapse-button'),logout:document.body.innerText.includes('Đăng xuất')}})()`});
  const data=Buffer.from((await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false})).data,'base64');
  const screenshot=`${outDir}/login_${name}.png`;await fs.writeFile(screenshot,data);
  reports.push({name,...result.result.value,screenshot});
}
const assets=events.filter(e=>e.method==='Network.responseReceived'&&/\/public\/(css|js)\//.test(e.params.response.url)).map(e=>({url:e.params.response.url,status:e.params.response.status,mime:e.params.response.mimeType}));
const errors=events.filter(e=>e.method==='Runtime.exceptionThrown'||(e.method==='Log.entryAdded'&&e.params.entry.level==='error')||(e.method==='Runtime.consoleAPICalled'&&e.params.type==='error')).map(e=>({method:e.method,message:e.params.exceptionDetails?.text??e.params.entry?.text??e.params.args?.map(x=>x.value).join(' ')}));
console.log(JSON.stringify({reports,assets,errors},null,2));
await send('Page.close').catch(()=>{});ws.close();