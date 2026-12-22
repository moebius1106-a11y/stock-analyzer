export default function({parentElement:root,data:d}){
 if(!d||!Array.isArray(d.bars)||!d.bars.length)return;
 const bars=d.bars,N=bars.length,last=N-1, pivots=d.pivots;
 const esc=x=>String(x??'').replace(/[&<>"']/g,k=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[k]));
 const formatters=new Map();
 const valid=Number.isFinite, fmt=(v,n=2)=>{
   if(!valid(v))return '—';
   if(!formatters.has(n))formatters.set(n,new Intl.NumberFormat('en-US',{minimumFractionDigits:n,maximumFractionDigits:n}));
   return formatters.get(n).format(v);
 };
 const sign=(x,n=2)=>valid(x)?(x>0?'+':'')+fmt(x,n):'—';
 const pct=(a,b)=>valid(a)&&b>0?100*(a-b)/b:null;
 const tone=x=>x>0?'rise':x<0?'fall':'';
 const day=!d.dark;
 const [red,green,cyan,gold,blue,muted]=day?
   ['#ca2542','#03805b','#007974','#a35c00','#225bc9','#526980']:
   ['#ff7c83','#42dca0','#69e8d6','#ffcb6b','#77b5ff','#9db3ca'];
 const old=root.__desk;
 const same=old?.symbol===d.symbol&&old.init===d.mode;
 const previous=root.querySelector('section.tw');
 const signature=JSON.stringify(d);
 // Reattach observers without replacing live controls or redrawing identical bars.
 if(same&&previous===old.host&&old.signature===signature&&old.attach)return old.attach();
 const focused=previous?.querySelector(':focus');
 const focusKey=focused&&[...previous.querySelectorAll('button,select,.plot')].indexOf(focused);
 const K=d.kbar&&d.kbar.ok?d.kbar:null;
 const s=same?old:{symbol:d.symbol,init:d.mode,mode:d.mode==='technical'?'candle':d.mode,count:d.mode==='wave'?120:60,metric:'volume',date:null,guide:K?'kbar':null,kb:true};
 if(s.guide==='kbar'&&!K)s.guide=null;   // 沒有 K 棒解讀時不可沿用上一次的展開狀態
 root.__desk=s;
 const choice=bars.findIndex(b=>b.date===s.date);
 let selected=choice<0?last:choice;
 const names={volume:'成交量',osc:'MACD',rsi:'RSI',k:'KD',atr:'ATR',adx:'ADX',cci:'CCI',obv:'OBV',mfi:'MFI',flow:'價量淨流',upper:'布林帶'};
 const metrics=Object.keys(names),first=metrics.slice(0,4);
 const icons={candle:'<path d="M6 2v5m0 10v5M3 7h6v10H3zM17 2v3m0 8v9M14 5h6v8h-6z"/>',wave:'<path d="m2 18 6-11 5 7 6-10 3 4"/>',line:'<path d="m2 17 6-5 4 3 9-11M15 4h6v6"/>'};
 const icon=k=>'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" aria-hidden="true">'+icons[k]+'</svg>';
 const btn=(act,k,text,title='')=>'<button type="button" data-'+act+'="'+k+'"'+(title?' aria-label="'+title+'"':'')+'>'+text+'</button>';
 const lastBar=bars[last], q=valid(d.price)?d.price:lastBar.close;
 const change=valid(d.price)?d.pct:pct(q,bars[last-1]?.close);
 const prevPrice=s.prev;s.prev=q;
 const changed=valid(prevPrice)&&prevPrice!==q&&valid(d.price)&&s.lastDate===lastBar.date;
 s.lastDate=lastBar.date;
 const code=d.symbol.replace(/\.TWO?$/,'');
 const fact=(a,b)=>'<div class="fact"><span>'+a+'</span><b>'+b+'</b></div>';
 function recentTrend(){
  const prices=bars.slice(-20).map(b=>b.close);
  if(prices.length<2||!prices.every(valid))return '';
  const lo=Math.min(...prices),hi=Math.max(...prices);
  const y=x=>hi===lo?21:36-(x-lo)*30/(hi-lo);
  const trend=prices.map((p,i)=>(i?'L':'M')+(4+i*120/(prices.length-1)).toFixed(1)+','+y(p).toFixed(1)).join(' ');
  const color=day?'#2069d5':'#73c3ff';
  return '<button type="button" class="spark-jump" data-jump="plot" aria-label="近 '+prices.length+' 筆日 K 走勢，跳至互動圖"><svg class="spark" viewBox="0 0 128 42" aria-hidden="true">'+
    '<path d="'+trend+' L124,41 H4 Z" fill="'+color+'" opacity=".11"/><path class="spark-ink" d="'+trend+'" pathLength="1" fill="none" stroke="'+color+'" stroke-width="2.2" stroke-linejoin="round"/>'+
    '<circle cx="124" cy="'+y(prices.at(-1))+'" r="3.1" fill="'+color+'"/></svg><span>看大圖 ↓</span></button>';
 }
 const host=document.createElement('section');
 host.className=(day?'tw day':'tw')+(same?'':' first-view');host.setAttribute('aria-label','技術圖表與逐點解讀');
 host.innerHTML='<div class="top"><div><div class="brand">'+esc(d.name)+(code?'<span class="code">'+esc(code)+'</span>':'')+'</div><div class="feed"><i class="'+(d.note.includes('盤中')?'hot':'')+'"></i>'+esc(d.status||d.note)+'</div></div>'+
 recentTrend()+'<div class="quote '+(changed?'changed '+tone(q-prevPrice):'')+'"><b>'+fmt(q)+'</b><span class="'+tone(change)+'">'+(valid(change)?(change>0?'▲ ':change<0?'▼ ':'＝ ')+sign(change)+'%':'待核對')+'</span></div>'+
 '<div class="facts">'+fact('日 K',esc(lastBar.date).slice(-5))+fact('最高',fmt(lastBar.high))+fact('最低',fmt(lastBar.low))+fact('成交'+d.unit,fmt(lastBar.volume,0))+'</div></div>'+
 '<div class="reader"><div class="brief"></div><div class="choices" role="group" aria-label="新手導讀">'+
 (K?btn('guide','kbar','K棒解讀'):'')+btn('guide','compare','多空對照')+(d.mode==='technical'?'':btn('guide','flow','三大法人'))+btn('guide','help','怎麼看圖')+'</div></div><div class="explainer" hidden></div>'+
 '<div class="grid"><div class="art"><div class="tools"><div class="tabset" role="group" aria-label="圖形">'+
 btn('mode','candle',icon('candle')+'日 K')+btn('mode','line',icon('line')+'收盤線')+(d.mode==='technical'?'':btn('mode','wave',icon('wave')+'波浪'))+
 '</div><div class="period" role="group" aria-label="顯示交易日">'+[20,60,120].map(c=>btn('count',c,c+'日')).join('')+(K?btn('kb','1','K棒標記','在圖上標出 K 棒型態、缺口與頸線'):'')+'</div></div>'+
 '<div class="legend"></div><div class="point-read"></div>'+
 '<div class="session-range"><div class="range-title"><b></b><span></span></div>'+
 '<div class="range-row"><span class="low"></span><div class="track" aria-hidden="true"><i class="range-fill"></i><i class="range-open"></i><i class="range-close"></i></div><span class="high"></span></div></div>'+
 '<div class="plot" tabindex="0" role="slider" aria-label="逐日檢視，左右鍵切換，End 回最新"></div>'+
 '<div class="chart-info"><div class="picks" role="group" aria-label="副圖技術指標">'+first.map(m=>btn('metric',m,names[m])).join('')+
 '<select aria-label="更多技術指標"><option value="" disabled>更多指標</option>'+metrics.slice(4).map(m=>'<option value="'+m+'">'+names[m]+'</option>').join('')+'</select></div><span class="guide">點圖或左右滑動查看</span></div>'+
 '<div class="waves"></div></div><div class="side"><div class="side-head"></div><div class="ohlc"></div><div class="interp" aria-live="polite"></div><div class="detail"></div>'+
 '<div class="step">'+btn('step',-1,'‹ 前一筆')+'<button type="button" class="reset" data-step="0">回到最新</button>'+btn('step',1,'後一筆 ›')+'</div></div></div>'+
 '<div class="below"><span>'+esc(d.note)+'　·　'+esc(d.feed||'點選圖中任一交易日')+'</span><span class="extra"></span></div>';
 if(previous)previous.replaceWith(host);else root.appendChild(host);
 // R5：價格改變時由舊價平滑補間到新價（約 0.5 秒）；減少動態效果時直接顯示新價。
 if(changed&&!matchMedia('(prefers-reduced-motion: reduce)').matches){
  const qb=host.querySelector('.quote b'),from=prevPrice,t0=performance.now(),dur=520,ease=t=>1-Math.pow(1-t,3);
  const tick=now=>{if(!qb||!qb.isConnected)return;const k=Math.min(1,(now-t0)/dur);qb.textContent=fmt(k<1?from+(q-from)*ease(k):q);if(k<1)requestAnimationFrame(tick);};
  if(qb){qb.textContent=fmt(from);requestAnimationFrame(tick);}
 }
 const $=q=>host.querySelector(q), plot=$('.plot');
 const points=()=>pivots.filter(p=>p.i>=Math.max(0,N-s.count));
 let width=0,layout,raf=0,force=!same;
 const barDate=t=>String(t).replaceAll('-','/').slice(-5);
 const range=$('.session-range'), track=$('.track');
 function readRange(b,i){
  const gap=b.high-b.low, flat=gap<=0, provisional=i===last&&d.note.startsWith('盤中暫估');
  const ratio=v=>flat?.5:Math.min(1,Math.max(0,(v-b.low)/gap));
  const pos=ratio(b.close);
  range.querySelector('b').textContent=(i===last?'最新':'選取')+' '+barDate(b.date)+' · 日內位置';
  range.querySelector('.range-title span').textContent=flat?'全日同價':('│ 開盤　● '+(provisional?'現價':'收盤')+' '+Math.round(pos*100)+'%');
  range.querySelector('.low').textContent='低 '+fmt(b.low);
  range.querySelector('.high').textContent=fmt(b.high)+' 高';
  range.title='從最低價到最高價的位置，0% 是最低，100% 是最高。';
  track.style.setProperty('--pos',(pos*100)+'%');
  track.style.setProperty('--base',(ratio(b.open)*100)+'%');
  track.style.setProperty('--fraction',flat?0:pos);
  track.style.setProperty('--signal',b.close>b.open?red:b.close<b.open?green:blue);
  track.classList.toggle('flat',flat);
 }
 function guide(i) {
  const b=bars[i], oldBar=bars[i-1], diff=pct(b.close,oldBar?.close), position=pct(b.close,b.ma20);
  const when=i===last?'最新日 K':'選取日 K';
  const summary=valid(diff)?(diff===0?'與前日持平':'較前日'+(diff>0?'上漲 ':'下跌 ')+fmt(Math.abs(diff))+'%'):'前一日資料不足';
  const average=valid(position)?(position===0?'與月線相同':(position>0?'高於':'低於')+'月線 '+fmt(Math.abs(position))+'%'):'月線待核對';
  $('.brief').innerHTML='<b>'+when+' · '+esc(barDate(b.date))+'</b><span>'+summary+'，'+average+'。</span>';
  const box=$('.explainer');
  host.querySelectorAll('[data-guide]').forEach(el=>{
    const on=s.guide===el.dataset.guide;
    el.classList.toggle('on',on);el.setAttribute('aria-expanded',String(on));
  });
  box.hidden=!s.guide;
  if(!s.guide)return;
  let text='';
  if(s.guide==='compare'){
   const rules=[['當日漲跌',b.close,oldBar?.close,'前收'],['短期位置',b.close,b.ma5,'5 日均價'],
    ['中期位置',b.close,b.ma20,'20 日均價'],['長期位置',b.close,b.ma60,'60 日均價']];
   const validRules=rules.filter(([,v,base])=>valid(v)&&valid(base)&&base>0);
   const up=validRules.filter(([,v,base])=>v>base).length;
   const down=validRules.filter(([,v,base])=>v<base).length;
   const flat=validRules.length-up-down;
   text='<div class="score"><b class="rise">高於 '+up+' 項</b><span>相同 '+flat+' · 缺值 '+(rules.length-validRules.length)+'</span><b class="fall">低於 '+down+' 項</b></div>'+
     '<div class="balance"><i style="width:'+25*up+'%"></i><i style="width:'+25*down+'%"></i></div><div class="evidence">'+
     rules.map(([title,v,base,ref])=>{
       const n=pct(v,base);
       return '<div>'+title+'<b class="'+tone(n)+'">'+(valid(n)?sign(n)+'%':'待核對')+'</b><small>'+ref+' '+fmt(base)+'</small></div>';
     }).join('')+'</div><div class="ex-note">以 '+esc(b.date)+' 的日 K 價格 '+fmt(b.close)+' 比對四個基準。條件彼此相關，數量不代表勝率。</div>';
  }else if(s.guide==='flow'){
   const amounts=d.institutions||[], labels=['外陸資','投信','自營商','合計'];
   const peak=Math.max(1,...amounts.filter(valid).map(Math.abs));
   text='<b>盤後買賣超 · '+esc(d.inst_day||'日期待核對')+'</b>';
   if(amounts.some(valid))text+='<div class="evidence">'+labels.map((label,j)=>{
     const n=amounts[j];
     return '<div>'+label+'<b class="'+tone(n)+'">'+(valid(n)?sign(n,3):'待核對')+'</b><div class="flowbar"><i style="background:'+(n>0?red:green)+';width:'+(valid(n)?Math.abs(n)/peak*100:0)+'%"></i></div></div>';
   }).join('')+'</div><div class="ex-note">單位為張。正值是買超，負值是賣超。此為最近取得的證交所日報，不隨日 K 選點改變。</div>';
   else text+='<div class="ex-note">此標的暫無可核對的上市法人日報。可到「籌碼研究」查看來源與涵蓋範圍。</div>';
  }else if(s.guide==='kbar'){
   const sm=K.summary, cls=sm.tone==='bull'?'rise':sm.tone==='bear'?'fall':'';
   text='<div class="kread"><b class="'+cls+'">'+esc(sm.title)+'</b><ol>'+sm.lines.map(t=>'<li>'+esc(t)+'</li>').join('')+'</ol>'+
     '<div class="knext">'+esc(sm.next)+'</div><div class="ex-note">模組 47 價格行為與 SMC 聰明錢。圖上標記：紅色標籤＝偏多訊號、綠色標籤＝轉弱警示（台股紅漲綠跌）；HH／HL＝高點、低點越墊越高，LH／LL＝越來越低；青／金色塊＝缺口（FVG）支撐／壓力，藍色塊＝訂單塊（OB）；虛線＝頸線。'+
     '形態不是進場理由，要等下一根收盤確認；位置比形狀重要。規則式判讀，未經回測校準，條件檢核，不是買賣建議。</div></div>';
  }else{
   text='<div class="learn"><div><b>01　看日期</b>上方是最近報價。點圖或用左右鍵，讀取該日的開、高、低、收。</div>'+
        '<div><b>02　看形狀</b>紅 K 代表收高於開盤，綠 K 代表收低。細線兩端是當天高低點，收盤線連起每日收價。</div>'+
        '<div><b>03　看變化</b>MA20 是 20 天平均價。下方柱高代表成交量。'+(d.mode==='technical'?'切換副圖可讀指標說明。':'切到波浪，點金色轉折看說明，問號是暫定點。')+'</div></div>';
  }
  if(box.innerHTML!==text)box.innerHTML=text;
 }
 // R11：K 棒解讀疊圖（缺口色塊、頸線、HH/HL、型態標籤、突破與掃流動性）。所有標籤共用避讓，不互相蓋住。
 function kOverlay(a,x,y,step,L,R,T,B,txt,line,rect){
  let g='',labels='';const used=[], bull=red,bear=green,clip=v=>Math.max(T+2,Math.min(B-2,v));
  const view=bars.slice(a);   // 先保留圖上原本的區間最高、最低價標籤位置
  for(const hi of [true,false]){
   const p=hi?Math.max(...view.map(b=>b.high)):Math.min(...view.map(b=>b.low)),k=view.findIndex(b=>(hi?b.high:b.low)===p);
   if(k>=0)used.push([x(a+k)+(x(a+k)>R*.6?-30:30),y(p)+(hi?-21:5),70]);
  }
  const tw=t=>Math.max(26,[...String(t)].reduce((n,ch)=>n+(ch.charCodeAt(0)>255?11.5:6.5),0)+12);
  function pill(u,v,text,col,dir,ax,ay){
   const w=tw(text),u0=u;u=Math.max(L+w/2,Math.min(R-w/2,u));
   const hit=vv=>used.some(z=>Math.abs(z[0]-u)<(z[2]+w)/2+2&&Math.abs(z[1]-vv)<19), lo=T-16, hi=B+4, v0=Math.max(lo,Math.min(hi,v));
   v=v0;
   for(let k=0;k<10&&hit(v);k++){v+=dir*19;if(v<lo||v>hi){dir=-dir;v=v0+dir*19*(k+1)}}   // 碰到邊界就改往另一邊找空位
   v=Math.max(lo,Math.min(hi,v));used.push([u,v,w]);
   if(valid(ay)&&Math.abs(v-v0)>=19)labels+=line(valid(ax)?ax:u0,ay,u,v<ay?v+17:v,col,'2 2',1);   // 標籤被擠開時拉一條細線指回原位
   labels+=rect(u-w/2,v,w,17,(day?'#ffffffee':'#0b1626ee'),8)+'<rect x="'+(u-w/2)+'" y="'+v+'" width="'+w+'" height="17" rx="8" fill="none" stroke="'+col+'" stroke-width="1.2"/>'+txt(u,v+12.5,text,col,'middle',10.5);
  }
  const fl=K.flag;
  if(fl&&fl.i1>=a){   // 牛旗：旗桿（左側括號）＋旗子上下緣（斜線）＋停損與目標
   const px0=x(Math.max(a,fl.pole_i0))-step*.8, t0=x(Math.max(a,fl.i0)), t1=x(fl.i1);
   const yy=v=>y(v);
   g+=line(px0,yy(fl.pole_lo),px0,yy(fl.top),gold,'',2)+line(px0,yy(fl.pole_lo),px0+5,yy(fl.pole_lo),gold,'',2)+line(px0,yy(fl.top),px0+5,yy(fl.top),gold,'',2);
   pill(px0-4,(yy(fl.pole_lo)+yy(fl.top))/2-8,'旗桿',gold,1);
   g+=line(t0,yy(fl.up0),t1,yy(fl.up1),gold,'',1.8)+line(t0,yy(fl.lo0),t1,yy(fl.lo1),gold,'4 3',1.4);
   pill((t0+t1)/2,Math.min(yy(fl.up0),yy(fl.up1))-24,fl.status==='broken'?'旗子・已站上':'旗子・等站上',gold,-1,(t0+t1)/2,(yy(fl.up0)+yy(fl.up1))/2);
   if(yy(fl.stop)>=T&&yy(fl.stop)<=B){g+=line(t1-step*4,yy(fl.stop),R,yy(fl.stop),green,'3 3',1.2);pill(R-34,yy(fl.stop)+3,'停損',green,1)}
   if(yy(fl.target)>=T&&yy(fl.target)<=B){g+=line(t1-step*4,yy(fl.target),R,yy(fl.target),red,'3 3',1.2);pill(R-34,yy(fl.target)-20,'目標',red,-1)}
   else if(yy(fl.target)<T)pill(R-52,T-14,'目標 '+fmt(fl.target)+' ↑',red,1);   // 目標在圖外時標在上緣
   if(yy(fl.stop)>B)pill(R-52,B-14,'停損 '+fmt(fl.stop)+' ↓',green,-1);
  }
  for(const z of K.fvg||[]){
   const x0=Math.max(L,x(Math.max(a,z.i0))-step/2),y1=clip(y(z.hi)),y2=clip(y(z.lo));
   if(y2-y1<1)continue;
   const col=z.role==='support'?cyan:gold;
   g+='<rect x="'+x0+'" y="'+y1+'" width="'+(R-x0)+'" height="'+Math.max(2,y2-y1)+'" fill="'+col+'" opacity=".13"/>'+line(x0,y1,R,y1,col,'2 3',.8)+line(x0,y2,R,y2,col,'2 3',.8);
   pill(x0+tw(z.label)/2+2,z.role==='support'?y2+3:y1-20,z.label,col,z.role==='support'?1:-1);
  }
  const ob=K.smc&&K.smc.ob;
  if(ob&&ob.i0>=a-60){   // 訂單塊 OB：用力突破前的最後一根綠 K
   const x0=Math.max(L,x(Math.max(a,ob.i0))-step/2),y1=clip(y(ob.hi)),y2=clip(y(ob.lo));
   if(y2-y1>=1){g+='<rect x="'+x0+'" y="'+y1+'" width="'+(R-x0)+'" height="'+Math.max(2,y2-y1)+'" fill="'+blue+'" opacity=".12"/>';pill(x0+30,y2+3,'訂單塊 OB',blue,1)}
  }
  for(const v of K.levels||[]){
   const yy=y(v.value);if(yy<T||yy>B)continue;
   const x0=Math.max(L,x(Math.max(a,v.i0)));
   g+=line(x0,yy,R,yy,gold,'6 4',1.6);pill(x0+tw(v.label)/2+2,yy-20,v.label,gold,-1);
  }
  for(const e of K.events||[]){
   if(e.i<a)continue;
   const xx=x(e.i),yy=y(e.level),col=e.tone==='bull'?bull:bear,x0=Math.max(L,x(Math.max(a,e.i-6)));
   g+=line(x0,yy,xx+step/2,yy,col,'3 3',1.4)+'<circle cx="'+xx+'" cy="'+yy+'" r="4.5" fill="'+col+'"/>';
   pill(xx,e.tone==='bull'?yy+8:yy-25,e.label,col,e.tone==='bull'?1:-1,xx,yy);
  }
  for(const m of (K.marks||[]).filter(m=>m.i>=a&&(m.important||m.i>=last-2))){
   const b=bars[m.i],above=m.tone!=='bull',col=m.tone==='bull'?bull:m.tone==='bear'?bear:gold;
   const mark=m.confirm==='confirmed'?'✓':m.confirm==='failed'?'✗':m.confirm==='pending'?'?':'';
   pill(x(m.i),above?y(b.high)-24:y(b.low)+8,m.short+mark,col,above?-1:1,x(m.i),above?y(b.high):y(b.low));
  }
  for(const sw of K.swings||[]){
   if(sw.i<a||!sw.label)continue;
   const u=x(sw.i),v=y(sw.value)+(sw.kind==='H'?-8:16);
   if(used.some(z=>Math.abs(z[0]-u)<(z[2]+20)/2&&Math.abs(z[1]+8-v)<16))continue;
   g+=txt(u,v,sw.label,(sw.label==='HH'||sw.label==='HL')?bull:bear,'middle',10);
  }
  return g+labels;
 }
 function render(){
  const W=Math.floor(plot.getBoundingClientRect().width);
  if(W<100)return;
  width=W;
  const mobile=W<540, L=5,R=W-(mobile?53:63),T=30,B=mobile?204:249,V=B+38,D=V+(mobile?65:81),H=D+26;
  const a=Math.max(0,N-s.count), data=bars.slice(a),step=(R-L)/data.length;
  const x=i=>L+(i-a+.5)*step;
  if(selected<a){selected=last;s.date=null}
  const wave=s.mode==='wave', ps=points();
  const curves=s.metric==='upper'?[['upper',blue,'上軌'],['ma20',gold,'中軌'],['lower',cyan,'下軌']]:[['ma5',gold,'MA5'],['ma20',blue,'MA20'],['ma60',(day?'#7144bd':'#d2a4ff'),'MA60']];
  const vals=data.flatMap(b=>[b.low,b.high,...(wave?[]:curves.map(k=>b[k[0]]))]).filter(valid);
  const max=Math.max(...vals),min=Math.min(...vals),range=max-min||max*.02||1;
  const y=v=>B-(v-min+range*.06)/(range*1.12)*(B-T);
  const txt=(u,v,t,color=muted,anchor='start',sz=11)=>'<text x="'+u+'" y="'+v+'" fill="'+color+'" text-anchor="'+anchor+'" font-size="'+sz+'">'+esc(t)+'</text>';
  const rect=(u,v,w,h,fill,r=0)=>'<rect x="'+u+'" y="'+v+'" width="'+w+'" height="'+h+'" rx="'+r+'" fill="'+fill+'"/>';
  const line=(x1,y1,x2,y2,stroke,dash='',w=1)=>'<line x1="'+x1+'" x2="'+x2+'" y1="'+y1+'" y2="'+y2+'" stroke="'+stroke+'" stroke-width="'+w+'" stroke-dasharray="'+dash+'"/>';
  function pathFor(key,f){
   let gap=true,result='';
   data.forEach((b,k)=>{if(valid(b[key])){result+=(gap?'M':'L')+x(a+k).toFixed(2)+' '+f(b[key]).toFixed(2);gap=false}else gap=true});
   return result
  }
  const path=(v,col,w=1.6,fill='none')=>'<path d="'+v+'" stroke="'+col+'" fill="'+fill+'" stroke-width="'+w+'" stroke-linejoin="round" stroke-linecap="round"/>';
  let grid='',body='',over='',sub='';
  const currentY=y(lastBar.close);
  for(let n=0;n<5;n++){
   const val=min+n*(max-min)/4,yy=y(val);
   grid+=line(L,yy,R,yy,(day?'#dae4f1':'#25354a'),'3 4');
   if(Math.abs(yy-currentY)>17)grid+=txt(W-1,yy+4,fmt(val,max>999?0:2),muted,'end')
  }
  const times=mobile?4:6;
  for(let n=0;n<times;n++){
   const i=a+Math.round((data.length-1)*n/(times-1));
   grid+=line(x(i),T,x(i),D,(day?'#dfebf7':'#203047'),'2 5')+txt(n===0?L:n===times-1?R:x(i),D+18,barDate(bars[i].date),muted,n===0?'start':n===times-1?'end':'middle');
  }
  if(s.mode==='line'){
   const p=pathFor('close',y);
   body+='<defs><linearGradient id="shade" x1="0" x2="0" y1="0" y2="1"><stop stop-color="'+cyan+'" stop-opacity=".29"/><stop offset="100%" stop-color="'+cyan+'" stop-opacity=".01"/></linearGradient></defs>'+
         path(p+'L'+x(last)+' '+B+'L'+x(a)+' '+B+'Z','none',0,'url(#shade)')+path(p,cyan,2.3)
  }else{
   const w=Math.max(1,Math.min(18,step*.65));
   data.forEach((b,k)=>{
    const xx=x(k+a),c=b.close>b.open?red:b.close<b.open?green:(day?'#718198':'#a9bfd6');
    body+=line(xx,y(b.high),xx,y(b.low),c,'',step>10?1.4:1)+rect(xx-w/2,Math.min(y(b.open),y(b.close)),w,Math.max(1.3,Math.abs(y(b.open)-y(b.close))),c)
   });
   if(wave)body='<g opacity=".51">'+body+'</g>';
  }
  if(!wave){
   for(const [key,color] of curves)body+=path(pathFor(key,y),color,1.45);
   for(const high of [true,false]){
    const key=high?'high':'low',p=high?Math.max(...data.map(b=>b.high)):Math.min(...data.map(b=>b.low)),i=a+data.findIndex(b=>b[key]===p);
    const xx=x(i),yy=y(p),dir=xx>R*.6?-1:1,ty=yy+(high?-13:13);
    over+=path('M'+xx+' '+yy+'v'+(ty-yy)+'h'+dir*8,muted,1)+txt(xx+11*dir,ty+4,fmt(p),(day?'#233d5c':'#e1eefc'),dir===1?'start':'end',11);
   }
   if(K&&s.kb&&s.mode==='candle')over=kOverlay(a,x,y,step,L,R,T,B,txt,line,rect)+over;
  }else{
   const occupied=[];
   ps.forEach((p,k)=>{
    const xx=x(p.i),yy=y(p.value),prev=ps[k-1];
    if(prev)over+=line(x(prev.i),y(prev.value),xx,yy,gold,p.pending?'5 4':'',2.25);
    const tag=p.label||(p.kind==='H'?'高':'低'), u=Math.max(L+10,Math.min(R-10,xx));
    let v=yy+(p.kind==='H'?-17:17);
    if(occupied.some(z=>Math.abs(z[0]-u)<23&&Math.abs(z[1]-v)<22))v+=p.kind==='H'?-19:19;
    v=Math.min(B+13,Math.max(11,v));
    const crowd=occupied.some(z=>Math.abs(z[0]-u)<21&&Math.abs(z[1]-v)<20);
    over+='<circle cx="'+xx+'" cy="'+yy+'" r="4" stroke="'+gold+'" stroke-width="2" fill="'+(p.pending?(day?'#ffffff':'#0c1728'):gold)+'"/>';
    if(!crowd){
     occupied.push([u,v]);
     over+=rect(u-10,v-10,20,20,p.pending?(day?'#fff4d6':'#4a3925'):gold,10)+txt(u,v+4,tag,p.pending?gold:(day?'#ffffff':'#302012'),'middle',12);
    }
   })
  }
  over+=line(x(last),currentY,R+3,currentY,cyan,'3 3')+rect(R+2,currentY-10,W-R-2,20,(day?'#d8f7ed':'#17474b'),4)+txt(W-3,currentY+4,fmt(lastBar.close,max>9999?0:2),cyan,'end',11);
  const m=s.metric,keys=m==='k'?['k','d']:m==='osc'?['osc','dif','macd']:m==='upper'?['upper','lower','close']:[m];
  const vv=data.flatMap(b=>keys.map(k=>b[k])).filter(valid);
  const isBars=['volume','flow','osc'].includes(m);
  if(isBars)vv.push(0);
  if(['rsi','k','mfi','adx'].includes(m))vv.push(0,100);
  const low=Math.min(...vv),high=Math.max(...vv);
  const gy=n=>D-(n-low)/(high-low||1)*(D-V);
  if(vv.length&&data.some(b=>valid(b[m]))){
   const compact=n=>Math.abs(n)>=1e6?fmt(n/1e6,1)+'M':Math.abs(n)>=1e4?fmt(n/1000,1)+'k':fmt(n,Math.abs(n)>99?0:2);
   sub+=line(L,V,R,V,(day?'#d6e1f2':'#30425a'))+line(L,D,R,D,(day?'#d6e1f2':'#30425a'))+txt(W,V+6,compact(high),muted,'end')+txt(W,D,compact(low),muted,'end');
   if(isBars){
    sub+=line(L,gy(0),R,gy(0),'#55647a');
    data.forEach((b,k)=>{const h=b[m],c=(m==='volume'?b.close-b.open:h)>=0?red:green,w=Math.min(17,Math.max(1,step*.64));
     if(valid(h)&&h!==0)sub+=rect(x(k+a)-w/2,Math.min(gy(h),gy(0)),w,Math.abs(gy(h)-gy(0)),c)
    });
   }
   if(['rsi','k','mfi'].includes(m))for(const v of (m==='rsi'?[30,70]:[20,80]))sub+=line(L,gy(v),R,gy(v),'#526680','5 4');
   keys.slice(isBars?1:0).forEach((key,k)=>sub+=path(pathFor(key,gy),[cyan,gold,blue][k],1.75));
  }else sub+=txt(R/2,(V+D)/2,'區間資料不足',muted,'middle',13);
  plot.innerHTML='<svg viewBox="0 0 '+W+' '+H+'" height="'+H+'" aria-hidden="true">'+grid+'<g class="'+(force?'reveal':'')+'">'+body+over+sub+'</g><g class="cross"></g></svg>';
  force=false;
  layout={a,x,y,D,B,V,L,R,T,step,txt,line,rect,W,ps,curves,wave};
  plot.setAttribute('aria-valuemin',a+1);plot.setAttribute('aria-valuemax',N);
  const kbb=$('[data-kb]');if(kbb){kbb.classList.toggle('on',s.kb);kbb.setAttribute('aria-pressed',String(s.kb))}
  host.querySelectorAll('[data-mode],[data-count],[data-metric]').forEach(b=>{
   const k=Object.keys(b.dataset)[0],active=String(s[k])===b.dataset[k];
   b.classList.toggle('on',active);b.setAttribute('aria-pressed',String(active))
  });
  const more=$('select');more.value=first.includes(m)?'':m;more.classList.toggle('active',!!more.value);
  $('.waves').innerHTML=wave?(ps.length?'<div class="wave-list" role="group" aria-label="波浪轉折點">'+ps.slice(-8).map((p,j)=>'<button class="'+(p.pending?'pending':'')+'" data-pivot="'+p.i+'" aria-label="'+esc(bars[p.i].date)+' '+(p.kind==='H'?'高點':'低點')+'">'+esc(p.label||barDate(bars[p.i].date))+(p.pending?' ?':'')+'</button>').join('')+'</div>':'<div class="flag">'+esc(d.reason||'這段期間沒有轉折，請切換較長區間。')+'</div>'):'';
  $('.extra').textContent=wave?'實線為歷史轉折，虛線與 ? 為暫定點，後續資料可能改變。':s.mode==='line'?'連線表示各交易日的收盤價格。':'紅棒收高於開盤，綠棒收低於開盤。漲跌幅以昨收為準。'+(K&&s.kb?'標籤 ✓＝已確認、?＝待確認、✗＝失敗；點標籤那一天看白話說明。':'');
  inspect(selected);
 }
 function inspect(i,mark=false){
  if(!layout)return;
  const {a,x,y,D,B,V,L,R,T,step,txt,line,rect,W,ps,curves,wave}=layout;
  selected=Math.min(last,Math.max(a,i));i=selected;
  if(mark)s.date=i===last?null:bars[i].date;
  guide(i);
  const b=bars[i],pre=bars[i-1],pivot=wave&&ps.find(p=>p.i===i);
  readRange(b,i);
  const xx=x(i),yy=y(pivot?pivot.value:b.close);
  plot.setAttribute('aria-valuenow',i+1);
  plot.setAttribute('aria-valuetext',b.date+' 收盤 '+fmt(b.close));
  $('.cross').innerHTML=line(xx,T-5,xx,D,(day?'#3261a6':'#cae8fa'),'3 3')+line(L,yy,R,yy,(day?'#5f7a9e':'#afccdf'),'2 5')+
   '<circle cx="'+xx+'" cy="'+yy+'" r="8" fill="#69e8d62e"/><circle cx="'+xx+'" cy="'+yy+'" r="4.5" stroke="#112236" stroke-width="2" fill="'+(pivot?gold:cyan)+'"/>'+
   txt(L,B+28,names[s.metric]+'   '+fmt(b[s.metric],s.metric==='volume'?0:2)+(s.metric==='volume'?' '+d.unit:''),cyan,'start',12);
  $('.legend').innerHTML=wave?'<b class="warm">'+esc(d.wave||'波浪轉折')+'</b><span>轉折門檻 '+(d.threshold?fmt(d.threshold,1)+'%':'待確認')+'</span>':
   curves.map(([k,c,t])=>'<b style="color:'+c+'"><i></i>'+t+' '+fmt(b[k])+'</b>').join('');
  $('.side-head').innerHTML='<span>選點解讀</span><time>'+esc(b.date)+'</time>';
  $('.ohlc').innerHTML=['開','高','低','收'].map((k,j)=>'<div class="cell"><small>'+k+'</small><b>'+fmt(b[['open','high','low','close'][j]])+'</b></div>').join('');
  const delta=pct(b.close,pre?.close), bodyDiff=b.close-b.open;
  let title=bodyDiff>0?'紅 K · 收高於開盤':bodyDiff<0?'綠 K · 收低於開盤':'十字線 · 開收相同';
  let desc='實體價差 '+fmt(Math.abs(bodyDiff))+'，上影 '+fmt(b.high-Math.max(b.open,b.close))+'、下影 '+fmt(Math.min(b.open,b.close)-b.low)+'。';
  if(valid(delta))desc+='較前一交易日 '+sign(delta)+'%。';
  const km=K&&s.mode==='candle'?(K.marks||[]).find(m=>m.i===i):null, ke=K&&s.mode==='candle'?(K.events||[]).find(e=>e.i===i):null;
  if(km){title=km.name+' · '+({confirmed:'已確認',failed:'訊號失敗',pending:'待確認',open:'未確認'})[km.confirm];desc=km.text+' '+desc}
  if(ke){if(!km)title=ke.label;desc=ke.text+' '+desc}
  if(s.mode==='line'){title='收盤走勢 · '+fmt(b.close);desc=(valid(delta)?'較前一交易日 '+sign(delta)+'%。':'')+(valid(b.ma20)?'收盤位於 20 日均線'+(b.close>=b.ma20?'上':'下')+'方，相距 '+sign(pct(b.close,b.ma20))+'%。':'20 日均線樣本不足。')}
  if(wave){
   if(pivot){
    const prev=pivots[pivots.indexOf(pivot)-1];
    const label=pivot.label;
    title=(label?'浪 '+label+' · ':'')+(pivot.kind==='H'?'高點 ':'低點 ')+fmt(pivot.value);
    desc=(pivot.pending?'暫定端點，尚未確認。':'已達設定的反向幅度。')+(prev?'距前一轉折 '+sign(pct(pivot.value,prev.value))+'%。':'');
    desc+=({'0':'此段計數起點。','1':'第一段推進。','2':'第一段後的修正。','3':'第二段推進。','4':'第三浪後的修正。','5':'候選推進段的末端。',A:'修正的起始段。',B:'修正中的反向段。',C:'候選修正段的末端。'})[label]||'依歷史高低點估算。';
   }else{title='波段內的交易日';desc='這根 K 棒未標為轉折。點金色圓點或下方日期，查看波段起訖與變化。'}
  }
  const compact=pivot?title+(pivot.pending?' · 暫定':''):('收 '+fmt(b.close)+'　'+(wave?'波段內':s.mode==='line'?'走勢':bodyDiff>0?'紅 K':bodyDiff<0?'綠 K':'十字線'));
  $('.point-read').innerHTML='<time>'+esc(barDate(b.date))+'</time><strong>'+esc(compact)+'</strong><b class="'+tone(delta)+'">'+(valid(delta)?'日 '+sign(delta)+'%':'—')+'</b>';
  $('.interp').innerHTML='<strong>'+esc(title)+'</strong>'+esc(desc);
  const m=s.metric,h=b[m];
  const units=d.unit==='張'?' 張':'';
  const meanings={
   volume:valid(b.vol20)&&b.vol20>0?'相當於 20 日均量的 '+fmt(h/b.vol20)+' 倍。柱高是交易量，不代表買賣方向。':'柱高代表成交量，20 日均量尚不足。',
   osc:'DIF '+fmt(b.dif)+'，訊號 '+fmt(b.macd)+'。柱為兩線差值，'+(h>0?'快線在訊號線上方。':h<0?'快線在訊號線下方。':'兩線相等。'),
   rsi:'14 日相對強弱。'+(h>=70?'達 70 以上，近期上漲力道較強。':h<=30?'落在 30 以下，近期下跌力道較強。':'位在 30 至 70 之間。'),
   k:'K '+fmt(b.k)+'、D '+fmt(b.d)+'。K 反映收盤在近期區間的位置，D 為平滑值。',
   atr:'14 日平均真實波幅，相當於收盤的 '+fmt(100*h/b.close)+'%。衡量波動，不判斷方向。',
   adx:'趨勢強度，數值越高代表方向性越強，本身不區分上漲或下跌。',
   cci:'典型價格偏離近期平均的程度，正為高於平均、負為低於平均。',
   mfi:'量價資金流量指標，範圍 0 至 100。反映量價強弱，並非實際資金流入額。',
   obv:'依收盤漲跌加減成交量的累積值，起點取決於資料窗口，宜看變化。',
   flow:'按收盤在當日高低區間的位置分配成交量，為估算值，非主力或法人實際買賣。',
   upper:'上軌 '+fmt(b.upper)+'、下軌 '+fmt(b.lower)+'。藍線為收盤，通道寬度反映波動。'
  };
  $('.detail').innerHTML='<b>'+names[m]+'　'+fmt(h,m==='volume'?0:2)+(['volume','flow','obv'].includes(m)&&valid(h)?units:'')+'</b>'+esc(valid(h)?meanings[m]:'這一天沒有足夠資料計算此指標。');
  host.querySelectorAll('[data-pivot]').forEach(el=>{el.classList.toggle('on',+el.dataset.pivot===i);el.setAttribute('aria-pressed',String(+el.dataset.pivot===i))});
  for(const dir of [-1,1]){
    const el=$('[data-step="'+dir+'"]');el.textContent=dir<0?(wave?'‹ 前轉折':'‹ 前一日'):(wave?'後轉折 ›':'後一日 ›');
    el.disabled=wave?!ps.some(p=>(p.i-i)*dir>0):(dir===1?i>=last:i<=a)
  }
 }
 function pick(ev){
  if(!layout)return;
  const r=plot.getBoundingClientRect(),px=ev.clientX-r.left,py=ev.clientY-r.top;
  const {a,x,y,step,L,ps,wave}=layout;
  let i=Math.floor((px-L)/step)+a;
  if(wave){
   const nearest=ps.map(p=>[Math.hypot(x(p.i)-px,y(p.value)-py),p.i]).sort((p,q)=>p[0]-q[0])[0];
   if(nearest&&nearest[0]<28)i=nearest[1];
  }
  if(i!==selected)inspect(i,true);
 }
 let moveFrame=0;
 function stopMove(){if(moveFrame)cancelAnimationFrame(moveFrame);moveFrame=0}
 plot.onpointerdown=e=>{if(e.isPrimary){stopMove();plot.setPointerCapture(e.pointerId);pick(e)}};
 plot.onpointercancel=stopMove;
 // Mobile WebKit can synthesize a mouse move at the last tap on resize.
 // Only true hover devices or a captured drag should change the inspected bar.
 plot.onpointermove=e=>{
  const hover=e.pointerType==='mouse'&&window.matchMedia('(hover: hover)').matches;
  if(e.isPrimary&&(hover||plot.hasPointerCapture(e.pointerId))){
   stopMove();moveFrame=requestAnimationFrame(()=>{moveFrame=0;pick(e)});
  }
 };
 plot.onkeydown=e=>{
  stopMove();
  if(!layout)return;
  const pos={ArrowLeft:selected-1,ArrowRight:selected+1,Home:layout.a,End:last}[e.key];
  if(valid(pos)){e.preventDefault();inspect(pos,true)}
 };
 host.onclick=e=>{
  stopMove();
  const el=e.target.closest('button');if(!el||el.disabled||!layout)return;
  if(el.dataset.jump){
   plot.focus({preventScroll:true});
   plot.scrollIntoView({block:'center',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
   return
  }
  if(el.dataset.guide){
   s.guide=s.guide===el.dataset.guide?null:el.dataset.guide;
   guide(selected);return
  }
  if(el.dataset.kb){s.kb=!s.kb;render();return}
  const {step,pivot,mode,count,metric}=el.dataset;
  if(step!==undefined){
   let target=+step?selected+(+step):last;
   if(layout.wave&&+step)target=layout.ps.filter(p=>(p.i-selected)*Number(step)>0).sort((a,b)=>Math.abs(a.i-selected)-Math.abs(b.i-selected))[0]?.i??selected;
   inspect(target,true);return
  }
  if(pivot!==undefined){inspect(+pivot,true);return}
  if(mode){s.mode=mode;if(mode==='wave'&&pivots.length){s.count=120;selected=pivots[pivots.length-1].i;s.date=bars[selected].date}}
  if(count)s.count=+count;
  if(metric)s.metric=metric;
  force=!!mode||!!count;render();
 };
 $('select').onchange=e=>{s.metric=e.target.value;render()};
 function attach(){
  const obs=new ResizeObserver(()=>{if(Math.floor(plot.getBoundingClientRect().width)!==width){cancelAnimationFrame(raf);raf=requestAnimationFrame(render)}});
  obs.observe(plot);
  return ()=>{obs.disconnect();stopMove();cancelAnimationFrame(raf)};
 }
 Object.assign(s,{host,signature,attach});
 render();
 if(same&&Number.isInteger(focusKey)&&focusKey>=0)
  host.querySelectorAll('button,select,.plot')[focusKey]?.focus({preventScroll:true});
 return attach();
}
