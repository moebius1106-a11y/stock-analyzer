export default function({parentElement:root,data:d}){
 const rows=d.rows,N=rows.length,last=N-1,valid=Number.isFinite;
 const fmt=(v,n=2)=>v.toLocaleString('en-US',{minimumFractionDigits:n,maximumFractionDigits:n});
 const sign=v=>(v>0?'+':'')+fmt(v);
 const box=document.createElement('section');
 box.className='cursor';
 box.innerHTML=`<style>
 *{box-sizing:border-box}
 .cursor{background:#11253d;color:#deedff;border-radius:12px;padding:11px 14px 5px;font:14px/1.55 "Segoe UI","PingFang TC","Microsoft JhengHei",system-ui,sans-serif;font-variant-numeric:tabular-nums}
 header,.read,.controls{display:flex;gap:5px 12px;flex-wrap:wrap;align-items:center}
 header{justify-content:space-between;color:#aac1d8;font-size:12px}time{color:#79eedb;font-size:14px;font-weight:700}
 .read{font-weight:600}.read strong{font-size:20px;color:#fff}
 .note{font-size:13px;color:#c7daee;overflow-wrap:anywhere}
 .controls{flex-wrap:nowrap;gap:8px}
 input{min-width:0;flex:1;height:43px;accent-color:#69e8d6;cursor:ew-resize;touch-action:pan-y}
 button{font:600 13px system-ui;color:#83ebde;cursor:pointer;background:#1f4054;border:1px solid #40617a;border-radius:6px;min-width:54px;min-height:40px}
 :focus-visible{outline:2px solid #83ebde;outline-offset:1px}
 ${d.dark?'':'.cursor{background:#f4f8ff;color:#182f51;border:1px solid #d4e1f5}.read strong{color:#132f4b}.note,header{color:#445e79}button,time{color:#1557b7}button{background:white;border-color:#b8cfee;min-height:44px}input{accent-color:#1658bf}'}
 </style><header><time></time><span>加權分時 · 拖曳查看各筆</span></header><div class="read"><strong></strong><b></b></div><div class="note"></div><div class="controls"><input type="range" min="0" step="1" aria-label="按報價時間逐筆查看加權指數"/><button type="button">最新</button></div>`;
 const previous=root.querySelector('.cursor');
 if(previous)previous.replaceWith(box);else root.appendChild(box);
 const $=q=>box.querySelector(q), slider=$('input');
 slider.max=last;
 let plot,tries=0,timer;
 const marker=document.createElement('span');
 marker.className='tw-index-marker';
 marker.setAttribute('aria-hidden','true');
 marker.style.cssText='pointer-events:none;position:absolute;width:0;border-left:1.6px dashed #3694d9;z-index:2;display:none';
 function mark(){
  const bounds=plot?.querySelector('.nsewdrag')?.getBoundingClientRect();
  const scale=plot?.layout?.xaxis?.range;
  if(!bounds?.width||!scale||scale[1]<=scale[0]||!root.__time){marker.style.display='none';return}
  const [h,m,s]=root.__time.split(':').map(Number);
  const fraction=((h-9)*60+m+s/60-scale[0])/(scale[1]-scale[0]);
  if(fraction<0||fraction>1){marker.style.display='none';return}
  const base=plot.getBoundingClientRect();
  if(marker.parentNode!==plot)plot.appendChild(marker);
  Object.assign(marker.style,{display:'block',top:(bounds.top-base.top)+'px',height:bounds.height+'px',left:(bounds.left-base.left+bounds.width*fraction)+'px'});
 }
 function draw(i){
  const [stamp,quote,other]=rows[i],v=quote-d.prev,r=100*v/d.prev;
  root.__time=i===last?null:stamp;
  slider.value=i;
  $('time').textContent=(d.usable?'':'回顧 · ')+stamp;
  $('strong').textContent=fmt(quote);
  $('b').textContent=(v>0?'▲ ':v<0?'▼ ':'＝ ')+sign(v)+' ('+sign(r)+'%)';
  $('b').style.color=d.dark?(v>0?'#ff888e':v<0?'#55e8b0':'#deedff'):(v>0?'#be2540':v<0?'#057050':'#1a3658');
  const delta=i>0?quote-rows[i-1][1]:null;
  let note='昨收 '+fmt(d.prev)+(valid(delta)?'，較上筆 '+sign(delta)+' 點。':'，區間首筆。');
  if(d.name)note+=valid(other)?d.name+' '+sign(other)+'%，相對加權 '+sign(other-r)+' 個百分點。':'此時沒有同秒的'+d.name+'報價。';
  $('.note').textContent=note;
  slider.setAttribute('aria-valuetext',stamp+' 加權 '+fmt(quote)+' 點，'+note);
  mark();
 }
 slider.oninput=()=>draw(+slider.value);
 $('button').onclick=()=>draw(last);
 const pick=rows.findIndex(r=>r[0]===root.__time);
 draw(pick<0?last:pick);
 // Plotly may render asynchronously or reside in a collapsed region. The slider works independently.
 const onPoint=event=>{
  const pt=event.points?.find(p=>p.curveNumber===0);
  if(!pt)return;
  const t=pt.data?.text?.[pt.pointNumber],i=rows.findIndex(r=>r[0]===t);
  if(i>=0)draw(i)
 };
 function attach(){
  plot=document.getElementsByClassName('st-key-'+d.key)[0]?.querySelector('.js-plotly-plot');
  if(plot?.on){plot.on('plotly_hover',onPoint);plot.on('plotly_click',onPoint);plot.on('plotly_afterplot',mark);mark()}
  else if(++tries<20)timer=setTimeout(attach,200)
 }
 attach();
 return ()=>{clearTimeout(timer);marker.remove();plot?.removeListener?.('plotly_hover',onPoint);plot?.removeListener?.('plotly_click',onPoint);plot?.removeListener?.('plotly_afterplot',mark)}
}
