// Days open. Targets per severity are the team's own assumption, not an official standard.
function age(r){if(r.status==="Fixed"||!r.created)return"";const d=Math.floor((Date.now()-new Date(r.created.replace(" ","T")))/864e5),max={High:3,Medium:7,Low:14}[r.severity]||14;
 return `<span class="${d>max?"late":"m"}">${d} day(s) open${d>max?", overdue":""}</span>`}

let m2,g,car,path=[],cum=[],hits=[],timer,watch,said=new Set();
const tabs=n=>{[1,2,3].forEach(i=>{$("p"+i).classList.toggle("on",i===n);$("t"+i).classList.toggle("on",i===n)});if(n!==3)halt();
 if(n===1)setTimeout(()=>map.invalidateSize(),100);if(n===2)renderDash();if(n===3)initMap()};
[1,2,3].forEach(i=>$("t"+i).onclick=()=>tabs(i));
function initMap(){if(!m2){m2=L.map("map2").setView([3.07,101.5],12);L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png",{attribution:"&copy; OpenStreetMap contributors"}).addTo(m2);g=L.layerGroup().addTo(m2)}setTimeout(()=>{m2.invalidateSize();pins()},100)}
async function claimFixed(id,btn){btn.disabled=true;const k="fixed_"+id;try{if(localStorage.getItem(k)){btn.textContent="Already sent";return}}catch(e){}
 const r=await fetch(`/report/${encodeURIComponent(id)}/claim_fixed`,{method:"POST"});btn.textContent=r.ok?"Sent to admin for checking":"Could not send";if(r.ok)try{localStorage.setItem(k,1)}catch(e){}}
// every open report, marked with a warning sign; tap for details and photo
function mark(r){L.marker([r.lat,r.lng],{icon:L.divIcon({className:"",iconSize:[30,30],iconAnchor:[15,15],
 html:`<div style="width:30px;height:30px;border-radius:50%;border:2px solid #fff;background:${COL[r.severity]||"#555"};display:grid;place-items:center;font-size:16px;box-shadow:0 2px 6px rgba(0,0,0,.5)">&#9888;&#65039;</div>`})})
 .bindPopup(`<b>Pothole: ${esc(r.severity)}</b><br>${esc(r.location||"")}<br>${esc(r.count)} report(s), ${esc(r.status)}`+(r.photo?`<br><img src="${esc(r.photo)}" width="180" alt="pothole">`:"")+(r.claims?`<br><i>Reported as fixed, not yet verified.</i>`:"")+`<br><button onclick="claimFixed('${esc(r.id)}',this)">Already fixed?</button>`).addTo(g)}
async function pins(){const rows=(await getRows()).filter(r=>r.lat!=null&&r.lng!=null&&r.status!=="Fixed"&&r.review!=="False alarm");
 g.clearLayers();car=null;rows.forEach(mark);if(path.length)L.polyline(path,{weight:6,color:"#1971c2"}).addTo(g);
 else if(rows.length)m2.fitBounds(rows.map(r=>[r.lat,r.lng]),{padding:[40,40],maxZoom:16})}
function show(t,hot){$("warn").textContent=t;$("warn").classList.toggle("hot",!!hot)}
function say(t){if(window.speechSynthesis){const u=new SpeechSynthesisUtterance(t);u.lang="en-US";speechSynthesis.speak(u)}}
function halt(){clearInterval(timer);if(watch!=null)navigator.geolocation.clearWatch(watch);watch=null;window.speechSynthesis&&speechSynthesis.cancel()}
async function geo(q){const r=await(await fetch("https://nominatim.openstreetmap.org/search?format=json&limit=1&countrycodes=my&q="+encodeURIComponent(q))).json();if(!r.length)throw Error("Place not found: "+q);return[+r[0].lat,+r[0].lon]}
// nearest point on the route: off = metres from route, s = metres from start
function project(la,ln){const k=111320,c=Math.cos(la*Math.PI/180);let best={off:1e9,s:0};
 for(let i=1;i<path.length;i++){const ax=(path[i-1][1]-ln)*k*c,ay=(path[i-1][0]-la)*k,dx=(path[i][1]-path[i-1][1])*k*c,dy=(path[i][0]-path[i-1][0])*k,
  t=Math.max(0,Math.min(1,-(ax*dx+ay*dy)/(dx*dx+dy*dy||1))),off=Math.hypot(ax+t*dx,ay+t*dy);if(off<best.off)best={off,s:cum[i-1]+t*(cum[i]-cum[i-1])}}return best}
$("go").onclick=async()=>{halt();show("Finding route...");try{
 const a=await geo($("from").value),b=await geo($("to").value),
 j=await(await fetch(`https://router.project-osrm.org/route/v1/driving/${a[1]},${a[0]};${b[1]},${b[0]}?overview=full&geometries=geojson`)).json();
 if(!j.routes?.length)throw Error("No route found.");
 path=j.routes[0].geometry.coordinates.map(p=>[p[1],p[0]]);cum=[0];for(let i=1;i<path.length;i++)cum[i]=cum[i-1]+m2.distance(path[i-1],path[i]);
 hits=(await getRows()).filter(r=>r.lat!=null&&r.status!=="Fixed"&&r.review!=="False alarm").map(r=>({...r,...project(r.lat,r.lng)})).filter(r=>r.off<=40).sort((a,b)=>a.s-b.s);
 g.clearLayers();car=null;const line=L.polyline(path,{weight:6,color:"#1971c2"}).addTo(g);m2.fitBounds(line.getBounds());
 await pins();m2.fitBounds(line.getBounds());
 show(`${(cum.at(-1)/1000).toFixed(1)} km, ${hits.length} reported pothole(s) on this route.`)}catch(e){path=[];show(e.message||"Route failed. Check internet.")}};
function move(p,s){if(!car)car=L.circleMarker(p,{radius:11,color:"#fff",fillColor:"#111",fillOpacity:1}).addTo(g);car.setLatLng(p);
 const n=hits.find(r=>r.s>=s&&r.s-s<=200);if(!n){show("No reported pothole in the next 200 m.");return}
 const d=Math.max(10,Math.round((n.s-s)/10)*10);show(`Pothole ahead: ${d} m (${n.severity})`,true);
 if(!said.has(n.id)){said.add(n.id);say(`Warning. ${n.severity} severity pothole, ${d} metres ahead.`)}}
$("sim").onclick=()=>{if(!path.length)return show("Check a route first.");halt();said.clear();let s=0,i=1;const step=Math.max(15,cum.at(-1)/600);
 timer=setInterval(()=>{s+=step;while(i<path.length-1&&cum[i]<s)i++;if(s>=cum.at(-1)){halt();return show("Arrived.")}
  const t=(s-cum[i-1])/(cum[i]-cum[i-1]||1),p=[0,1].map(k=>path[i-1][k]+t*(path[i][k]-path[i-1][k]));move(p,s);m2.panTo(p,{animate:false})},120)};
$("live").onclick=()=>{if(!path.length)return show("Check a route first.");halt();said.clear();
 watch=navigator.geolocation.watchPosition(q=>{const p=[q.coords.latitude,q.coords.longitude],r=project(...p);r.off<=60?move(p,r.s):show("You are off the checked route.")},()=>show("Location unavailable."),{enableHighAccuracy:true})};
$("stop").onclick=()=>{halt();show("Stopped.")};
$("tb2").onclick=async()=>{const id=$("tid").value.trim();if(!id)return;const r=await fetch("/track/"+encodeURIComponent(id));
 if(!r.ok){$("tres").textContent="Reference not found.";return}const d=await r.json();$("tres").textContent=`Status: ${d.status}. Severity: ${d.severity}. ${d.count} report(s). First reported ${d.created}.`};
