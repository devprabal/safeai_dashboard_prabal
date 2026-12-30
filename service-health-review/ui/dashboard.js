"use strict";
const $ = id => document.getElementById(id);
const data = JSON.parse($("report").textContent);
const rules = data.rules;
const first = data.rows[0].date, last = data.rows.at(-1).date;
const dateMs = value => Date.parse(value + "T00:00:00Z");
const offset = (value, n) => new Date(dateMs(value) + n * 86400000).toISOString().slice(0,10);
const pretty = (value, year=false) => new Date(dateMs(value)).toLocaleDateString("en-US",
  {month:"short", day:"numeric", year:year?"numeric":undefined, timeZone:"UTC"});
const rangeText = (a,b) => a===b ? pretty(a,true) : pretty(a,a.slice(0,4)!==b.slice(0,4))+" – "+pretty(b,true);
const escapeText = x => String(x).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;");
const icons = {
  print:"M6 8V3h12v5 M6 17H3V8h18v9h-3 M6 14h12v7H6z M17 11h1",
  download:"M12 3v12 M7 10l5 5 5-5 M4 15v5h16v-5",
  reset:"M4 4v6h6 M4 10a8 8 0 1 1 1 7",
  calendar:"M4 5h16v16H4z M4 10h16 M8 3v4 M16 3v4",
  box:"M12 2l9 5v10l-9 5-9-5V7z M3 7l9 5 9-5 M12 12v10 M7.5 4.5l9 5",
  globe:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M3 12h18 M12 3q-8 9 0 18 8-9 0-18",
  info:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 11v5 M12 7v.2",
  down:"M6 9l6 6 6-6", right:"M9 6l6 6-6 6", rise:"M5 17L17 5H7 M17 5v10",
  fall:"M5 7l12 12H7 M17 19V9", requests:"M3 6h16l-3-3 M21 18H5l3 3 M3 12h18",
  rate:"M3 12h4l3-9 4 18 3-9h4", peak:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 7v5l4 2",
  cost:"M12 2v20 M17 7c0-4-10-4-10 1s10 3 10 8c0 5-10 5-10 1",
  unit:"M4 20v-7 M10 20V8 M16 20V4 M22 20H2", alert:"M12 3 2 20h20z M12 9v4 M12 16v.1"
};
const icon = name => `<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-linecap="round" stroke-width="1.8" aria-hidden="true"><path d="${icons[name]}"/></svg>`;
document.querySelectorAll("[data-icon]").forEach(el => el.innerHTML=icon(el.dataset.icon));

