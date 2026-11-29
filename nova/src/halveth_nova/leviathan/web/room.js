import {projection} from './projection.js';
const sessionKey='halveth-leviathan-session';
const launchSession=new URLSearchParams(location.hash.slice(1)).get('session');
let session=launchSession;
try {
  if(launchSession && /^[A-Za-z0-9_-]{43}$/.test(launchSession))sessionStorage.setItem(sessionKey,launchSession);
  else session=sessionStorage.getItem(sessionKey);
} catch (_) { /* The launch fragment still works if tab storage is disabled. */ }
if(location.hash)history.replaceState(null,'',location.pathname+location.search);
const $ = id => document.getElementById(id);
function el(tag,text) {const n=document.createElement(tag);if(text !== undefined)n.textContent=text;return n;}
function tell(error) {$('alert').textContent=String(error.message || error);}
function listen(action) {return event => Promise.resolve(action(event)).catch(tell);}
async function api(path,options) {
  if(!session)throw Error('Raumzugang fehlt. Öffne die Ansicht mit leviathan open --port 0.');
  const response=await fetch('/api/'+path,{cache:'no-store',...options,
    headers:{...(options?.headers || {}),'X-Leviathan-Session':session}});
  const json=await response.json(); if(!response.ok)throw Error(json.error || response.status);return json;
}
let state, snapshot, address=null, revision=0, detailRevision=0, inputMode='inspect', confirmAction=null;
let downloadUrl=null;
let recentlyReceived=new Map();
const plot=projection($('map'),$('rotate'),$('motion'),item => show(item).catch(tell));
function fieldList(pairs) {
  const dl=el('dl');
  for(const [name,value] of pairs){dl.append(el('dt',name),el('dd',value));}
  return dl;
}
const PUBLIC_ROOM = 'public-network';
function publicNode(hit) {
  return {...hit, address:'public:'+hit.id, room:PUBLIC_ROOM, alias:'Öffentlicher Index',
          title:hit.title.de || hit.title.en || Object.values(hit.title)[0]};
}
function resultButton(hit) {
  const button=el('button');
  button.dataset.address=hit.address;
  button.setAttribute('aria-pressed',String(hit.address===address));
  const label=hit.identityDomain==='public_network' ? hit.id :
              hit.alias+' · Empfang #'+hit.receipt+' · '+hit.kind+(hit.available?'':' · Inhalt fehlt');
  button.append(el('strong',hit.title),el('small',label));
  if($('at').value==='' && (recentlyReceived.get(hit.drop) || 0)>performance.now())button.classList.add('received');
  button.onclick=listen(()=>show(hit));
  return button;
}
const berlinClock = new Intl.DateTimeFormat('de-DE',{
  dateStyle:'medium',timeStyle:'long',timeZone:'Europe/Berlin'
});
function clockLabel(stamp) {
  const ms=stamp ? Date.parse(stamp) : NaN;
  return Number.isFinite(ms) ? berlinClock.format(ms) : 'Zeit unbekannt';
}
function displayContext(result, receipt) {
  $('netz-context').hidden=!result;
  if(!result){
    $('stand').textContent=receipt==null?'':'Lokale Beiträge · Empfangsstand '+receipt+' · Öffentlicher Index bei Eingabe eines Suchbegriffs';
    return;
  }
  const c=result.context;
  const localTime=state.receipts.find(r=>r.seq===c.receiptPosition)?.at;
  const step=c.receiptPosition==null?'unbekannt':String(c.receiptPosition);
  const scope=[];
  if(result.groups.drops?.state==='OK')scope.push('lokale Beschreibungen und verfügbare Textinhalte');
  if(result.groups.public?.state==='OK')scope.push('öffentliche Beschreibungen');
  $('stand').textContent=[
    'Lokale Beiträge · Empfangsstand '+step+(localTime?' ('+clockLabel(localTime)+')':''),
    c.publicObservedAt?'Öffentlicher Index · zuletzt beobachtet '+clockLabel(c.publicObservedAt):'Öffentlicher Index · Beobachtungszeit unbekannt',
    'Suchumfang · '+(scope.join(' und ') || 'keine Quelle erfolgreich durchsucht')
  ].join(' · ');
  $('context-body').replaceChildren(fieldList([
    ['Empfangsraum',c.observerRoom ?? 'unbekannt'],['Lokaler Empfangsschritt',c.receiptPosition ?? 'unbekannt'],
    ['Lokale Empfangszeit (UTC)',localTime ?? 'unbekannt'],['Beobachtung des öffentlichen Index (UTC)',c.publicObservedAt ?? 'unbekannt'],
    ['Indexrevision',c.publicIndexRevision ?? 'unbekannt'],['Snapshot · SHA-256',c.publicSnapshotHash ?? 'unbekannt'],
    ['Trefferlimit je Gruppe',result.limitPerGroup],['Suchlauf',result.state],
    ['Suchumfang',scope.join(' und ') || 'keine Quelle erfolgreich durchsucht']
  ]));
}
async function status() {
  const next=await api('status');
  if(state){
    const prior=state.receipts[0]?.seq || 0, now=performance.now();
    recentlyReceived=new Map([...recentlyReceived].filter(([,until])=>until>now));
    for(const r of next.receipts){
      if(r.seq<=prior)break;
      if(r.action==='received')recentlyReceived.set(r.subject,now+3500);
    }
  }
  state=next;
  $('local').textContent=state.identity.name;
  const at=$('at').value;
  $('at').replaceChildren(new Option('Aktuell',''),new Option('0 · vor dem ersten Empfang','0'));
  for(const r of state.receipts) $('at').add(new Option('#'+r.seq+' · '+r.at.slice(11,19)+' UTC',String(r.seq)));
  $('at').value=at;
}
async function refresh() {
  const myRevision=++revision;
  ++detailRevision;
  const term=$('query').value, combined=Boolean(term.trim()), selectedScope=$('scope').value || 'all';
  const query=new URLSearchParams({q:term,[combined?'room_scope':'scope']:selectedScope});
  if($('at').value !== '')query.set('at',$('at').value);
  let result;
  try {
    result=await api((combined?'netz/search?':'search?')+query);
  } catch(error) {
    if(myRevision!==revision)return;
    snapshot=null;address=null;
    for(const id of ['hits','public-hits','counts','public-count','legend','gaps','history-body','detail'])$(id).replaceChildren();
    $('detail-title').textContent='Inhalt und Herkunft';
    displayContext(null);
    plot({hits:[],rooms:[],relations:[]},null);
    throw error;
  }
  if(myRevision !== revision)return;
  $('alert').textContent='';
  const local=combined?result.groups.drops:result, pub=combined?result.groups.public:null;
  const localError=local.state==='ERROR';
  snapshot=localError?{scope:selectedScope,rooms:[],drops:[],relations:[],parallel_successors:{},hits:[]}:
                      {...local,rooms:[...local.rooms],hits:[...local.hits]};
  const publicHits=(pub?.hits || []).map(publicNode);
  const dropHits=[...snapshot.hits].sort((a,b)=>b.receipt-a.receipt);
  if(publicHits.length) {
    snapshot.rooms.push({address:PUBLIC_ROOM,alias:'Öffentlicher Index',included:true,public:true});
    snapshot.hits.push(...publicHits);
  }
  displayContext(combined?result:null,local.snapshot);
  const scope=$('scope');
  scope.replaceChildren(new Option('Alle übernommenen Räume','all'),new Option('Eigener Raum','own'),new Option('Fremde Räume','peers'));
  for(const r of snapshot.rooms.filter(r=>!r.public))scope.add(new Option(r.alias+' · '+r.address.slice(0,8),r.address));
  if(![...scope.options].some(o => o.value === snapshot.scope))scope.add(new Option('Gewählter Raum ohne Empfang',snapshot.scope));
  scope.value=snapshot.scope;
  $('counts').textContent=localError?'Raumsuche fehlgeschlagen':
    snapshot.matched+' Treffer im Raum · Stand '+snapshot.snapshot+(snapshot.truncated?' · erste '+snapshot.limit:'');
  $('hits').replaceChildren(...(dropHits.length?dropHits.map(resultButton):[
    el('p',localError?'Raumdaten fehlen · '+(local.error || 'Lesefehler'):'An diesem Stand gibt es für die Auswahl keine Treffer.')]));
  $('public-count').textContent=pub ? pub.state==='ERROR'?'Index nicht verfügbar · '+(pub.error || 'Lesefehler'):
    pub.matched+' Treffer'+(pub.truncated?' · erste '+publicHits.length:''):'Mit einem Suchbegriff auch öffentliche Quellen durchsuchen.';
  $('public-hits').replaceChildren(...publicHits.map(resultButton));
  $('legend').replaceChildren(...snapshot.rooms.filter(r=>r.included && !r.public).map(r=>{
    const n=el('button',r.alias+' · '+snapshot.hits.filter(h => h.room===r.address).length);
    if(r.own)n.className='own';
    n.setAttribute('aria-pressed',String(scope.value===r.address));
    n.onclick=listen(async()=>{scope.value=scope.value===r.address?'all':r.address;await refresh();});
    return n;}));
  if(publicHits.length){const badge=el('span','Öffentlicher Index · '+publicHits.length);badge.className='public';$('legend').append(badge);}
  const plotted=new Set(snapshot.hits.map(hit=>hit.address));
  if(snapshot.relations.some(e=>e.predicate==='CONTRADICTS' && plotted.has(e.source) && plotted.has(e.target)))
    $('legend').append(el('small','Gestrichelte Linie · erklärter Widerspruch'));
  const gaps=snapshot.drops.filter(d=>!d.complete);
  $('gaps').hidden=!gaps.length;
  $('gaps').textContent=gaps.length+' unvollständige Veröffentlichungen. Die offenen Bezüge stehen im Verlauf.';
  const history=$('history-body');history.replaceChildren();
  for(const d of snapshot.drops) {
    const entry=el('p');entry.append(el('b',d.collection+' · '+d.drop.slice(0,12)));
    entry.append(el('small',' · Empfang #'+d.receipt+' · '+d.received_at));
    for(const m of [...d.missing,...d.incomplete_parents])entry.append(el('br'),el('code','Offen: '+m));
    history.append(entry);
  }
  for(const [parent,children] of Object.entries(snapshot.parallel_successors))
    history.append(el('p','Parallele Nachfolger von '+parent.slice(0,12)+' · '+children.map(id=>id.slice(0,12)).join(' / ')));
  const selected=snapshot.hits.find(hit=>hit.address===address);
  if(selected){await show(selected,null,false);}
  else {
    address=null;
    $('detail-title').textContent='Inhalt und Herkunft';
    $('detail').textContent='Eine Quelle in der Karte oder Trefferliste öffnen.';
    plot(snapshot,null);
  }
}
async function show(hit, loaded, focus=true) {
  const version=++detailRevision, snap=snapshot;
  const publicHit=hit.identityDomain==='public_network';
  const data=publicHit?null:loaded || await api('object?'+new URLSearchParams({address:hit.address,at:snap.snapshot}));
  if(version!==detailRevision || snap!==snapshot)return;
  address=hit.address;plot(snap,address);
  for(const b of document.querySelectorAll('.results button'))b.setAttribute('aria-pressed',String(b.dataset.address===address));
  $('detail-title').textContent=hit.title;
  if(publicHit){
    const box=$('detail');
    box.replaceChildren(el('p',hit.excerpt),fieldList([['Quelle',hit.id],['Quellstand',hit.revision ?? 'unbekannt'],
      ['Quelle beobachtet',hit.observedAt],['Index beobachtet',hit.status_as_of],
      ['Status im Index',hit.status_at_snapshot],['Status heute','unbekannt · kein Live-Abgleich'],
      ['Indexdokument · SHA-256',hit.digest]]));
    const links=[['Eintrag öffnen ↗',hit.url]];
    if(hit.source.url!==hit.url)links.push(['Quellbeleg öffnen ↗',hit.source.url]);
    for(const [label,href] of links){
      const url=new URL(href);
      if(url.protocol==='https:' && !url.username && !url.password){
        const link=el('a',label);link.href=url.href;
        link.target='_blank';link.rel='noopener noreferrer';box.append(link,' ');
      }
    }
  } else {
    showDrop(hit,data,snap);
  }
  if(focus){
    $('detail').closest('article').focus({preventScroll:true});
    if(innerWidth<650)$('detail').scrollIntoView({block:'start'});
  }
}
function showDrop(hit,data,snap) {
  const drop=snap.drops.find(d=>d.drop===hit.drop);
  const room=snap.rooms.find(r=>r.address===hit.room);
  const details=fieldList([['Herkunft',hit.alias],['Herausgeber · SHA-256',hit.publisher],['Ursprungsraum',hit.room.split('/')[1]],
    ['Quell-ID',data.object.id],['Publikation',hit.drop],['Objekt · SHA-256',hit.sha256],['Quellstatus',hit.status],
    ['Signatur','Beim Empfang geprüft'],['Schlüsselzuordnung',room.key==='known'?'Lokal zugeordnet':'Unzugeordnet'],
    ['Autorenzeit',drop.authored_at],['Ereigniszeit',hit.event_time || 'unbekannt'],['Geltung ab / bis',(hit.valid_from || 'offen')+' / '+(hit.valid_until || 'offen')],
    ['Lokaler Empfang',hit.received_at+' · #'+hit.receipt],['Nutzung',hit.rights]]);
  const box=$('detail');box.replaceChildren(el('pre',data.available?data.content:'Die signierte Beschreibung liegt vor. Die Nutzdaten fehlen.'),details);
  if(data.encoding==='base64')box.prepend(el('p','Binärinhalt · Base64'));
  for(const e of snap.relations.filter(e=>e.source===address || e.target===address)){
    const other=e.source===address ? e.target : e.source;
    const targetDrop=snap.drops.find(d=>other.startsWith(d.drop+'/'));
    const peer=snap.hits.find(item=>item.address===other);
    const direction=e.source===address?'zum Ziel':'zur Quelle';
    const destination=peer ? peer.title : other.split('/')[1];
    const edition=targetDrop?' · Empfang #'+targetDrop.receipt:'';
    const button=el('button',e.predicate+' · '+direction+' · '+destination+edition);
    button.dataset.address=other;
    button.dataset.predicate=e.predicate;
    button.disabled=!targetDrop;
    const line=el('p');line.append(button);box.append(line);
    if(!targetDrop){
      const status=e.source===address?e.targetState:e.sourceState;
      line.append(el('small',' '+(status || 'Bezug außerhalb dieser Ansicht')));continue;
    }
    button.onclick=listen(async()=>{
      const obj=await api('object?'+new URLSearchParams({address:other,at:snap.snapshot}));
      if(snap!==snapshot || hit.address!==address)return;
      const r=snap.rooms.find(r=>r.address===targetDrop.room);
      await show({...obj.object,address:other,drop:targetDrop.drop,room:r.address,alias:r.alias,
                  publisher:r.address.split('/')[0],receipt:targetDrop.receipt,received_at:targetDrop.received_at},obj);
    });
    const compare=el('button','Beide Quellen lesen');
    line.append(' ',compare);
    compare.onclick=listen(async()=>{
      const obj=await api('object?'+new URLSearchParams({address:other,at:snap.snapshot}));
      if(snap!==snapshot || address!==hit.address || !line.isConnected || compare.disabled)return;
      const pair=el('div');pair.className='comparison';
      for(const d of [data,obj]){
        const section=el('section');section.append(el('h4',d.object.title),el('code',d.address),
          el('pre',d.available?d.content:'Inhalt an diesem Empfangsstand offen.'));pair.append(section);
      }
      line.after(pair);compare.disabled=true;
    });
  }
}
function modal(title) {
  $('dialog-title').textContent=title;$('dialog-body').replaceChildren();$('confirm').hidden=true;confirmAction=null;
  if(!$('dialog').open)$('dialog').showModal();
  return $('dialog-body');
}
function confirmWith(title, action) {
  $('confirm').textContent=title;$('confirm').hidden=false;confirmAction=action;
}
const push=(path,body,type,extra={})=>api(path,{method:'POST',body,headers:{
  'Content-Type':type,...extra}});
