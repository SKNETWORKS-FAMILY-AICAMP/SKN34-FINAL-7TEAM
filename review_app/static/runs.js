const el = id => document.getElementById(id);
const node = (tag, value) => { const e = document.createElement(tag); e.textContent = value; return e; };
const field = (dl, title, value) => dl.append(node('dt',title),node('dd',value));
let data, selected, busy = false;
async function api(url, body) {
  const res = await fetch(url, body ? {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)} : {});
  const value = await res.json();
  if (!res.ok) throw Error(typeof value.detail === 'string' ? value.detail : '요청을 처리하지 못했습니다.');
  return value;
}
function options(select, value) {
  select.replaceChildren(...Object.entries(data.cases).map(([k,v])=>new Option(v.title,k)));
  if(value) select.value=value;
}
const terms = {menu:'메뉴판',review:'주문 확인',temperature:'온도',cart:'장바구니',category:'카테고리',phase:'화면',pending:'추가 질문',dining:'이용 방식',
add_items:'주문 추가',set_cart_quantity:'수량 변경',inform:'안내',ask:'재질문',show_category:'카테고리 열기',open_checkout:'주문 확인 열기',
question_generator:'질문',action_generator:'행동',supervisor:'평가'};
function state(s,names) {
  if (!s) return '기록 없음';
  const cart=s.cart.map(r=>(names[r.id]??r.id)+' × '+r.quantity+(r.options.length?' ('+r.options.join(', ')+')':'')).join(', ');
  return [terms[s.phase]??s.phase,s.category,s.dining,cart||'빈 장바구니',s.pending?'질문 · '+(terms[s.pending]??s.pending):''].filter(Boolean).join(' / ');
}
function cost(rows) {
  if (!rows.length) return '—';
  const amounts = rows.filter(r=>r.nanodollars != null);
  if (!amounts.length) return '단가 미등록';
  const usd = amounts.reduce((sum,r)=>sum+r.nanodollars,0)/1e9;
  const won = (usd*1400).toLocaleString('ko-KR',{maximumFractionDigits:2});
  return won+'원 ($'+usd.toFixed(6)+')'+(rows.some(r=>r.unpriced)?' · 일부 미산정':'');
}
function showDetail() {
  const root=el('detail');root.replaceChildren();
  const r=data.runs.find(x=>x.id===selected);
  if(!r){root.textContent='주문 사례를 실행하면 발화와 장바구니 변화를 볼 수 있습니다.';return;}
  const d=r.detail, names=d.names??{};
  const dl=node('dl','');root.append(dl);
  field(dl,'상황과 발화',data.cases[r.kind].title+' · '+r.text);
  field(dl,'주문 전',state(d.before,names));
  field(dl,'기대 결과',state(d.expected,names));
  field(dl,'행동 에이전트',(d.actions??[]).map(a=>terms[a.type]??a.type).join(' → ')||'기록 없음');
  field(dl,'실제 결과',state(d.after,names));
  if(d.message)field(dl,'손님에게 한 안내',d.message);
  field(dl,'자동 평가',[r.status,d.mismatch?.length?'불일치 · '+d.mismatch.map(k=>terms[k]??k).join(', '):'',d.reason,d.error].filter(Boolean).join('\n'));
  const receipts=data.usage.filter(x=>x.run_id===r.id);
  field(dl,'실행 예상 비용',cost(receipts));
  if(receipts.some(r=>r.cache_unknown))field(dl,'산정 기준','캐시 기록이 없는 호출은 일반 입력 단가로 추산합니다. 이전 기록은 GPT-4.1 mini 기준입니다.');
  field(dl,'역할별 비용과 토큰',receipts.map(t=>terms[t.role]+' · '+cost([t])+' · 입력 '+t.input+' / 출력 '+t.output+' / 합계 '+t.total).join('\n')||'수신된 사용 기록 없음');
  if(r.parent){const previous=data.runs.find(x=>x.id===r.parent);if(previous)field(dl,'재실행 비교',previous.status+' → '+r.status+'\n이전 결과 · '+state(previous.detail.after,previous.detail.names??{}));}
  if(r.approved_example)field(dl,'승인한 정답',state(JSON.parse(r.approved_example).expected,names));
  if(r.approved_kind)field(dl,'승인 결과',r.model_id?'의도 모델 #'+r.model_id+' · 정답 사례 저장':'대화 평가용 정답 사례 저장');
  const form=node('form',''), label=node('label','정답 상황'), kind=node('select','');options(kind,r.approved_kind??r.kind);label.append(kind);
  const feedback=node('label','감독 의견'), comment=node('textarea','');comment.maxLength=600;comment.value=r.feedback??'';feedback.append(comment);
  const approve=node('button','정답 승인 및 학습 반영');approve.className='button primary';
  const quantityLabel=node('label','승인할 최종 수량'), qty=node('input','');
  qty.type='number';qty.min=1;qty.max=9;qty.step=1;
  const target=r.approved_example ? JSON.parse(r.approved_example).expected : d.expected;
  const adjust=()=>{quantityLabel.hidden=!['quantity','add'].includes(kind.value);qty.disabled=quantityLabel.hidden;qty.value=kind.value===(r.approved_kind??r.kind)?target?.cart[0]?.quantity??1:kind.value==='add'?2:1;};
  quantityLabel.append(qty);kind.onchange=adjust;adjust();form.append(label,quantityLabel,feedback,approve);
  form.onsubmit=e=>{e.preventDefault();task(async()=>{await api('/api/runs/'+r.id+'/approve',{kind:kind.value,feedback:comment.value,quantity:qty.disabled?null:Number(qty.value)});},'승인 결과를 저장했습니다.');};
  if(['통과','실패','검토'].includes(r.status))root.append(form);
  const retry=node('button','같은 발화로 다시 실행');retry.className='button';retry.onclick=()=>start(r.id);root.append(retry);
}
function draw(){
  const completed=data.runs.filter(r=>['통과','실패','검토'].includes(r.status));
  const passed=completed.filter(r=>r.status==='통과').length;
  const values=[['실행',data.runs.length+'건'],['통과율',completed.length?Math.round(100*passed/completed.length)+'%':'—'],['실패 / 검토', ['실패','검토'].map(k=>completed.filter(r=>r.status===k).length).join(' / ')],['누적 예상 비용',cost(data.usage)],['기록된 GPT 토큰',data.usage.reduce((a,b)=>a+b.total,0).toLocaleString()]];
  el('metrics').replaceChildren(...values.map(([k,v])=>{const n=node('div',k);n.append(node('strong',v));return n;}));
  const priority={실패:0,검토:1,오류:2};
  const list=data.runs.filter(r=>el('filter').value==='전체'||r.status===el('filter').value).sort((a,b)=>(priority[a.status]??3)-(priority[b.status]??3));
  if(!list.some(r=>r.id===selected))selected=list[0]?.id;
  el('queue').replaceChildren(...list.map(r=>{const b=node('button',r.status+' · '+r.text);b.className='question';b.setAttribute('aria-pressed',String(selected===r.id));b.onclick=()=>{selected=r.id;draw();};return b;}));
  showDetail();
  const m=data.model;
  el('training').textContent=m?'모델 #'+m.id+' · 학습 '+m.samples+'문장 · 승인 사례 '+m.approved+'건 · 독립 진단 '+m.evaluation.diagnostic.before.correct+' → '+m.evaluation.diagnostic.after.correct+' / '+m.evaluation.diagnostic.after.total+' · 합성 시험 '+m.evaluation.synthetic.before.correct+' → '+m.evaluation.synthetic.after.correct+' / '+m.evaluation.synthetic.after.total:'승인한 단일 의도 사례가 생기면 기존 모델과 재학습 모델의 점수가 표시됩니다.';
  if(m){const link=node('a','학습한 모델 내려받기');link.href='/api/runs/models/'+m.id;el('training').append(document.createElement('br'),link);}
}
async function refresh(){data=await api('/api/runs');draw();}
async function task(fn,success){
 if(busy)return;busy=true;document.querySelector('main').setAttribute('inert','');el('notice').textContent='처리 중입니다…';
 try{await fn();await refresh();el('notice').textContent=success;}
 catch(e){el('notice').textContent=e.message;}
 finally{busy=false;document.querySelector('main').removeAttribute('inert');}
}
function start(parent=null){return task(async()=>{const id=crypto.randomUUID();await api('/api/runs',{id,kind:el('scenario').value,text:el('utterance').value,generate:el('generate').checked,parent});selected=id;el('filter').value='전체';},'실행 결과를 저장했습니다.');}
el('start').onsubmit=e=>{e.preventDefault();start();};
el('scenario').onchange=()=>{el('utterance').value=data.cases[el('scenario').value].example;};
el('generate').onchange=()=>{el('utterance').disabled=el('generate').checked;};
el('filter').onchange=draw;
try{await refresh();options(el('scenario'));el('scenario').onchange();}catch(e){el('notice').textContent=e.message;}