const metrics = [
  ["requests","Requests","requests","#147c9b","#e9f5fa"],
  ["rate","Error rate","rate","#ba493d","#fff0ed"],
  ["peak","Peak p95","peak","#735abb","#f1eefb"],
  ["cost","Total cost","cost","#bc6206","#fff1d8"],
  ["unit","Cost / 1k","unit","#a36715","#fff5e1"]
];
const num = (v, digits=0) => v.toLocaleString("en-US",{minimumFractionDigits:digits,maximumFractionDigits:digits});
function fmt(k,v,short=false) {
  if (v == null) return "—";
  const currency = ["cost","unit"].includes(k);
  const digits = k==="unit" ? 3 : currency || k==="rate" ? 2 : 0;
  let text = num(v,digits);
  if (short && Math.abs(v)>=1000000)
    text = v.toLocaleString("en-US",{notation:"compact",maximumFractionDigits:2});
  if (v && Math.abs(v)<0.5*10**(-digits)) text = Number(v.toPrecision(2)).toString();
  return (currency?"$":"")+text+(k==="rate"?"%":k==="peak"?" ms":"");
}
function group(rows,key) {
  const groups = new Map();
  for (const r of rows) {
    if (!groups.has(r[key])) groups.set(r[key],[]);
    groups.get(r[key]).push(r);
  }
  return groups;
}
function totals(rows) {
  if (!rows?.length) return {};
  let requests=0,errors=0,micros=0,peak=null;
  for (const r of rows) {
    requests+=r.requests;
    errors+=r.errors;
    if (r.micros===null || micros===null) micros=null;
    else micros+=r.micros;
    if (r.p95_ms!==null) peak=Math.max(peak??0,r.p95_ms);
  }
  const cost=micros===null?null:micros/1e6;
  return {requests,errors,peak,cost,rate:requests?errors*100/requests:null,
          unit:requests && cost!==null?cost*1000/requests:null};
}
let start=data.period.start, end=data.period.end, metric="rate", dimension="service";
let sortKey="errors", ascending=false, page=0, showing=[], selected=[], series=[], printing=false;
const perPage=12;
function compare(rows,days) {
  const a=rows.filter(r=>r.date>=start), b=rows.filter(r=>r.date<start);
  const expected=days*new Set(rows.map(r=>JSON.stringify([r.service,r.region]))).size;
  const ready=!!expected && a.length===expected && b.length===expected;
  const now=totals(a), prev=totals(b), flags=[];
  if (ready) {
    if (now.rate!=null && prev.rate!=null && Number((now.rate-prev.rate).toFixed(12))>=rules.error_points &&
        now.errors-prev.errors>=rules.extra_errors) flags.push("rate");
    if (now.peak!=null && prev.peak!=null && now.peak-prev.peak>=rules.latency_ms &&
        now.peak>=prev.peak*rules.latency_ratio) flags.push("peak");
    if (prev.unit>0 && now.unit!=null && now.unit>=prev.unit*rules.unit_ratio) flags.push("unit");
  }
  return {now,prev,ready,flags};
}
function delta(k,result) {
  const a=result.now[k], b=result.prev[k];
  if(!result.ready || a==null || b==null || (k!=="rate" && b<=0)) return '<span class="delta">No comparison</span>';
  const change=k==="rate"?a-b:100*(a-b)/b;
  const digits=k==="rate"?2:1;
  const text=num(Math.abs(change),digits)+(k==="rate"?" pp":"%");
  if(Math.abs(change)<0.5*10**(-digits)) return '<span class="delta">Flat</span>';
  const tone=k==="requests"?"":change>0?"bad":"good";
  return `<span class="delta ${tone}">${icon(change>0?"rise":"fall")}${change>0?"+":"−"}${text}</span>`;
}
function line(points) {
  return points.map((p,i)=>p ? (points[i-1]?"L":"M")+p.join(" ") : "").join(" ");
}
function sparkline(key,color) {
  const values=series.map(s=>s.now[key]), valid=values.filter(v=>v!=null);
  if (valid.length<2) return "";
  const min=Math.min(...valid), max=Math.max(...valid);
  const points=values.map((v,i)=>v==null?null:[i*80/(values.length-1),max===min?15:26-22*(v-min)/(max-min)]);
  return `<svg viewBox="0 0 80 30" preserveAspectRatio="none" class="spark" aria-hidden="true"><path d="${line(points)}" stroke="${color}" stroke-width="1.75" stroke-linejoin="round" fill="none"/></svg>`;
}
function cards(result) {
  $("cards").innerHTML=metrics.map(([key,label,glyph,color,tint])=>`
    <button class="kpi" data-key="${key}" aria-pressed="${metric===key}" style="--accent:${color};--tint:${tint}" title="Chart ${label}">
      <span class="metric"><i>${icon(glyph)}</i>${label}</span>
      <strong>${fmt(key,result.now[key],true).replace(" ms",'<span class="unit">ms</span>')}</strong>
      ${delta(key,result)}${sparkline(key,color)}
    </button>`).join("");
  for(const el of $("cards").children) el.onclick=()=>{
    metric=el.dataset.key;
    for(const card of $("cards").children) card.setAttribute("aria-pressed",card===el);
    chart();
  };
}

