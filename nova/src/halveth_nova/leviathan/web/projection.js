// QUASAR projection of the current signed object occurrences and relation edges.
export function projection(canvas, rotate, motion, select) {
  const ctx = canvas.getContext('2d');
  if (!ctx) {
    canvas.hidden = rotate.hidden = motion.hidden = true;
    return () => {};
  }
  let model = null, angle = .27, selected = null, dots = [], frame = 0, previous = 0;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  let moving = !reduced.matches;
  function draw(now) {
    frame = 0;
    if (!model) return;
    if (moving && previous && now-previous < 32) {
      if (!document.hidden) frame=requestAnimationFrame(draw);
      return;
    }
    if (moving && previous) angle += Math.min(now - previous, 60) * .00012;
    previous = now;
    const w = canvas.clientWidth, h = canvas.clientHeight, dpr = Math.min(devicePixelRatio, 2);
    if (canvas.width !== Math.round(w*dpr) || canvas.height !== Math.round(h*dpr)) {
      canvas.width = Math.round(w*dpr); canvas.height = Math.round(h*dpr);
    }
    ctx.setTransform(dpr,0,0,dpr,0,0);
    ctx.clearRect(0,0,w,h);
    const rooms = model.rooms.filter(r => r.included && model.hits.some(o => o.room === r.address));
    const byId = new Map();
    const columns = Math.min(rooms.length, w < 600 ? 2 : 4);
    const rows = Math.ceil(rooms.length / (columns || 1));
    for (const [i, room] of rooms.entries()) {
      const cx = (i % columns + .5) * w / columns, cy = (Math.floor(i / columns)+.5)*h/rows;
      const items = model.hits.filter(item => item.room === room.address);
      const radius = Math.min(w/columns*.31, h/rows*.36);
      const color = room.public ? '#b8abf5' : room.own ? '#f1bc76' : '#86d8d3';
      const phase = room.public ? 1.75 : parseInt(room.address.slice(0,3),16)*.0007;
      // A faint group halo delimits the room. Only stored relations receive lines.
      const halo = ctx.createRadialGradient(cx,cy,0,cx,cy,Math.max(1,radius*1.5));
      halo.addColorStop(0, color+'19'); halo.addColorStop(1,color+'00');
      ctx.fillStyle = halo; ctx.fillRect(cx-2*radius,cy-2*radius,radius*4,radius*4);
      for (const [j,item] of items.entries()) {
        const a = j*2.39996 + angle + phase;
        const y = items.length === 1 ? 0 : 1-2*(j+.5)/items.length;
        const span = Math.sqrt(1-y*y);
        const z = span*Math.sin(a), perspective = 1/(1-z*.16);
        byId.set(item.address,{item, color, x:cx+Math.cos(a)*span*radius*perspective,
          y:cy+(y*.78-z*.31)*radius*perspective, z, r:3.5+2*perspective});
      }
    }
    ctx.lineWidth = 1.55;
    for (const e of model.relations) {
      const from = byId.get(e.source), to = byId.get(e.target);
      if (!from || !to) continue;
      ctx.strokeStyle = e.predicate === 'CONTRADICTS' ? '#e5a583a8' : '#82bec288';
      ctx.setLineDash(e.predicate === 'CONTRADICTS' ? [4,4] : []);
      ctx.beginPath(); ctx.moveTo(from.x,from.y);
      ctx.quadraticCurveTo((from.x+to.x)/2,(from.y+to.y)/2-Math.min(20,Math.abs(from.x-to.x)*.12),to.x,to.y);
      ctx.stroke();
    }
    ctx.setLineDash([]);
    dots = [...byId.values()].sort((a,b) => a.z-b.z);
    for (const d of dots) {
      ctx.beginPath();
      if(d.item.identityDomain==='public_network'){
        ctx.moveTo(d.x,d.y-d.r);ctx.lineTo(d.x+d.r,d.y);ctx.lineTo(d.x,d.y+d.r);
        ctx.lineTo(d.x-d.r,d.y);ctx.closePath();
      }else{ctx.arc(d.x,d.y,d.r,0,Math.PI*2);}
      ctx.shadowColor=d.color; ctx.shadowBlur=d.item.available ? 10 : 0; ctx.fillStyle=d.color; ctx.strokeStyle=d.color;
      if (d.item.available) ctx.fill(); else ctx.stroke();
      ctx.shadowBlur=0;
      if (d.item.address === selected) {
        ctx.beginPath();ctx.arc(d.x,d.y,d.r+5,0,Math.PI*2);ctx.stroke();
      }
    }
    if (moving && !document.hidden) frame = requestAnimationFrame(draw);
  }
  function schedule() { if (!frame) frame=requestAnimationFrame(draw); }
  function controls() {
    motion.textContent=moving ? 'Bewegung pausieren' : 'Bewegung starten';
    motion.setAttribute('aria-pressed',String(moving));
  }
  rotate.onclick=() => {angle+=.45;schedule();};
  motion.onclick=() => {moving=!moving;previous=0;controls();schedule();};
  reduced.addEventListener('change', () => {moving=!reduced.matches;previous=0;controls();schedule();});
  document.addEventListener('visibilitychange', () => {previous=0;schedule();});
  new ResizeObserver(schedule).observe(canvas);
  canvas.onclick=event => {
    const box=canvas.getBoundingClientRect(), x=event.clientX-box.left, y=event.clientY-box.top;
    const d=[...dots].reverse().find(d => Math.hypot(x-d.x,y-d.y)<=Math.max(14,d.r+4));
    if(d)select(d.item);
  };
  canvas.onpointermove=event => {
    const box=canvas.getBoundingClientRect();
    const d=[...dots].reverse().find(d=>Math.hypot(event.clientX-box.left-d.x,event.clientY-box.top-d.y)<14);
    canvas.title=d ? d.item.title+' · '+d.item.alias : '';
  };
  controls();
  return (snapshot, address) => {model=snapshot;selected=address;schedule();};
}
