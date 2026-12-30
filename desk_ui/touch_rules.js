/* 均線碰線、翻亞當、邊界與通道收縮的判斷，取自 ma-touch-monitor（只保留台股會用到的函式，邏輯未改）。
   https://github.com/l1944tw-ian/ma-touch-monitor  版本 9067d1b

MIT License

Copyright (c) 2026 the ma-monitor contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
*/
const PARAMS = { touch:30, cross:20, reject:50, back:20, invalidate:100, closeAbove:50, reset:200, resetAbove:100,
  near:80, nearRearm:120, stopNear:30, runaway:150 };
function freshState(){return {phase:'waiting',episodeStart:null,touchHigh:null,touchLow:null,maxDiff:null,crossTime:null,signalType:null,signalTime:null,signalPrice:null,stopRef:null,entered:null,nearNotified:false,stopNearWarned:false,stopBrokenWarned:false,runawayWarned:false,lastNotify:null,acked:false,reclaimStage:null,reclaimTime:null,retestBarDone:null,retestUsed:false};}
function completedBarsFrom(closes,barTimes,highs,lows){
 if(!Array.isArray(closes)||closes.length<267)return[];
 const out=[];
 for(let i=Math.max(265,closes.length-4);i<closes.length-1;i++){
  const high=Number(highs?.[i]),low=Number(lows?.[i]);
  if(!Number.isFinite(high)||!Number.isFinite(low)||!barTimes?.[i])continue;
  out.push({time:barTimes[i],open:i>0?closes[i-1]:closes[i],high,low,close:closes[i],
   sma:closes.slice(i-265,i+1).reduce((a,b)=>a+b,0)/266});
 }
 return out;
}
function migrate(state){
  if(state.phase==='below')state.phase='waiting';
  if(state.phase==='above')state.phase='invalidated';
  return state;
}
function evaluate(state,now,price,sma,completedDiffs,config={},completedBars=null){
 migrate(state);
 const direction=config.direction==='long'?'long':'short';
 const P={...PARAMS,...(config.params||{})};
 const sign=direction==='short'?1:-1;
 const unit=config.unit||'點'; // BTC 傳 '美元'，差距以美元計不用點
 const diff=price-sma, d=sign*diff;
 const completed=(completedDiffs||[]).map(x=>sign*x);
 let event='none',signalType=null,stopRef=null,reason=null,entryRef=null,riskPts=null,barInfo=null;
 const stop=()=>direction==='short'
   ? Math.round(state.touchHigh??price)
   : Math.round(state.touchLow??price);
 if(state.phase==='waiting'){
  if(d>=P.invalidate){state.phase='invalidated';state.reclaimStage=null;state.reclaimTime=null;event='invalidated';
    reason=direction==='short'?`價格直接站上均線${Math.round(P.invalidate)}${unit}以上`:`價格直接跌破均線${Math.round(P.invalidate)}${unit}以上`;}
  else if(d>=-P.touch){Object.assign(state,{phase:'touch',episodeStart:now.toISOString(),
    touchHigh:price,touchLow:price,maxDiff:d,crossTime:d>P.cross?now.toISOString():null,
    signalType:null,signalTime:null,signalPrice:null,stopRef:null,entered:null,
    stopNearWarned:false,stopBrokenWarned:false,runawayWarned:false,acked:false});event='touch_warning';}
 }else if(state.phase==='touch'){
  state.touchHigh=Math.max(state.touchHigh??price,price);
  state.touchLow=Math.min(state.touchLow??price,price);
  state.maxDiff=Math.max(state.maxDiff??d,d);
  if(d>P.cross&&!state.crossTime)state.crossTime=now.toISOString();
  const twoCloses=completed.length>=2&&completed.slice(-2).every(x=>x>P.closeAbove);
  if(d>=P.invalidate||twoCloses){state.phase='invalidated';state.reclaimStage=null;state.reclaimTime=null;event='invalidated';
    reason=d>=P.invalidate
      ?(direction==='short'?`價格站上均線${Math.round(P.invalidate)}${unit}以上`:`價格跌破均線${Math.round(P.invalidate)}${unit}以上`)
      :(direction==='short'?`5分K連續2根收盤站上均線${Math.round(P.closeAbove)}${unit}以上`:`5分K連續2根收盤跌破均線${Math.round(P.closeAbove)}${unit}以上`);}
  else if(state.crossTime){const mins=(now-new Date(state.crossTime))/60000;
    if(d<=-P.back&&mins<=15){event='signal';signalType=direction==='short'?'穿越後快速跌破均線':'跌破後快速拉回均線';}
    else if(d<=-P.reject){event='signal';signalType=direction==='short'?`穿越後跌回均線下方${Math.round(P.reject)}${unit}`:`跌破後拉回均線上方${Math.round(P.reject)}${unit}`;}}
  else if(d<=-P.reject){event='signal';signalType=direction==='short'?'碰線不過、反彈受阻':'碰線不破、回落有撐';}
  if(event==='signal'){stopRef=stop();Object.assign(state,{phase:'signal',signalType,signalTime:now.toISOString(),
    signalPrice:price,stopRef,entered:null,stopNearWarned:false,stopBrokenWarned:false,runawayWarned:false,
    lastNotify:now.toISOString(),acked:false});
    event=direction==='short'?'short_signal':'long_signal';}
 }else if(state.phase==='signal'){
  const stopPrice=Number.isFinite(state.stopRef)?state.stopRef:stop();
  stopRef=stopPrice;
  const stopDistance=direction==='long'?price-stopPrice:stopPrice-price;
  if(stopDistance<=0&&!state.stopBrokenWarned){
    state.stopBrokenWarned=true;state.stopNearWarned=true;event='stop_broken';state.phase='cooldown';
    signalType=direction==='long'?'跌破參考停損':'站上參考停損';
    reason=state.entered===true?'已進場部位到達停損參考，請自行確認是否出場':'訊號已失效，不要再追進場';
  }else if(stopDistance>0&&stopDistance<=P.stopNear&&!state.stopNearWarned){
    state.stopNearWarned=true;event='stop_near';
    signalType='接近參考停損';
    reason=`距離參考停損只剩 ${Math.round(stopDistance)} ${unit}`;
  }else if(state.entered!==true&&d<=-P.runaway&&!state.runawayWarned){
    state.runawayWarned=true;event='signal_runaway';
    signalType='訊號已跑遠';
    reason='價格已離均線太遠，未進場不要追';
  }
  if(event==='none'&&state.entered!==true&&d<=-P.reset)Object.assign(state,freshState());
 }else if(state.phase==='cooldown'){
  if(d<=-P.reset)Object.assign(state,freshState());
 }else if(state.phase==='invalidated'){
  if(d<=-P.reset)Object.assign(state,freshState());
  else if(!state.reclaimStage){
   if(d<=-P.back&&!state.retestUsed){state.reclaimStage='reclaimed';state.reclaimTime=now.toISOString();}
  }else{
   const bar=completedBars?.length?completedBars[completedBars.length-1]:null;
   if(bar&&bar.time!==state.retestBarDone){
    const barEnd=new Date(bar.time).getTime()+300000;
    const reclaimMs=state.reclaimTime?new Date(state.reclaimTime).getTime():0;
    if(barEnd>reclaimMs&&now.getTime()-barEnd<=10*60000){
     state.retestBarDone=bar.time;
     const touched=direction==='long'?bar.low<=bar.sma:bar.high>=bar.sma;
     const closedOk=direction==='long'?bar.close>bar.sma:bar.close<bar.sma;
     const extreme=direction==='long'?bar.low:bar.high;
     if(touched&&closedOk){
      signalType=direction==='short'?'假突破回測完成做空':'假跌破回測完成做多';
      stopRef=Math.round(extreme);entryRef=Math.round(price);
      riskPts=Math.round(Math.abs(price-extreme));barInfo=bar;
      reason=direction==='short'
       ?'回測K棒盤中曾突破均線、收盤跌回均線下，回測完成，下一根開盤可進場，停損守該根最高價'
       :'回測K棒盤中曾跌破均線、收盤站回均線上，回測完成，下一根開盤可進場，停損守該根最低價';
      Object.assign(state,{phase:'signal',signalType,signalTime:now.toISOString(),
       signalPrice:price,stopRef,entered:null,stopNearWarned:false,stopBrokenWarned:false,
       runawayWarned:false,lastNotify:now.toISOString(),acked:false,reclaimStage:null,reclaimTime:null});
      event=direction==='short'?'short_signal':'long_signal';
     }else if(touched&&!closedOk&&(state.reclaimStage==='retest'||state.reclaimStage==='retest_deep')){
      Object.assign(state,{reclaimStage:null,reclaimTime:null,touchHigh:null,touchLow:null,retestUsed:true});
     }
    }
   }
   if(event==='none'&&state.reclaimStage==='reclaimed'){
    if(d>P.cross){state.reclaimStage=null;state.reclaimTime=null;}
    else if(d>=-P.touch){Object.assign(state,{reclaimStage:'retest',touchHigh:price,touchLow:price});
     event='touch_warning';
     reason=direction==='short'?`失效後拉回、回測均線中（假突破回測），回測K收盤跌回均線下（回測完成）或跌回${Math.round(P.reject)}${unit}才算訊號`
       :`失效後拉回、回測均線中（假跌破回測），回測K收盤站回均線上（回測完成）或反彈${Math.round(P.reject)}${unit}才算訊號`;}
   }else if(event==='none'&&(state.reclaimStage==='retest'||state.reclaimStage==='retest_deep')){
    state.touchHigh=Math.max(state.touchHigh??price,price);
    state.touchLow=Math.min(state.touchLow??price,price);
    if(d>P.cross){
     if(completedBars?.length)state.reclaimStage='retest_deep';
     else Object.assign(state,{reclaimStage:null,reclaimTime:null,touchHigh:null,touchLow:null,retestUsed:true});
    }
    else if(d<=-P.reject){signalType=direction==='short'?'假突破回測做空':'假跌破回測做多';
     stopRef=stop();Object.assign(state,{phase:'signal',signalType,signalTime:now.toISOString(),
      signalPrice:price,stopRef,entered:null,stopNearWarned:false,stopBrokenWarned:false,
      runawayWarned:false,lastNotify:now.toISOString(),acked:false,reclaimStage:null,reclaimTime:null});
     event=direction==='short'?'short_signal':'long_signal';}
   }
  }
 }
 return {event,signalType,stopRef,reason,direction,entryRef,riskPts,bar:barInfo};
}
function strategyGuidance(state,now,price,sma,config={}){
 const direction=config.direction==='long'?'long':'short';
 const P={...PARAMS,...(config.params||{})};
 const sign=direction==='short'?1:-1;
 const unit=config.unit||'點';
 const phase=state?.phase==='below'?'waiting':state?.phase==='above'?'invalidated':(state?.phase||'waiting');
 const at=off=>Math.round(sma+sign*off);
 const dist=target=>Math.round(Math.abs(target-price));
 if(phase==='waiting'){
  const touch=at(-P.touch);
  return {phase,headline:'等待價格接近 MA',
   detail:`接近均線・準備 ${touch.toLocaleString('en-US')}（距離 ${dist(touch)} ${unit}）`,
   signalTarget:touch,invalidateTarget:at(P.invalidate),stopRef:null};
 }
 if(phase==='touch'){
  const crossed=state.crossTime&&(now-new Date(state.crossTime))/60000<=15;
  const signalTarget=at(crossed?-P.back:-P.reject),invalidateTarget=at(P.invalidate);
  const extreme=direction==='long'?state.touchLow:state.touchHigh;
  const stopRef=Number.isFinite(extreme)?Math.round(extreme):null; // A版守低點/高點本身
  const remain=state.crossTime?Math.max(0,Math.ceil(15-(now-new Date(state.crossTime))/60000)):null;
  return {phase,headline:crossed?(direction==='long'?'假跌破觀察中':'假突破觀察中'):'碰線中，雙邊一起看',
   detail:`訊號價 ${signalTarget.toLocaleString('en-US')}（距離 ${dist(signalTarget)} ${unit}）｜失效價 ${invalidateTarget.toLocaleString('en-US')}（距離 ${dist(invalidateTarget)} ${unit}）`
     +(remain!=null&&crossed?`｜假突破剩約 ${remain} 分鐘`:'')
     +(stopRef!=null?`｜預估停損 ${stopRef.toLocaleString('en-US')}`:''),
   signalTarget,invalidateTarget,stopRef,crossMinutesLeft:remain};
 }
 if(phase==='signal'){
  const stopRef=Number.isFinite(state.stopRef)?state.stopRef:null;
  const stopDistance=stopRef==null?null:Math.round(direction==='long'?price-stopRef:stopRef-price);
  const entered=state.entered===true?'已進場追蹤中':state.entered===false?'未進場，等下一次機會':'訊號出現，請確認有沒有進場';
  return {phase,headline:entered,
   detail:(state.signalPrice!=null?`訊號價 ${Number(state.signalPrice).toLocaleString('en-US')}｜`:'')
     +(stopRef!=null?`參考停損 ${stopRef.toLocaleString('en-US')}（距離 ${stopDistance} ${unit}）`:'參考停損 —')
     +(state.entered!==true&&sign*(price-sma)<=-P.runaway?'｜已跑遠，不要追':''),
   signalTarget:null,invalidateTarget:null,stopRef,stopDistance};
 }
 const rearm=at(-P.reset);
 if(phase==='cooldown'){
  return {phase,headline:'上一輪已結束，冷卻中',
   detail:`等價格離開均線 ${Math.round(P.reset)} ${unit}才重新武裝｜重新武裝價 ${rearm.toLocaleString('en-US')}（距離 ${dist(rearm)} ${unit}）`,
   signalTarget:null,invalidateTarget:null,stopRef:null};
 }
 if(state?.reclaimStage==='retest'||state?.reclaimStage==='retest_deep'){
  const signalTarget=at(-P.reject),cancelTarget=at(P.cross);
  const extreme=direction==='long'?state.touchLow:state.touchHigh;
  const stopRef=Number.isFinite(extreme)?Math.round(direction==='long'?extreme:extreme):null;
  return {phase,headline:direction==='long'?'失效後假跌破回測中，先準備':'失效後假突破回測中，先準備',
   detail:(direction==='long'
     ?'回測K收盤站回均線上=回測完成（下一根開盤進場，停損守該根最低價）'
     :'回測K收盤跌回均線下=回測完成（下一根開盤進場，停損守該根最高價）')
     +`｜備援訊號價 ${signalTarget.toLocaleString('en-US')}（距離 ${dist(signalTarget)} ${unit}）`
     +(stopRef!=null?`｜回測極值 ${stopRef.toLocaleString('en-US')}`:''),
   signalTarget,invalidateTarget:cancelTarget,stopRef};
 }
 if(state?.reclaimStage==='reclaimed'){
  const retest=at(-P.touch);
  return {phase,headline:direction==='long'?'失效後已拉回均線上，等回測':'失效後已跌回均線下，等回測',
   detail:`回測預警價 ${retest.toLocaleString('en-US')}（距離 ${dist(retest)} ${unit}）｜重新武裝價 ${rearm.toLocaleString('en-US')}（距離 ${dist(rearm)} ${unit}）`,
   signalTarget:retest,invalidateTarget:null,stopRef:null};
 }
 return {phase,headline:'這次已失效，等待重新武裝',
  detail:`重新武裝價 ${rearm.toLocaleString('en-US')}（距離 ${dist(rearm)} ${unit}）`
    +(direction==='long'?'｜或拉回線上+20後回測K收盤站回均線上發回測完成訊號'
      :'｜或跌回線下-20後回測K收盤跌回均線下發回測完成訊號'),
  signalTarget:null,invalidateTarget:null,stopRef:null};
}
function aggregateBars(closes, barTimes, tfMinutes, offsetHours, dayStartHour, highs = null, lows = null, opens = null) {
  if (!Array.isArray(closes) || !Array.isArray(barTimes) || closes.length !== barTimes.length) return [];
  const bars = new Map();
  let prevT = null, prevV = null;
  for (let i = 0; i < closes.length; i++) {
    const t = new Date(barTimes[i]).getTime(), v = Number(closes[i]);
    if (!Number.isFinite(t) || !Number.isFinite(v)) continue;
    let key;
    if (tfMinutes === 'day') {
      const shift = (offsetHours - dayStartHour) * 3600000;
      key = new Date(t + shift).toISOString().slice(0, 10);
    } else if (tfMinutes === 60 && offsetHours === 8 && dayStartHour === 15) {
      const local = t + offsetHours * 3600000;
      const mins = Math.floor(local / 60000) % 1440;
      key = mins >= 525 && mins < 825
        ? 'txf60-' + (Math.floor(local / 86400000) * 86400000 + (525 + Math.floor((mins - 525) / 60) * 60) * 60000)
        : Math.floor(local / 3600000);
    } else {
      const local = t + offsetHours * 3600000;
      key = Math.floor(local / (tfMinutes * 60000));
    }
    const hv = Number(highs?.[i]), lv = Number(lows?.[i]), ov = Number(opens?.[i]);
    const hiV = Number.isFinite(hv) ? Math.max(hv, v) : v;
    const loV = Number.isFinite(lv) ? Math.min(lv, v) : v;
    let b = bars.get(key);
    if (!b) {
      b = { key, start: t, open: Number.isFinite(ov) && ov > 0 ? ov : v, hi: v, lo: v, thi: hiV, tlo: loV, close: v, count: 0 };
      bars.set(key, b);
    }
    b.hi = Math.max(b.hi, v); b.lo = Math.min(b.lo, v);
    b.thi = Math.max(b.thi, hiV); b.tlo = Math.min(b.tlo, loV);
    b.close = v; b.count++; b.end = t;
    prevT = t; prevV = v;
  }
  return [...bars.values()];
}
const FLIP_WINDOWS = [12, 16, 20, 24, 32, 40, 48, 64];
function flipSegment(seg, cur) {
  const W = seg.length;
  const his0 = seg.map(x => x.thi).sort((a, b) => b - a);
  const los0 = seg.map(x => x.tlo).sort((a, b) => a - b);
  const hi = his0[1], lo = los0[1];
  const height = hi - lo;
  if (!(height > 0) || height < cur * 0.0015 || height > cur * 0.025) return null;
  const tol = height * 0.12;
  const idxHi = seg.map((x, i) => x.thi >= hi - tol ? i : -1).filter(i => i >= 0);
  const idxLo = seg.map((x, i) => x.tlo <= lo + tol ? i : -1).filter(i => i >= 0);
  const episodes = idx => idx.filter((v, k) => k === 0 || v - idx[k - 1] >= 2).length;
  const touchesHi = episodes(idxHi), touchesLo = episodes(idxLo);
  if (touchesHi < 2 || touchesLo < 2) return null; // 兩點一線，邊界要被驗證
  const spreadHi = (idxHi.at(-1) - idxHi[0]) / W, spreadLo = (idxLo.at(-1) - idxLo[0]) / W;
  if (spreadHi < 0.15 || spreadLo < 0.15) return null; // 觸碰擠在段尾不算邊界
  const his = seg.map(x => x.thi).sort((a, b) => b - a);
  const los = seg.map(x => x.tlo).sort((a, b) => a - b);
  const spike = ((his[0] - his[1]) + (los[1] - los[0])) / height;
  if (spike > 0.5) return null; // 單根尖刺撐起的邊界不乾淨（影線門檻 v60 放寬）
  const mid = (hi + lo) / 2;
  let crosses = 0;
  for (let i = 1; i < W; i++) if ((seg[i - 1].close - mid) * (seg[i].close - mid) < 0) crosses++;
  const mx = (W - 1) / 2, my = seg.reduce((s, x) => s + x.close, 0) / W;
  let num = 0, den = 0;
  seg.forEach((x, i) => { num += (i - mx) * (x.close - my); den += (i - mx) ** 2; });
  const drift = Math.abs(num / den * W) / height;
  if (drift > 0.9) return null; // 段內有明顯趨勢，不是盤整
  const score = 4 * (Math.min(touchesHi, 4) + Math.min(touchesLo, 4))
    + 1.5 * Math.min(crosses, 8) + 2 * Math.log2(W)
    + 6 * (Math.min(spreadHi, 0.8) + Math.min(spreadLo, 0.8))
    - 15 * spike - 12 * drift; // v60 尖刺懲罰減半（影線尖刺比天然較大）
  return { hi, lo, thi: his0[0], tlo: los0[0], height, window: W, touchesHi, touchesLo, crosses, spike, drift, score };
}
function flipAdam(closes, barTimes, { tfMinutes = 15, long = true, offsetHours = 8, dayStartHour = 15, price = null, highs = null, lows = null, opens = null } = {}) {
  const bars = aggregateBars(closes, barTimes, tfMinutes, offsetHours, dayStartHour, highs, lows, opens);
  const expected = tfMinutes / 5;
  const done = bars.filter((b, i) => i < bars.length - 1 || b.count >= expected);
  if (done.length < 14) return null;
  const cur = Number.isFinite(price) ? price : done.at(-1).close;
  let best = null;
  for (let i = Math.max(12, done.length - 96); i < done.length; i++) { // 只翻第一根突破K
    const b = done[i], prev = done[i - 1];
    const body = Math.abs(b.close - b.open), rng = b.thi - b.tlo; // 實體佔真實全幅
    const solid = (long ? b.close > b.open : b.close < b.open)
      && (rng === 0 || body >= 0.55 * rng); // 實心突破，長影線尖尖不算
    if (!solid) continue;
    for (const win of FLIP_WINDOWS) {
      if (i - win < 0) continue;
      const s = flipSegment(done.slice(i - win, i), cur);
      if (!s) continue;
      const { hi, lo, height } = s;
      const boundary = long ? hi : lo;
      const broke = long ? (b.close > hi && prev.close <= s.thi) : (b.close < lo && prev.close >= s.tlo);
      if (!broke) continue;
      if (done.slice(i + 1).some(x => long ? x.close <= hi : x.close >= lo)) continue;
      let prior = null;
      for (let j = i - 1; j >= i - win; j--) {
        const x = done[j], before = done[j - 1], after = done[j + 1];
        if (!before || !after) continue;
        const isPeak = long
          ? x.tlo <= before.tlo && x.tlo <= after.tlo && x.tlo < b.open
          : x.thi >= before.thi && x.thi >= after.thi && x.thi > b.open;
        if (isPeak) { prior = { price: long ? x.tlo : x.thi, start: x.start, idx: j }; break; }
      }
      if (!prior) {
        const segBars = done.slice(i - win, i);
        let exIdx = i - win;
        segBars.forEach((x, k) => {
          if (long ? x.tlo < done[exIdx].tlo : x.thi > done[exIdx].thi) exIdx = i - win + k;
        });
        const ex = done[exIdx];
        prior = { price: long ? ex.tlo : ex.thi, start: ex.start, idx: exIdx };
      }
      const target = b.close - prior.price + b.open;
      if (long ? target <= boundary : target >= boundary) continue;
      const rawProgress = (long ? (cur - boundary) / (target - boundary)
        : (boundary - cur) / (boundary - target)) * 100;
      if (rawProgress > 150) continue; // 早已走完的舊投影不顯示
      const age = done.length - 1 - i;
      const adjScore = s.score - 0.1 * age;
      if (best && adjScore <= best.adjScore) continue;
      let far = null;
      const lookback = Math.min(192, Math.max(win * 4, 64)); // v60 拉長抓前一波峰值
      for (let j = prior.idx - 4; j >= Math.max(1, i - lookback); j--) {
        const x = done[j], before = done[j - 1], after = done[j + 1];
        if (!before || !after) continue;
        const isPeak = long
          ? x.tlo <= before.tlo && x.tlo <= after.tlo
          : x.thi >= before.thi && x.thi >= after.thi;
        if (!isPeak) continue;
        const p = long ? x.tlo : x.thi;
        const gap = long ? prior.price - p : p - prior.price;
        if (gap < height * 0.25 || gap > cur * 0.02) continue; // 同一波重複不要；上限現價2%（v60，避免抓到更古早波段）
        const between = done.slice(j + 1, prior.idx);
        if (!between.length) continue;
        const rebound = long
          ? Math.max(...between.map(y => y.thi)) - prior.price
          : prior.price - Math.min(...between.map(y => y.tlo));
        if (rebound < gap * 0.25) continue;
        if (!far || (long ? p < far.price : p > far.price)) far = { price: p, start: x.start, idx: j };
      }
      const mkTier = (tier, priorPeak) => {
        const t = b.close - priorPeak.price + b.open;
        const raw = (long ? (cur - boundary) / (t - boundary)
          : (boundary - cur) / (boundary - t)) * 100;
        const prog = Math.max(0, Math.min(100, raw));
        return { tier, target: t, priorPrice: priorPeak.price, priorStart: priorPeak.start,
          progress: prog, satisfied: long ? cur >= t : cur <= t,
          nearSatisfied: prog >= 80, dist: Math.abs(t - cur) };
      };
      const tiers = [mkTier('near', prior)];
      if (far) {
        const farTier = mkTier('far', far);
        const farRaw = (long ? (cur - boundary) / (farTier.target - boundary)
          : (boundary - cur) / (boundary - farTier.target)) * 100;
        if (farRaw <= 150) tiers.push(farTier);
      }
      let big = null;
      for (let j = prior.idx - 4; j >= Math.max(1, i - lookback); j--) {
        const x = done[j], before = done[j - 1], after = done[j + 1];
        if (!before || !after) continue;
        const isPeak = long
          ? x.tlo <= before.tlo && x.tlo <= after.tlo
          : x.thi >= before.thi && x.thi >= after.thi;
        if (!isPeak) continue;
        const p = long ? x.tlo : x.thi;
        const gap = long ? prior.price - p : p - prior.price;
        if (gap < height * 0.25 || gap > cur * 0.07) continue;
        if (far && (long ? p >= far.price - 1 : p <= far.price + 1)) continue; // 須比遠階再遠一波
        const between = done.slice(j + 1, prior.idx);
        if (!between.length) continue;
        const rebound = long
          ? Math.max(...between.map(y => y.thi)) - p
          : p - Math.min(...between.map(y => y.tlo));
        if (rebound < gap * 0.5) continue;
        if (!big || (long ? p < big.price : p > big.price)) big = { price: p, start: x.start, idx: j };
      }
      let bigTier = null;
      if (big) {
        const bt = mkTier('big', big);
        const bigRaw = (long ? (cur - boundary) / (bt.target - boundary)
          : (boundary - cur) / (boundary - bt.target)) * 100;
        if (bigRaw <= 150) bigTier = bt; // 早已走完的舊投影不顯示
      }
      const near = tiers[0], farT = tiers[1] || null;
      best = { type: 'consolidation', tfMinutes, label: `${tfMinutes}分`, boundary, height, target: near.target,
        window: s.window, touchesHi: s.touchesHi, touchesLo: s.touchesLo,
        crosses: s.crosses, score: Math.round(s.score * 10) / 10, adjScore,
        barStart: b.start, open: b.open, close: b.close, long,
        priorPrice: prior.price, priorStart: prior.start,
        progress: near.progress, satisfied: near.satisfied,
        nearSatisfied: near.nearSatisfied, dist: near.dist,
        tiers,
        farTarget: farT ? farT.target : null,
        farPriorPrice: farT ? farT.priorPrice : null,
        farPriorStart: farT ? farT.priorStart : null,
        farProgress: farT ? farT.progress : null,
        farSatisfied: farT ? farT.satisfied : null,
        farNearSatisfied: farT ? farT.nearSatisfied : null,
        big: bigTier,
        bigTarget: bigTier ? bigTier.target : null,
        bigPriorPrice: bigTier ? bigTier.priorPrice : null,
        bigPriorStart: bigTier ? bigTier.priorStart : null,
        bigProgress: bigTier ? bigTier.progress : null,
        bigSatisfied: bigTier ? bigTier.satisfied : null };
    }
  }

  if (!best) {
    const maxK = tfMinutes === 15 ? 8 : 6;
    const trendBars = tfMinutes === 15 ? 16 : 8;
    const sep = Math.ceil(60 / tfMinutes); // 波段峰值間隔至少1小時（15分4根、60分1根）
    let relay = null;
    for (let i = Math.max(trendBars + maxK, done.length - 96); i < done.length; i++) {
      const b = done[i], prev = done[i - 1];
      const body = Math.abs(b.close - b.open), rng = b.thi - b.tlo;
      const solid = (long ? b.close > b.open : b.close < b.open)
        && rng > 0 && body >= 0.45 * rng && body >= cur * 0.002;
      if (!solid) continue;
      let seg = null;
      for (let K = maxK; K >= 1; K--) {
        const sgm = done.slice(i - K, i);
        const hi = Math.max(...sgm.map(x => x.thi)), lo = Math.min(...sgm.map(x => x.tlo));
        const height = hi - lo;
        if (height > cur * 0.0125 || height < cur * 0.0015) continue;
        const boundary = long ? hi : lo;
        const broke = long
          ? (b.close > hi + cur * 0.001 && prev.close <= hi)
          : (b.close < lo - cur * 0.001 && prev.close >= lo);
        if (!broke) continue;
        if (Math.abs(sgm.at(-1).close - sgm[0].close) > height * 0.6) continue;
        const wStart = i - K - trendBars;
        if (wStart < 0) continue;
        const winCloses = done.slice(wStart, i - K).map(x => x.close);
        const swing = long ? Math.min(...winCloses) : Math.max(...winCloses);
        const move = (sgm.at(-1).close - swing) * (long ? 1 : -1);
        if (move < cur * 0.008) continue;
        seg = { K, hi, lo, height, boundary, move };
        break;
      }
      if (!seg) continue;
      const { K, height, boundary } = seg;
      let nearIdx = i - K;
      for (let j = i - K; j < i; j++)
        if (long ? done[j].tlo < done[nearIdx].tlo : done[j].thi > done[nearIdx].thi) nearIdx = j;
      const nearPrice = long ? done[nearIdx].tlo : done[nearIdx].thi;
      if (long ? nearPrice >= b.open : nearPrice <= b.open) continue;
      if (done.slice(i + 1).some(x => long ? x.close <= boundary : x.close >= boundary)) continue;
      const target = b.close - nearPrice + b.open;
      if (long ? target <= boundary : target >= boundary) continue;
      const rawProgress = (long ? (cur - boundary) / (target - boundary)
        : (boundary - cur) / (boundary - target)) * 100;
      if (rawProgress > 150) continue;
      const peakAt = j => long ? done[j].tlo : done[j].thi;
      const isWavePeak = j => {
        const pk = peakAt(j);
        for (let k = j + 1; k <= Math.min(j + 2, done.length - 1); k++)
          if (long ? done[k].tlo < pk : done[k].thi > pk) return false;
        const between = done.slice(j + 1, nearIdx);
        if (!between.length) return false;
        const extreme = long
          ? Math.max(...between.map(y => y.thi))
          : Math.min(...between.map(y => y.tlo));
        return Math.abs(pk - extreme) >= cur * 0.0075;
      };
      let far = null;
      for (let j = nearIdx - sep; j >= Math.max(1, i - 192); j--) {
        if (!isWavePeak(j)) continue;
        const pk = peakAt(j);
        const gap = long ? nearPrice - pk : pk - nearPrice;
        if (gap < Math.max(height * 0.25, cur * 0.006) || gap > cur * 0.03) continue;
        far = { price: pk, start: done[j].start, idx: j };
        break; // 最近的合格波段峰值＝前一波
      }
      let big = null;
      for (let j = nearIdx - sep; j >= Math.max(1, i - 128); j--) {
        if (!isWavePeak(j)) continue;
        const pk = peakAt(j);
        const gap = long ? nearPrice - pk : pk - nearPrice;
        if (gap < height * 0.25 || gap > cur * 0.07) continue;
        if (far && (long ? pk >= far.price - 1 : pk <= far.price + 1)) continue;
        const between = done.slice(j + 1, nearIdx);
        if (!between.length) continue;
        const extreme = long
          ? Math.max(...between.map(y => y.thi))
          : Math.min(...between.map(y => y.tlo));
        if (Math.abs(pk - extreme) < gap * 0.5) continue;
        if (!big || (long ? pk < big.price : pk > big.price)) big = { price: pk, start: done[j].start, idx: j };
      }
      const mkTier = (tier, priorPeak) => {
        const t = b.close - priorPeak.price + b.open;
        const raw = (long ? (cur - boundary) / (t - boundary)
          : (boundary - cur) / (boundary - t)) * 100;
        const prog = Math.max(0, Math.min(100, raw));
        return { tier, target: t, priorPrice: priorPeak.price, priorStart: priorPeak.start,
          progress: prog, satisfied: long ? cur >= t : cur <= t,
          nearSatisfied: prog >= 80, dist: Math.abs(t - cur), raw };
      };
      const tiers = [mkTier('near', { price: nearPrice, start: done[nearIdx].start })];
      if (far) { const ft = mkTier('far', far); if (ft.raw <= 150) tiers.push(ft); }
      let bigTier = null;
      if (big) { const bt = mkTier('big', big); if (bt.raw <= 150) bigTier = bt; }
      for (const t of tiers) delete t.raw;
      if (bigTier) delete bigTier.raw;
      const age = done.length - 1 - i;
      const bodyPct = body / cur * 100, trendPct = seg.move / cur * 100;
      const score = bodyPct * 2 + trendPct + K * 0.2 - age * 0.15;
      if (relay && score <= relay.score) continue;
      const near = tiers[0], farT = tiers[1] || null;
      relay = { type: 'relay', tfMinutes, label: `${tfMinutes}分`, boundary, height,
        target: near.target, window: K, pauseBars: K, touchesHi: 0, touchesLo: 0,
        crosses: 0, score: Math.round(score * 10) / 10, bodyPct, trendPct,
        barStart: b.start, open: b.open, close: b.close, long,
        priorPrice: nearPrice, priorStart: done[nearIdx].start,
        progress: near.progress, satisfied: near.satisfied,
        nearSatisfied: near.nearSatisfied, dist: near.dist, tiers,
        farTarget: farT ? farT.target : null,
        farPriorPrice: farT ? farT.priorPrice : null,
        farPriorStart: farT ? farT.priorStart : null,
        farProgress: farT ? farT.progress : null,
        farSatisfied: farT ? farT.satisfied : null,
        farNearSatisfied: farT ? farT.nearSatisfied : null,
        big: bigTier, bigTarget: bigTier ? bigTier.target : null,
        bigPriorPrice: bigTier ? bigTier.priorPrice : null,
        bigPriorStart: bigTier ? bigTier.priorStart : null,
        bigProgress: bigTier ? bigTier.progress : null,
        bigSatisfied: bigTier ? bigTier.satisfied : null };
    }
    best = relay;
  }
  if (best) delete best.adjScore;
  return best;
}
function flipAdams(closes, barTimes, opts = {}) {
  return [15, 60].map(tfMinutes => flipAdam(closes, barTimes, { ...opts, tfMinutes })).filter(Boolean);
}
function boundaryLevels(closes, barTimes, { offsetHours = 8, dayStartHour = 15, price = null, highs = null, lows = null, opens = null } = {}) {
  const cur = Number(price) || Number(closes?.at(-1));
  if (!Number.isFinite(cur) || cur <= 0) return { resistance: null, support: null };
  const tol = cur * 0.0015;
  const found = [];
  for (const tf of [60, 15]) {
    const barsAll = aggregateBars(closes, barTimes, tf, offsetHours, dayStartHour, highs, lows, opens);
    const bars = barsAll.slice(tf === 60 ? -80 : -160);
    if (bars.length < 12) continue;
    const wing = tf === 60 ? 1 : 2, minGap = tf === 60 ? 2 : 4;
    for (const side of ['hi', 'lo']) {
      const pivots = [];
      for (let i = wing; i < bars.length - wing; i++) {
        const v = side === 'hi' ? bars[i].thi : bars[i].tlo;
        let ok = true;
        for (let j = i - wing; j <= i + wing; j++) {
          if (j === i) continue;
          const w = side === 'hi' ? bars[j].thi : bars[j].tlo;
          if (side === 'hi' ? w > v : w < v) { ok = false; break; }
        }
        if (ok) pivots.push({ i, v });
      }
      const used = new Set();
      for (const seed of pivots) {
        if (used.has(seed.i)) continue;
        const cluster = [];
        for (const pv of pivots) {
          if (Math.abs(pv.v - seed.v) > tol) continue;
          if (cluster.length && pv.i - cluster.at(-1).i < minGap) continue;
          cluster.push(pv);
        }
        if (cluster.length < 2) continue;
        const vals = cluster.map(c => c.v).sort((a, b) => a - b);
        const level = vals[Math.floor(vals.length / 2)];
        let crossings = 0, state = 0;
        for (let i = cluster[0].i; i < bars.length; i++) {
          const c = bars[i].close;
          const st = c > level + tol / 2 ? 1 : c < level - tol / 2 ? -1 : 0;
          if (st && state && st !== state) crossings++;
          if (st) state = st;
        }
        if (crossings > 3) continue;
        let excursion = 0;
        for (let i = cluster[0].i; i <= cluster.at(-1).i; i++)
          excursion = Math.max(excursion, side === 'hi' ? level - bars[i].tlo : bars[i].thi - level);
        if (excursion < tol * 1.5) continue;
        let pokes = 0;
        for (let i = cluster[0].i; i <= cluster.at(-1).i; i++)
          if (side === 'hi' ? bars[i].thi > level + tol : bars[i].tlo < level - tol) pokes++;
        if (pokes > cluster.length) continue;
        cluster.forEach(c => used.add(c.i));
        found.push({ price: level, tf, label: `${tf}分邊界`, touches: cluster.length, crossings, side });
      }
    }
  }
  const merged = [];
  for (const b of found.sort((a, b) => b.tf - a.tf)) {
    const m = merged.find(x => Math.abs(x.price - b.price) <= tol);
    if (m) { m.touches += b.touches; m.crossings = Math.min(m.crossings, b.crossings); }
    else merged.push({ ...b });
  }
  const near = merged.filter(b => Math.abs(b.price - cur) <= cur * 0.04);
  const score = b => b.touches * 2 + (b.tf === 60 ? 3 : 0) - b.crossings * 2
    - Math.abs(b.price - cur) / cur * 80;
  const pick = list => list.sort((a, b) => score(b) - score(a))[0] || null;
  const resistance = pick(near.filter(b => b.price > cur + tol * 0.3));
  const support = pick(near.filter(b => b.price <= cur + tol * 0.3));
  return { resistance, support };
}
function pivotExpansion(closes, barTimes, offsetHours, dayStartHour) {
  if (!Array.isArray(closes) || !Array.isArray(barTimes) || closes.length !== barTimes.length) return null;
  const shift = (offsetHours - dayStartHour) * 3600000;
  const days = new Map();
  for (let i = 0; i < closes.length; i++) {
    const t = new Date(barTimes[i]).getTime();
    const v = Number(closes[i]);
    if (!Number.isFinite(t) || !Number.isFinite(v)) continue;
    const key = new Date(t + shift).toISOString().slice(0, 10);
    const d = days.get(key) || { hi: v, lo: v, close: v, count: 0 };
    d.hi = Math.max(d.hi, v); d.lo = Math.min(d.lo, v); d.close = v; d.count++;
    days.set(key, d);
  }
  const keys = [...days.keys()].sort();
  if (keys.length < 4) return null;
  const piv = (d) => {
    if (!d || d.count < 20 || d.hi <= d.lo) return null;
    const pp = (d.hi + d.lo + d.close) / 3;
    return { pp, r1: 2 * pp - d.lo, s1: 2 * pp - d.hi,
      r2: pp + (d.hi - d.lo), s2: pp - (d.hi - d.lo), width: (2 * pp - d.lo) - (2 * pp - d.hi) }; // S1→R1 通道寬度
  };
  const today = piv(days.get(keys.at(-2)));
  const yday = piv(days.get(keys.at(-3)));
  const dayBefore = piv(days.get(keys.at(-4)));
  if (!today || !yday || !dayBefore) return null;
  return {
    day: keys.at(-1), today,
    widths: [today.width, yday.width, dayBefore.width],
    expands: today.width < yday.width && today.width < dayBefore.width,
  };
}