function chart() {
  const plot=$("plot"), tip=$("tip");
  const width=plot.clientWidth, height=plot.clientHeight;
  const label=metrics.find(m=>m[0]===metric)[1];
  $("chart-name").textContent=label+" trend";
  const values=series.flatMap(s=>[s.now[metric],s.prev[metric]]).filter(v=>v!=null);
  tip.hidden=true;
  plot.onpointermove=plot.onpointerleave=null;
  $("baseline").hidden=!series.some(s=>s.prev[metric]!=null);
  if(!values.length) {
    plot.innerHTML='<p class="empty">No readings available for this metric.</p>';
    return;
  }
  const narrow=width<490, left=narrow?53:68, right=width-22, top=13, bottom=height-31;
  const low=Math.min(0,...values), high=Math.max(0,...values);
  const rough=(high-low||1)/4, scale=10**Math.floor(Math.log10(rough));
  const step=[1,1.25,1.5,2,2.5,3,4,5,6,8,10].find(s=>s*scale>=rough)*scale;
  const min=Math.floor(low/step)*step, max=Math.ceil((high||(low?0:1))/step)*step;
  const x=i=>series.length===1?(left+right)/2:left+(right-left)*i/(series.length-1);
  const y=v=>bottom-(v-min)*(bottom-top)/(max-min);
  let svg=`<defs><linearGradient id="wash" x1="0" y1="0" x2="0" y2="1"><stop stop-color="var(--gold)" stop-opacity=".29"/><stop offset="1" stop-color="var(--gold)" stop-opacity=".01"/></linearGradient></defs>`;
  for(let v=min;v<=max+step/100;v+=step) {
    const value=Math.abs(v)<step/1000?0:v;
    const tick=(metric==="unit" || metric==="cost"?"$":"")+value.toLocaleString("en-US",{
        maximumSignificantDigits:4,notation:Math.abs(value)>=10000?"compact":"standard"})+
        (metric==="rate"?"%":metric==="peak"?" ms":"");
    svg+=`<path d="M${left} ${y(value)}H${right}" stroke="var(--line)" stroke-dasharray="3 3"/>
      <text x="${left-10}" y="${y(value)+4}" text-anchor="end">${tick}</text>`;
  }
  const ticks=Math.min(series.length,Math.max(2,Math.floor((right-left)/61)+1));
  for(let i=0;i<ticks;i++) {
    const j=Math.round(i*(series.length-1)/(ticks-1||1));
    svg+=`<text x="${x(j)}" y="${height-5}" text-anchor="middle">${pretty(series[j].date)}</text>`;
  }
  for(const key of ["prev","now"]) {
    const current=key==="now", color=current?"var(--amber-line)":"var(--baseline)";
    const points=series.map((s,i)=>s[key][metric]==null?null:[x(i),y(s[key][metric])]);
    if(current && points.every(Boolean))
      svg+=`<path d="${line(points)}L${x(points.length-1)} ${y(0)}H${x(0)}Z" fill="url(#wash)"/>`;
    svg+=`<path d="${line(points)}" fill="none" stroke="${color}" stroke-width="${current?2.8:2}" stroke-linejoin="round" stroke-dasharray="${current?"none":"5 5"}"/>`;
    for(const [i,p] of points.entries()) {
      if(p && (points.length<20 || (!points[i-1] && !points[i+1])))
        svg+=`<circle cx="${p[0]}" cy="${p[1]}" r="${current?4.2:3}" fill="${color}" stroke="white" stroke-width="1.7"/>`;
    }
  }
  plot.innerHTML=`<svg width="100%" height="100%" role="img" aria-label="Daily ${label} in the selected and preceding periods">${svg}<path id="guide" stroke="var(--amber)" stroke-dasharray="3 3"/></svg>`;
  plot.onpointermove=e=>{
    const pos=e.clientX-plot.getBoundingClientRect().left;
    const i=Math.max(0,Math.min(series.length-1,Math.round((pos-left)*(series.length-1)/(right-left))));
    const s=series[i];
    $("guide").setAttribute("d",`M${x(i)} ${top}V${bottom}`);
    tip.textContent=pretty(s.date)+"   "+fmt(metric,s.now[metric])+"\n"+pretty(s.previous)+"   "+fmt(metric,s.prev[metric]);
    tip.hidden=false;
    tip.style.left=Math.max(4,Math.min(width-tip.offsetWidth+18,x(i)+32))+"px";
    tip.style.top="52px";
  };
  plot.onpointerleave=()=>{tip.hidden=true;$("guide")?.removeAttribute("d")};
}

