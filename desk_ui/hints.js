export default function(){
 const page=document.querySelector('[data-testid="stMainBlockContainer"]')||document.querySelector('.block-container');
 if(!page)return;
 const selector='[data-testid="stButtonGroup"],[role=radiogroup],[role="tablist"],[data-testid="stVegaLiteChart"],[data-testid="stDataFrame"] .dvn-scroller';
 const seen=new Map();
 function mark(el){
  const panel=seen.get(el);if(!panel)return;
  const max=el.scrollWidth-el.clientWidth, left=el.scrollLeft>3,right=max-el.scrollLeft>3;
  const show=el.clientWidth>0&&max>4;
  const label=left&&right?'‹ 左右滑動查看更多 ›':right?'向左滑動，右側還有內容 ›':'‹ 向右滑動，回看前項';
  panel.classList.toggle('tw-more',show);
  if(show&&panel.dataset.twHint!==label)panel.dataset.twHint=label;
  if(!show)delete panel.dataset.twHint;
 }
 let frame;
 function update(){
  for(const [el,parent] of seen)if(!el.isConnected){resize.unobserve(el);parent.classList.remove('tw-more');seen.delete(el)}
  page.querySelectorAll(selector).forEach(el=>{
   if(!seen.has(el)){
    const panel=el.closest('[data-testid="stDataFrame"]')?.parentElement||el.parentElement;
    if(panel){seen.set(el,panel);resize.observe(el)}
   }
   mark(el)
  });
 }
 function request(){cancelAnimationFrame(frame);frame=requestAnimationFrame(update)}
 const resize=new ResizeObserver(request),change=new MutationObserver(records=>{
  // An inspect gesture changes text and SVG paths. Neither adds scroll containers.
  for(const r of records){
   for(const nodes of [r.addedNodes,r.removedNodes]){
    for(const el of nodes){
     if(el.nodeType===1&&(el.matches(selector)||el.querySelector(selector))){request();return}
    }
   }
  }
 });
 change.observe(page,{childList:true,subtree:true});
 page.addEventListener('scroll',scroll,true);window.addEventListener('resize',request);
 function scroll(e){if(seen.has(e.target))mark(e.target)}
 request();
 return ()=>{change.disconnect();resize.disconnect();page.removeEventListener('scroll',scroll,true);window.removeEventListener('resize',request);cancelAnimationFrame(frame);seen.forEach(el=>el.classList.remove('tw-more'))};
}