function choose(mode) {inputMode=mode;$('file').value='';$('file').click();}
$('inspect').onclick=()=>choose('inspect');$('import').onclick=()=>choose('import');
$('file').onchange=listen(async () => {
  const file=$('file').files[0];if(!file)return;
  if(file.size>4*1024*1024)throw Error('Das Paket überschreitet 4 MiB.');
  const data=await file.arrayBuffer(), p=await push('inspect',data,'application/octet-stream');
  const box=modal(inputMode==='inspect'?'Drop ansehen':'Raum hinzufügen');
  box.append(fieldList([['Herausgeber',p.name],['Fingerabdruck',p.publisher],['Schlüssel',p.key==='known'?'lokal zugeordnet':'noch unzugeordnet'],
    ['Signatur','Ed25519 gültig'],['Vorhandene Nutzdaten','Prüfsummen stimmen'],['Fehlende Nutzdaten',p.missing_payloads.length],
    ['Direkt fehlende Vorgänger',p.direct_missing_parents.length],['Drop-ID',p.drop]]));
  const list=el('ul');for(const o of p.objects)list.append(el('li',o.title+' · '+o.bytes+' Bytes · '+o.rights));box.append(list);
  if(inputMode==='import')confirmWith('Diesen Drop übernehmen',async()=>{
    const r=await push('import',data,'application/octet-stream',{'X-Reviewed-Drop':p.drop});
    $('dialog').close();await status();await refresh();$('alert').textContent='Empfang #'+r.receipt+' · '+r.state;});
});
$('create').onclick=listen(async () => {
  await status();const box=modal('Eigenen Drop erstellen');
  if(!state.collections.length){box.append(el('p','Zuerst eine Quelle über den Bash-Befehl leviathan add mit Titel und Nutzungsbedingungen auswählen.'));return;}
  const label=el('label','Freigegebene Sammlung'), selector=el('select');
  for(const c of state.collections)selector.add(new Option(c,c));label.append(selector);box.append(label);
  const parentLabel=el('label','Vorgänger (Mehrfachauswahl möglich)'), parents=el('select');parents.multiple=true;
  const current=await api('search?limit=1');
  for(const d of current.drops)parents.add(new Option(d.collection+' · '+d.drop.slice(0,12),d.drop));
  parentLabel.append(parents);box.append(parentLabel);
  confirmWith('Signieren und Datei erhalten',async()=>{
    const r=await push('create',JSON.stringify({collection:selector.value,parents:[...parents.selectedOptions].map(o=>o.value)}),'application/json');
    const response=await fetch('/api/drop?id='+r.drop,{cache:'no-store',headers:{'X-Leviathan-Session':session}});
    if(!response.ok)throw Error((await response.json()).error || response.status);
    if(downloadUrl)URL.revokeObjectURL(downloadUrl);
    downloadUrl=URL.createObjectURL(await response.blob());
    const link=el('a','Paket herunterladen');link.href=downloadUrl;link.download=r.drop+'.hlv';
    modal('Drop erstellt').append(el('p','Empfang #'+r.receipt),link);link.click();await status();await refresh();});
});
$('confirm').onclick=listen(async()=>{if(!confirmAction)return;$('confirm').disabled=true;try{await confirmAction();}finally{$('confirm').disabled=false;}});
$('close').onclick=()=>$('dialog').close();
$('query').oninput=listen(refresh);$('scope').onchange=listen(refresh);$('at').onchange=listen(refresh);
$('example').onclick=listen(async()=>{$('query').value='GG24';await refresh();});
try {
  await status();
  const start=new URLSearchParams(location.search);
  if(start.has('q'))$('query').value=start.get('q');
  if(start.has('at')){
    const requested=start.get('at');
    if(!requested || !Array.from($('at').options).some(o=>o.value===requested))throw Error('Unbekannter Empfangsstand');
    $('at').value=requested;
  }
  const requestedSource=start.get('quelle');
  if(requestedSource){
    if(!/^[a-f0-9]{64}\/src_[a-f0-9]{20}$/.test(requestedSource))throw Error('Ungültige Quelladresse');
    address=requestedSource;
  }
  await refresh();
  if(requestedSource && address!==requestedSource)throw Error('Die Quelle ist in dieser Trefferauswahl nicht enthalten.');
} catch(error){tell(error);}
setInterval(async () => {
  if(document.hidden || $('dialog').open || !state)return;
  try {
    const head=await api('head');
    if(head.receipt === (state.receipts[0]?.seq || 0))return;
    await status();
    if($('at').value==='')await refresh();
  } catch(error){tell(error);}
}, 5000);