function highlights(groups, regions) {
  const flagged=groups.filter(g=>g.flags.length).sort((a,b)=>
    (b.now.errors-b.prev.errors)-(a.now.errors-a.prev.errors)||a.name.localeCompare(b.name));
  $("flag-count").textContent=flagged.length+" flagged";
  $("highlights").replaceChildren();
  for(const {name,now,prev,flags} of flagged) {
    const btn=document.createElement("button");
    const cost=flags[0]==="unit";
    btn.className="finding"+(cost?" cost":"");
    const descriptions=flags.map(k=>{
      const label=metrics.find(m=>m[0]===k)[1];
      return label+" rose from "+fmt(k,prev[k])+" to "+fmt(k,now[k])+".";
    });
    btn.innerHTML=`<i>${icon(cost?"unit":"alert")}</i><span><strong>${escapeText(name)}</strong><p>${descriptions.join(" ")}</p></span>${icon("right")}`;
    btn.onclick=()=>{ $("service").value=name;metric=flags[0];dimension="region";update() };
    $("highlights").append(btn);
  }
  if($("service").value && !$("region").value && regions.length>1) {
    const top=regions.filter(r=>r.name && r.ready && r.now.errors>r.prev.errors)
      .sort((a,b)=>(b.now.errors-b.prev.errors)-(a.now.errors-a.prev.errors))[0];
    if(top) {
      const btn=document.createElement("button");
      btn.className="finding";
      btn.innerHTML='<i>'+icon("globe")+'</i><span><strong>'+escapeText(top.name)+
        '</strong><p>Largest increase by region, with '+num(top.now.errors-top.prev.errors)+
        ' more errors than the prior period.</p></span>'+icon("right");
      btn.onclick=()=>{ $("region").value=top.name;metric="rate";dimension="date";update() };
      $("highlights").append(btn);
    }
  }
  if(!$("highlights").childElementCount) {
    const all=groups.every(g=>g.ready);
    $("highlights").innerHTML=`<p class="empty">${!selected.length?"No records match these filters.":all?
      "No service crossed a review threshold. Select a metric to explore daily changes.":
      "Some days are missing. Only services with both periods covered can be compared."}</p>`;
  }
}
function table() {
  const columns=[[null,dimension[0].toUpperCase()+dimension.slice(1)],["requests","Requests"],
    ["errors","Errors"],["rate","Error rate"],["peak","Peak p95"],["cost","Total cost"],["unit","Cost / 1k"]];
  for(const btn of document.querySelectorAll("[data-group]")) btn.setAttribute("aria-pressed",btn.dataset.group===dimension);
  $("count").textContent=showing.length;
  $("head").innerHTML="<tr>"+columns.map(([key,label])=>`<th ${key===sortKey?'aria-sort="'+(ascending?"ascending":"descending")+'"':""}><button>${label} ${key===sortKey?(ascending?"↑":"↓"):""}</button></th>`).join("")+(dimension==="date"?"":"<th>Review</th>")+"</tr>";
  $("head").querySelectorAll("button").forEach((b,i)=>b.onclick=()=>{
    const key=columns[i][0];
    ascending=sortKey===key?!ascending:key===null;
    sortKey=key;page=0;table();
  });
  showing.sort((a,b)=>{
    if(sortKey===null) return a.name.localeCompare(b.name)*(ascending?1:-1);
    const av=a.now[sortKey],bv=b.now[sortKey];
    if(av==null || bv==null) return Number(av==null)-Number(bv==null);
    return (av-bv)*(ascending?1:-1)||a.name.localeCompare(b.name);
  });
  const visible=printing?showing:showing.slice(page*perPage,(page+1)*perPage);
  $("order").replaceChildren(...columns.map(([key,label])=>new Option(label,key||"")));
  $("order").value=sortKey||"";
  $("direction").textContent=ascending?"↑":"↓";
  $("body").replaceChildren();
  for(const row of visible) {
    const tr=document.createElement("tr"), name=escapeText(row.name||"Unspecified");
    const health=!row.ready?["gap","Partial"]:row.flags.length?["watch","Check"]:["","No flag"];
    tr.innerHTML="<td>"+(dimension==="date"||!row.name?name:`<button>${name}</button>`)+"</td>"+
      columns.slice(1).map(([k])=>`<td class="${row.flags?.includes(k)?"bad":""}">${fmt(k,row.now[k])}</td>`).join("")+
      (dimension==="date"?"":`<td><span class="flag ${health[0]}">${health[1]}</span></td>`);
    const drill=tr.querySelector("button");
    columns.forEach(([,label],i)=>tr.cells[i].dataset.label=label);
    if(drill) drill.onclick=()=>{ $(dimension).value=row.name;dimension=dimension==="service"?"region":"date";update() };
    $("body").append(tr);
  }
  if(!visible.length) $("body").innerHTML='<tr><td colspan="8" class="empty">No matching records</td></tr>';
  $("pages").hidden=showing.length<=perPage;
  $("prev").disabled=page===0;
  $("next").disabled=(page+1)*perPage>=showing.length;
  $("page").textContent=`${page+1} / ${Math.ceil(showing.length/perPage)}`;
}

