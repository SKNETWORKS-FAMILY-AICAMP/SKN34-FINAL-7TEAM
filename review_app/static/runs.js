const el = id => document.getElementById(id);
const node = (tag, value) => { const e = document.createElement(tag); e.textContent = value; return e; };
const field = (dl, title, value) => dl.append(node('dt',title),node('dd',value));
const drafts = new Map();
let data, selected, activeJob, page = 1, busy = false;
async function api(url, body) {
  const res = await fetch(url, body ? {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)} : {});
  const value = await res.json();
  if (!res.ok) throw Error(typeof value.detail === 'string' ? value.detail : '요청을 처리하지 못했습니다.');
  return value;
}
function options(select, value) {
  select.replaceChildren(...Object.entries(data.cases).map(([k,v])=>new Option(v.title,k)));
  if(value==='customer')select.add(new Option('손님 자유 상황','customer'));
  if(value) select.value=value;
}
const terms = {menu:'메뉴판',review:'주문 확인',temperature:'온도',cart:'장바구니',category:'카테고리',phase:'화면',pending:'추가 질문',dining:'이용 방식',
store_info:'매장 정보 안내',menu_details:'메뉴 정보 안내',answer_information:'메뉴 정보 조회',staff_request:'직원 문의 안내',off_topic:'카페 외 질문 안내',cannot_help:'요청 재확인',set_dining:'매장·포장 선택',request_cancel:'주문 취소 확인',add_items:'주문 추가',set_cart_quantity:'수량 변경',inform:'안내',ask:'재질문',show_category:'카테고리 열기',open_checkout:'주문 확인 열기',
question_generator:'질문',action_generator:'행동',supervisor:'평가'};
function state(s,names) {
  if (!s) return '기록 없음';
  const cart=s.cart.map(r=>(names[r.id]??r.id)+' × '+r.quantity+(r.options?.length?' ('+r.options.map(o=>o==='shot_1'?'샷 1개 추가':o).join(', ')+')':'')).join(', ');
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
function duration(ms) {
  if (!Number.isFinite(ms)) return '시간 기록 없음';
  return ms < 1000 ? ms+' ms' : (ms/1000).toLocaleString('ko-KR',{maximumFractionDigits:2})+'초';
}

function agentCard(root, role, title, timing) {
  const section=node('section','');
  section.className='agent-card '+role;
  const header=node('header','');
  header.append(node('h3',title),node('span',timing));
  section.append(header);
  root.append(section);
  return section;
}

function block(section, title, value) {
  if (!value) return;
  const group=node('div',''); group.className='result-block';
  group.append(node('strong',title),node('p',value));section.append(group);
}

function describeAction(a,names) {
  const name=terms[a.type]??a.type;
  if(a.type==='add_items') return name+' · '+a.items.map(i=>(names[i.menu_id]??i.menu_id)+' × '+i.quantity).join(', ');
  if(a.type==='set_cart_quantity') return a.quantity ? name+' · '+a.quantity+'개' : '장바구니에서 삭제';
  return [name,terms[a.field]??a.field,a.category,a.value].filter(Boolean).join(' · ');
}

function showDetail() {
  const root=el('detail'); root.replaceChildren();
  const r=data.runs.find(x=>x.id===selected);
  if(!r){
    root.append(node('p',el('filter').value==='내 검토 대기'?'직접 검토할 사례가 없습니다.':'표시할 주문 사례가 없습니다.'));
    if (el('filter').value!=='전체') {
      const all=node('button','전체 사례 보기'); all.className='button';
      all.onclick=()=>{el('filter').value='전체';page=1;updateList();}; root.append(all);
    }
    return;
  }
  const d=r.detail, names=d.names??{}, times=d.timings_ms??{}, gen=d.generation;
  const qTime=r.parent?'이전 질문 재사용':gen?.batch_size>1?gen.batch_size+'건 함께 생성 · '+duration(gen.elapsed_ms):
    gen||times.question!=null?duration(gen?.elapsed_ms??times.question):'기존 질문';
  const question=agentCard(root,'question-stage','질문 에이전트',qTime);
  question.append(node('blockquote',r.text));
  block(question,'주문 상황',d.title??data.cases[r.kind]?.title);
  const action=agentCard(root,'action-stage','행동 에이전트',duration(times.action));
  block(action,'실행한 행동',(d.actions??[]).map(a=>describeAction(a,names)).join(' → ')||'실행 기록 없음');
  block(action,'손님에게 한 말',d.message);
  if(d.before) block(action,'주문 전',state(d.before,names));
  if(d.after) block(action,'주문 후',state(d.after,names));
  const judge=agentCard(root,'judge-stage','평가 에이전트',duration(times.evaluation));
  block(judge,'자동 판정',r.status);
  block(judge,'판정 이유',d.reason||d.error);
  if(d.mismatch?.length) block(judge,'기대와 달랐던 항목',d.mismatch.map(k=>terms[k]??k).join(', '));
  const approved=r.approved_example?JSON.parse(r.approved_example):null;
  if(['통과','실패','검토'].includes(r.status)) {
    const supervisor=node('section',''); supervisor.className='supervisor';
    supervisor.append(node('h3','내 최종 평가'));root.append(supervisor);
    if(approved?.authority==='human'){
      block(supervisor,'저장한 정답',approved.guidance);
      block(supervisor,'정답 행동',approved.actions.map(a=>describeAction(a,names)).join(' → '));
      block(supervisor,'정답 적용 후',state(approved.expected,names));
      block(supervisor,'정답 안내',approved.reply);
      block(supervisor,'학습 반영',r.model_id?'승인 사례 저장 · 의도 모델 #'+r.model_id:'승인 사례 저장 · 다음 유사 주문에 참고');
    }
    const form=node('form',''), label=node('label','이 상황에서 어떻게 응대해야 하나요?');
    const comment=node('textarea',''); comment.required=true;comment.maxLength=600;
    comment.placeholder='예: 두 잔을 더 담지 말고, 이미 담긴 커피를 두 잔으로 바꿔 주세요.';
    comment.value=drafts.get(r.id)?.text??(approved?.authority==='human'?approved.guidance:'');
    const base=drafts.has(r.id)?drafts.get(r.id).revision:r.revision;
    comment.oninput=()=>drafts.set(r.id,{text:comment.value,revision:base});
    label.append(comment);
    const approve=node('button','정답으로 저장'); approve.className='button primary';
    form.append(label,approve);
    form.onsubmit=e=>{e.preventDefault();task(async()=>{
      const saved=await api('/api/runs/'+r.id+'/final',{feedback:comment.value,revision:base});
      drafts.delete(r.id);
      return '정답을 저장했습니다. '+(saved.model_id?'의도 모델 #'+saved.model_id+'에 반영했습니다.':'다음 유사 주문에서 참고합니다.');
    });};
    if(needsReview(r)){
      supervisor.append(form);
      const dismiss=node('button','학습에서 제외'); dismiss.className='button';
      dismiss.onclick=()=>task(async()=>{await api('/api/runs/'+r.id+'/dismiss',{});drafts.delete(r.id);},'학습에서 제외했습니다.');
      supervisor.append(dismiss);
    }else{
      const edit=node('details','');edit.append(node('summary',approved?.authority==='human'?'정답 수정':'최종 정답 입력'),form);
      edit.open=drafts.has(r.id);supervisor.append(edit);
    }
  }
  const audit=node('details',''), dl=node('dl',''); audit.append(node('summary','실행 기록과 비용'),dl);root.append(audit);
  const receipts=data.usage.filter(x=>x.run_id===r.id);
  const finalReceipts=data.usage.filter(x=>x.run_id==='final:'+r.id);
  if(r.disposition)field(dl,'처리 결과',r.disposition);
  field(dl,'질문·행동·평가 예상 비용',cost(receipts));
  if(finalReceipts.length)field(dl,'최종 평가 해석 비용',cost(finalReceipts)+' · '+finalReceipts.reduce((n,row)=>n+row.total,0).toLocaleString()+'토큰');
  field(dl,'역할별 사용량',receipts.map(t=>terms[t.role]+' · '+cost([t])+' · '+t.total.toLocaleString()+'토큰').join('\n')||'기록 없음');
  if(gen?.batch_size>1)field(dl,'질문 생성 비용','묶음 생성 비용은 누적 예상 비용에 포함됩니다.');
  if(d.expected)field(dl,'자동 평가의 기준 상태',state(d.expected,names));
  if(d.rubric)field(dl,'생성 시 응대 기준',d.rubric);
  if(d.examples_used)field(dl,'참고한 승인 사례',d.examples_used.length+'건');
  if(gen)field(dl,'질문 생성 모델',gen.model);
  if(r.triage_note && r.disposition!=='사용자 승인')field(dl,'처리 사유',r.triage_note);
  const retry=node('button','같은 발화로 다시 실행');retry.className='button';retry.onclick=()=>start(r.id);audit.append(retry);
}
function needsReview(r){return r.disposition==='검토 대기'||(!r.disposition&&!r.approved_kind&&r.status==='검토');}
function draw(){
  const counts=data.counts, passed=counts['통과']??0, failed=counts['실패']??0, review=counts['검토']??0;
  const completed=passed+failed+review;
  const values=[['내 검토 대기',data.waiting+'건'],['실행',Object.values(counts).reduce((a,b)=>a+b,0)+'건'],['통과율',completed?Math.round(100*passed/completed)+'%':'—'],['실패 / 검토',failed+' / '+review],['누적 예상 비용',cost(data.usage_total.total?[data.usage_total]:[])],['기록된 GPT 토큰',(data.usage_total.total??0).toLocaleString()]];
  page=data.page;
  el('page').textContent=page+' / '+data.last_page;
  el('prev-page').disabled=page<=1;el('next-page').disabled=page>=data.last_page;
  el('metrics').replaceChildren(...values.map(([k,v])=>{const n=node('div',k);n.append(node('strong',v));return n;}));
  const priority={실패:0,검토:1,오류:2};
  const list=data.runs.filter(r=>el('filter').value==='내 검토 대기'?needsReview(r):el('filter').value==='전체'||r.status===el('filter').value).sort((a,b)=>(priority[a.status]??3)-(priority[b.status]??3));
  if(!list.some(r=>r.id===selected))selected=list[0]?.id;
  el('queue').replaceChildren(...list.map(r=>{const b=node('button',r.status+' · '+r.text);b.className='question';b.setAttribute('aria-pressed',String(selected===r.id));b.onclick=()=>{selected=r.id;draw();};return b;}));
  if(!list.length)el('queue').append(node('p','해당하는 사례가 없습니다.'));
  showDetail();
  const m=data.model;
  el('training').textContent=m?'모델 #'+m.id+' · 학습 '+m.samples+'문장 · 승인 사례 '+m.approved+'건 · 독립 진단 '+m.evaluation.diagnostic.before.correct+' → '+m.evaluation.diagnostic.after.correct+' / '+m.evaluation.diagnostic.after.total+' · 합성 시험 '+m.evaluation.synthetic.before.correct+' → '+m.evaluation.synthetic.after.correct+' / '+m.evaluation.synthetic.after.total:'승인한 단일 의도 사례가 생기면 기존 모델과 재학습 모델의 점수가 표시됩니다.';
  if(m){const link=node('a','학습한 모델 내려받기');link.href='/api/runs/models/'+m.id;el('training').append(document.createElement('br'),link);}
}
async function refresh(){
  const [runs, comparisons]=await Promise.all([api('/api/runs?view='+encodeURIComponent(el('filter').value)+'&page='+page),api('/api/comparisons')]);
  data=runs;draw();
  const select=el('comparison-case');
  if(!select.length){
    for(const [key,label] of Object.entries(comparisons.cases))select.add(new Option(label,key));
    select.add(new Option('전체 7개 상황','all'));
  }
  const target=el('comparison-results');target.replaceChildren();
  for(const report of comparisons.reports){
    const section=node('details','');section.open=target.childElementCount===0;
    section.append(node('summary',report.status+' · '+report.planned+'개 상황 · 승인 사례 '+report.approved+'건'));
    for(const [arm,name] of [['before','적용 전'],['after','적용 후']]){
      const s=report.summary[arm];if(!s)continue;
      section.append(node('p',name+' · 통과 '+s.passed+'/'+s.completed+' · 오류 '+s.errors+'건 · 주문 처리 중앙값 '+(s.median_ms??'—')+'ms · '+s.tokens.toLocaleString()+'토큰 · '+cost([s])));
    }
    for(const row of report.results){
      const detail=node('details','');detail.append(node('summary',row.title+' · '+(row.before?.status??'대기')+' → '+(row.after?.status??'대기')));
      detail.append(node('p',row.text));
      for(const [arm,name] of [['before','적용 전'],['after','적용 후']]){
        const r=row[arm];if(!r)continue;
        detail.append(node('p',name+' · 참고 사례 '+r.used.length+'건 · '+r.ms+'ms · '+cost([r])+' · '+(r.reason??'')));
        const names=r.names??{};
        detail.append(node('p','최종 기대 · '+state(r.expected,names)));
        for(const t of r.turns){
          detail.append(node('p',t.utterance+' → '+t.reply+' · '+(t.mismatch.length?'상태 불일치 '+t.mismatch.join(', '):'기대 상태 일치')));
          detail.append(node('p','실제 · '+state(t.after,names)));
        }
      }
      section.append(detail);
    }
    target.append(section);
  }
}
el('compare').onsubmit=e=>{
  e.preventDefault();
  task(async()=>{
    const progress=setInterval(()=>refresh().catch(()=>{}),5000);
    try{await api('/api/comparisons',{id:crypto.randomUUID(),case:el('comparison-case').value});}
    finally{clearInterval(progress);}
  },'전후 비교를 저장했습니다.');
};
async function task(fn,success){
 if(busy)return;busy=true;document.querySelector('main').setAttribute('inert','');el('notice').textContent='처리 중입니다…';
 try{const message=await fn();await refresh();el('notice').textContent=success??message;}
 catch(e){el('notice').textContent=e.message;}
 finally{busy=false;document.querySelector('main').removeAttribute('inert');}
}
function start(parent=null){return task(async()=>{const id=crypto.randomUUID();await api('/api/runs',{id,kind:el('scenario').value,text:el('utterance').value,generate:el('generate').checked,parent});selected=id;},'실행 결과를 저장했습니다.');}
el('start').onsubmit=e=>{e.preventDefault();start();};
el('scenario').onchange=()=>{el('utterance').value=data.cases[el('scenario').value].example;};
el('generate').onchange=()=>{el('utterance').disabled=el('scenario').disabled=el('generate').checked;};
const updateList=()=>refresh().catch(e=>el('notice').textContent=e.message);
el('filter').onchange=()=>{page=1;updateList();};
el('prev-page').onclick=()=>{page--;updateList();};
el('next-page').onclick=()=>{page++;updateList();};
async function jobStatus(){
  const status=await api('/api/automatic'), job=status.job; activeJob=job;
  el('auto-models').textContent=Object.entries(status.models).map(([role,model])=>terms[role]+' · '+model).join(' / ');
  const running=job?.state==='실행 중';
  el('auto-start').disabled=Boolean(running||job?.reserved);
  el('auto-stop').hidden=!running;
  el('auto-close').hidden=!(job?.reserved && !running && !job.current_run && job.state!=='사용자 중지');
  el('auto-state').textContent=job ? job.state+' · 평가 '+job.evaluated+' / '+job.target+'건 · 중복·시험 문장 제외 '+job.duplicates+'건 · 이번 작업 예상 비용 '+cost([{nanodollars:job.spent}])+' / 한도 '+(job.budget/1e9).toFixed(2)+'달러'+(job.reserved?' · 호출 예약액 최대 '+(job.reserved/1e9).toFixed(4)+'달러':'') : '자동 실행 대기';
}
el('auto-form').onsubmit=e=>{e.preventDefault();task(async()=>{await api('/api/automatic',{target:Number(el('auto-count').value),budget_cents:Math.round(Number(el('auto-budget').value)*100)});await jobStatus();},'자동 평가를 시작했습니다.');};
el('auto-stop').onclick=()=>task(async()=>{await api('/api/automatic/'+activeJob.id+'/stop',{});await jobStatus();},'새 호출을 중지했습니다.');
el('auto-close').onclick=()=>task(async()=>{await api('/api/automatic/'+activeJob.id+'/settle',{});await jobStatus();},'최대 예약액으로 정산했습니다.');
setInterval(async()=>{try{const previous=activeJob;await jobStatus();
  if((activeJob?.evaluated!==previous?.evaluated||activeJob?.state!==previous?.state)&&!busy&&!el('detail').contains(document.activeElement))await refresh();
}catch(e){el('notice').textContent=e.message;}},5000);
await jobStatus().catch(e=>el('notice').textContent=e.message);
try{await refresh();options(el('scenario'));el('scenario').onchange();}catch(e){el('notice').textContent=e.message;}