function update() {
  const days=(dateMs(end)-dateMs(start))/86400000+1, previous=offset(start,-days);
  const rows=data.rows.filter(r=>r.date>=previous && r.date<=end &&
    (!$("service").value || r.service===$("service").value) &&
    (!$("region").value || r.region===$("region").value));
  selected=rows.filter(r=>r.date>=start);
  $("export").disabled=!selected.length;
  $("dates").textContent=rangeText(start,end);
  $("from").value=start;
  $("to").value=end;
  $("range").open=false;
  $("invalid").textContent="";
  $("subtitle").textContent=rangeText(start,end)+"  vs  "+rangeText(previous,offset(start,-1))+
    [$("service").value,$("region").value].filter(Boolean).map(t=>" · "+t).join("");
  const grouped=group(rows,"date");
  series=Array.from({length:days},(_,i)=>{
    const date=offset(start,i), prev=offset(previous,i);
    return {date,previous:prev,now:totals(grouped.get(date)),prev:totals(grouped.get(prev))};
  });
  const result=compare(rows,days);
  const notes=data.quality.warnings.slice();
  if(!selected.length) notes.unshift("No records for this selection. Try resetting filters.");
  else if(!result.ready) notes.unshift("Some days or series are missing. Changes are hidden for incomplete comparisons.");
  $("notes").hidden=!notes.length;
  $("note-title").textContent=notes.length===1?notes[0]:notes.length+" data quality notes";
  $("checks").innerHTML=notes.map(v=>"<li>"+escapeText(v)+"</li>").join("");
  const count=new Set(selected.map(r=>r.service)).size;
  $("coverage").textContent=num(selected.length)+" daily record"+(selected.length===1?"":"s")+" · "+num(count)+(count===1?" service":" services");
  cards(result);
  chart();
  const services=Array.from(group(rows,"service"),([name,bucket])=>({name,...compare(bucket,days)}));
  const regions=Array.from(group(rows,"region"),([name,bucket])=>({name,...compare(bucket,days)}));
  highlights(services,regions);
  showing=dimension==="service"?services:dimension==="region"?regions:
    series.filter(s=>s.now.requests!=null).map(s=>({name:s.date,now:s.now}));
  page=0;
  table();
}

$("source").textContent=data.demo?"Demo data":"Offline report";
document.title=$("title").textContent=data.title;
$("rules").textContent=`Review a service when its error rate rises by at least ${rules.error_points} percentage points with ${rules.extra_errors} or more extra errors, its peak p95 rises by at least ${Math.round(100*rules.latency_ratio-100)}% and ${rules.latency_ms} ms, or its cost per 1,000 requests rises by at least ${Math.round(100*rules.unit_ratio-100)}% from a positive base. These comparisons use the immediately preceding period of equal length.`;
for(const key of ["service","region"]) {
  const values=[...new Set(data.rows.map(r=>r[key]).filter(Boolean))].sort();
  $(key).add(new Option("All "+key+"s",""));
  for(const v of values) $(key).add(new Option(v,v));
  $(key).disabled=!values.length;
  $(key).onchange=update;
}
for(const id of ["from","to"]) { $(id).min=first;$(id).max=last }
$("apply").onclick=()=>{
  if(!$("from").checkValidity()||!$("to").checkValidity()||$("from").value>$("to").value) {
    $("invalid").textContent="Choose dates in order between "+first+" and "+last+".";
    return;
  }
  start=$("from").value;end=$("to").value;update();
};
for(const b of document.querySelectorAll("[data-days]")) b.onclick=()=>{
  const n=Number(b.dataset.days);
  end=last;
  start=n && offset(last,1-n)>=first?offset(last,1-n):first;
  update();
};
document.addEventListener("click",e=>{ if(!$("range").contains(e.target)) $("range").open=false });
document.addEventListener("keydown",e=>{ if(e.key==="Escape") $("range").open=false });
for(const b of document.querySelectorAll("[data-group]")) b.onclick=()=>{
  dimension=b.dataset.group;sortKey=dimension==="date"?null:"errors";ascending=dimension==="date";update();
};
$("reset").onclick=()=>{
  $("service").value=$("region").value="";
  start=data.period.start;end=data.period.end;
  dimension="service";sortKey="errors";ascending=false;metric="rate";update();
};
$("prev").onclick=()=>{page--;table()};
$("order").onchange=()=>{sortKey=$("order").value||null;page=0;table()};
$("direction").onclick=()=>{ascending=!ascending;page=0;table()};
$("next").onclick=()=>{page++;table()};
$("print").onclick=()=>window.print();
window.onbeforeprint=()=>{printing=true;table();chart()};
window.onafterprint=()=>{printing=false;table();chart()};
$("export").onclick=()=>{
  const quote=v=>'"'+String(v??"").replaceAll('"','""')+'"';
  const text=v=>quote(/^[=+@\-\t\r]/.test(v)?"'"+v:v);
  const lines=["date,service,region,requests,errors,peak_reported_p95_ms,cost_usd"];
  for(const r of selected)
    lines.push([r.date,text(r.service),text(r.region),r.requests,r.errors,r.p95_ms,r.micros===null?"":r.micros/1e6].join(","));
  const anchor=document.createElement("a");
  anchor.href=URL.createObjectURL(new Blob([lines.join("\r\n")+"\r\n"],{type:"text/csv;charset=utf-8"}));
  anchor.download=`service-usage-${start}-${end}.csv`;
  anchor.click();
  setTimeout(()=>URL.revokeObjectURL(anchor.href),1000);
};
update();
new ResizeObserver(chart).observe($("plot"));
