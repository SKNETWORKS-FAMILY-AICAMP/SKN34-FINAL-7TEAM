const el = id => document.getElementById(id);
const node = (tag, value) => { const e = document.createElement(tag); e.textContent = value; return e; };
const field = (dl, title, value) => dl.append(node('dt',title),node('dd',value));
const drafts = new Map();
let data, selected, activeJob, page = 1, busy = false, view = '평가 대기', filter = '';
let displayedView = view, displayedFilter = filter, listRequestId = 0, comparisonRequestId = 0;
async function api(url, body) {
  const res = await fetch(url, body ? {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)} : {})
    .catch(()=>{throw Error('리뷰 서버에 연결하지 못했습니다.');});
  const value = await res.json().catch(()=>null);
  if (!res.ok || value===null) throw Error(typeof value?.detail === 'string' ? value.detail : '요청을 처리하지 못했습니다.');
  return value;
}
function options(select, value) {
  select.replaceChildren(...Object.entries(data.cases).map(([k,v])=>new Option(v.title,k)));
  if(value==='customer')select.add(new Option('손님 자유 상황','customer'));
  if(value) select.value=value;
}
const terms = {menu:'메뉴판',review:'주문 확인',temperature:'온도',cart:'장바구니',large_text:'글씨 크기',category:'카테고리',phase:'화면',pending:'추가 질문',dining:'이용 방식',
read_cart:'주문 내역 안내',store_info:'매장 정보 안내',menu_details:'메뉴 정보 안내',answer_information:'메뉴 정보 조회',previous_screen_help:'이전 화면 버튼 안내',press_control:'버튼 누르기',explain_control:'버튼 안내',staff_request:'직원 문의 안내',off_topic:'카페 외 질문 안내',cannot_help:'요청 재확인',set_dining:'매장·포장 선택',request_cancel:'주문 취소 확인',add_items:'주문 추가',set_cart_quantity:'수량 변경',inform:'안내',ask:'재질문',show_category:'카테고리 열기',open_checkout:'주문 확인 열기',
question_generator:'질문',action_generator:'행동',supervisor:'평가',final_evaluator:'최종평가'};
function state(s,names) {
  if (!s) return '기록 없음';
  const cart=s.cart.map(r=>(names[r.id]??r.id)+' × '+r.quantity+(r.options?.length?' ('+r.options.map(o=>o==='shot_1'?'샷 1개 추가':o).join(', ')+')':'')).join(', ');
  return [terms[s.phase]??s.phase,s.category,s.dining,s.large_text?'큰 글씨':null,cart||'빈 장바구니',s.pending?'질문 · '+(terms[s.pending]??s.pending):''].filter(Boolean).join(' / ');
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

function timing(entry) {
  if (!entry) return '시간 자료 없음';
  if (entry.basis==='reused') return '이전 질문 재사용';
  if (entry.basis==='provided') return '입력된 질문';
  if (entry.basis==='batch_unknown') return '기존 묶음 생성 · 시간 자료 없음';
  if (entry.basis==='not_run') return '실행 전 중단';
  if (entry.basis==='receipts') return entry.ms===0?'1초 미만 (추정)':'약 '+duration(entry.ms);
  return (entry.batch_size>1?entry.batch_size+'건 묶음 · ':'')+duration(entry.ms);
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
  return [name,terms[a.field]??a.field,a.category,a.value,a.control_label].filter(Boolean).join(' · ');
}

function showDetail() {
  const root=el('detail'); root.replaceChildren();
  const r=data.runs.find(x=>x.id===selected);
  if(!r){
    root.append(node('p',view==='평가 대기'?'평가할 사례가 없습니다.':'이 조건에 맞는 평가 기록이 없습니다.'));
    return;
  }
  const d=r.detail, names=d.names??{}, times=r.stage_times??{}, gen=d.generation;
  const question=agentCard(root,'question-stage','질문 에이전트',timing(times.question));
  question.append(node('blockquote',r.text));
  block(question,'주문 상황',d.title??data.cases[r.kind]?.title);
  const action=agentCard(root,'action-stage','행동 에이전트',d.reused_action?'기존 응대 재사용':timing(times.action));
  block(action,'실행한 행동',(d.actions??[]).map(a=>describeAction(a,names)).join(' → ')||(d.source==='openai' && d.message?'안내만 하였습니다.':'실행 기록 없음'));
  block(action,'손님에게 한 말',d.message);
  if(d.before) block(action,'주문 전',state(d.before,names));
  if(d.after) block(action,'주문 후',state(d.after,names));
  const judge=agentCard(root,'judge-stage','평가 에이전트',timing(times.evaluation));
  block(judge,'자동 판정',r.status);
  block(judge,'판정 이유',d.reason||d.error);
  if(d.mismatch?.length) block(judge,'기대와 달랐던 항목',d.mismatch.map(k=>terms[k]??k).join(', '));
  const retry=r.auto_retry;
  const final=agentCard(root,'final-stage','최종평가 에이전트',times.final?timing(times.final):'');
  const feedback=d.suggested_feedback??(d.trial_kind==='auto'?d.feedback:null);
  block(final,'교정 피드백',feedback);
  if(r.attention && (d.followup||retry))block(final,r.attention.label,r.attention.reason||'감독자가 확인해 주세요.');
  else if(needsReview(r)&&r.status==='검토')block(final,'판단 보류','평가 에이전트가 감독자의 확인이 필요하다고 판단했어요.');
  else if(needsReview(r)&&r.status==='오류')block(final,'교정 미실행','응대가 완료되지 않았어요. 평가 카드에서 오류를 확인해 주세요.');
  const canCorrectSaved=needsReview(r)&&r.status==='실패'&&!d.reused_action&&!feedback&&!times.final&&d.after;
  if(canCorrectSaved){
    block(final,'교정 미실행','이 사례에는 최종평가 에이전트가 작성한 피드백이 없어요.');
    const correct=node('button','기존 응대에서 교정 피드백 만들기');correct.className='button';
    correct.onclick=()=>start(r.id,false,true);final.append(correct);
  }
  if(retry){
    block(final,'자동 재평가', [retry.status,retry.disposition].filter(Boolean).join(' · '));
    if(retry.actions && retry.after) block(final,'재실행 동작',retry.actions.map(a=>describeAction(a,retry.names??names)).join(' → ')||'안내만 하였습니다.');
    block(final,'재실행 응대',retry.message);
    if(retry.after) block(final,'재실행 후 주문',state(retry.after,retry.names??names));
    block(final,'재평가 근거',retry.error??retry.note??retry.reason);
  }
  if(!feedback&&!retry&&!r.attention)block(final,'처리 결과','교정 없이 종료되었습니다.');
  const approved=r.approved_example?JSON.parse(r.approved_example):null;
  if(['통과','실패','검토','오류'].includes(r.status)) {
    const supervisor=node('section',''); supervisor.className='supervisor';
    supervisor.append(node('h3','내 최종 평가'));root.append(supervisor);
    if(r.human_retry){
      const attempt=r.human_retry;
      block(supervisor,'내 수정안 재평가', [attempt.status,attempt.disposition].filter(Boolean).join(' · '));
      block(supervisor,'입력한 피드백',attempt.feedback);
      block(supervisor,'수정안 적용 결과',attempt.message);
      block(supervisor,'수정안 판정 근거',attempt.reason??attempt.error);
    }
    if(approved?.authority==='human'){

      block(supervisor,'정답 행동',approved.actions.map(a=>describeAction(a,names)).join(' → '));
      block(supervisor,'정답 적용 후',state(approved.expected,names));
      block(supervisor,'정답 안내',approved.reply);
      block(supervisor,'학습 반영',r.model_id?'승인 사례 저장 · 의도 모델 #'+r.model_id:'승인 사례 저장 · 다음 유사 주문에 참고');
    }
    for(const event of r.reviews??[]) {
      const date=event.recorded_at ? new Date(event.recorded_at.replace(' ','T')+'Z').toLocaleString('ko-KR') : '';
      block(supervisor,[event.decision,date].filter(Boolean).join(' · '),event.feedback||'별도 의견 없이 처리');
    }
    const canTrain=d.before!=null && Array.isArray(d.initial) && d.expected!=null;
    const form=node('form',''), label=node('label',canTrain?'이 상황에서 어떻게 응대해야 하나요?':'이 오류를 어떻게 평가하나요?');
    const comment=node('textarea',''); comment.required=true;comment.maxLength=600;
    comment.placeholder=!canTrain?'예: 질문 생성 중 멈췄습니다. 다시 실행해 주세요.':'예: 두 잔을 더 담지 말고, 이미 담긴 커피를 두 잔으로 바꿔 주세요.';
    comment.value=drafts.get(r.id)?.text??(r.human_retry?.feedback??(approved?.authority==='human'?approved.guidance
      : d.suggested_feedback??(d.trial_kind==='auto'?d.feedback:'')));
    const initialComment=comment.value;
    const base=drafts.has(r.id)?drafts.get(r.id).revision:r.revision;
    comment.oninput=()=>drafts.set(r.id,{text:comment.value,revision:base});
    label.append(comment);
    const approve=node('button','저장하고 재평가'); approve.className='button primary';
    const note=node('button','평가만 기록'); note.className='button review-note';
    form.append(label);
    const accept=node('button','실제 응대 그대로 승인'); accept.className='button'; accept.formNoValidate=true;
    if(canTrain&&needsReview(r)&&d.after&&Array.isArray(d.actions)&&r.status!=='오류')form.append(accept);
    if(canTrain)form.append(approve);
    if(needsReview(r))form.append(note);
    form.onsubmit=e=>{e.preventDefault();task(async()=>{
      if(e.submitter===accept){
        const typed=comment.value.trim()===initialComment.trim()?'':comment.value.trim();
        const accepted=await api('/api/runs/'+r.id+'/accept',{feedback:typed});
        drafts.delete(r.id);switchView('평가 기록',false);selected=r.id;
        return '실제 응대를 정답으로 승인했습니다.'+similarNote(accepted);
      }
      const recordOnly=e.submitter===note||!canTrain;
      const path=recordOnly?'/review-note':'/final';
      if(!recordOnly)el('notice').textContent='같은 발화에서 수정안을 검증하고 있습니다…';
      const saved=await api('/api/runs/'+r.id+path,{feedback:comment.value,revision:base});
      drafts.delete(r.id);
      if(recordOnly)return '피드백을 평가 기록에 저장했습니다.';
      const result=saved.reevaluation;
      if(!saved.published) return '수정안 재평가 결과 · '+result.status+' · 승인 사례에 반영되지 않았습니다.';
      switchView('평가 기록',false);
      selected=r.id;
      return (result?'재평가를 통과해 최종 정답을 저장했습니다.':'이미 저장된 최종 정답입니다.')+similarNote(saved);
    });};
    if(needsReview(r)){
      supervisor.append(form);
      const dismiss=node('button','학습에서 제외'); dismiss.className='button';
      dismiss.onclick=()=>task(async()=>{await api('/api/runs/'+r.id+'/dismiss',{feedback:comment.value});drafts.delete(r.id);},'학습 제외 결과를 평가 기록에 저장했습니다.');
      supervisor.append(dismiss);
    }else if(canTrain){
      const edit=node('details','');edit.append(node('summary',approved?.authority==='human'?'정답 수정':'최종 정답 입력'),form);
      edit.open=drafts.has(r.id);supervisor.append(edit);
    }
  }
  const audit=node('details',''), dl=node('dl',''); audit.append(node('summary','실행 기록과 비용'),dl);root.append(audit);
  const receipts=data.usage.filter(x=>x.run_id===r.id);
  const finalReceipts=data.usage.filter(x=>x.run_id==='final:'+r.id);
  if(r.rerun_passed)field(dl,'후속 평가','같은 발화 재실행 통과');
  if(r.disposition)field(dl,'처리 결과',r.disposition);
  if(Object.values(times).some(t=>t.basis==='receipts'))field(dl,'시간 산정','약으로 표시한 시간은 실행 시작 시각과 단계별 응답 수신 시각의 차이입니다. 기존 기록의 정밀도는 1초입니다.');
  field(dl,'이 실행의 예상 비용',cost(receipts));
  if(finalReceipts.length)field(dl,'최종 평가 해석 비용',cost(finalReceipts)+' · '+finalReceipts.reduce((n,row)=>n+row.total,0).toLocaleString()+'토큰');
  if(retry)field(dl,'자동 재평가 비용',cost(data.usage.filter(row=>row.run_id===retry.id)));
  if(r.human_retry)field(dl,'내 수정안 재평가 비용',cost(data.usage.filter(row=>row.run_id===r.human_retry.id)));
  field(dl,'역할별 사용량',receipts.map(t=>terms[t.role]+' · '+cost([t])+' · '+t.total.toLocaleString()+'토큰').join('\n')||'기록 없음');
  if(gen?.batch_size>1)field(dl,'질문 생성 비용','묶음 생성 비용은 누적 예상 비용에 포함됩니다.');
  if(d.expected)field(dl,'자동 평가의 기준 상태',state(d.expected,names));
  if(d.rubric)field(dl,'생성 시 응대 기준',d.rubric);
  if(d.examples_used)field(dl,'참고한 승인 사례',d.examples_used.length+'건');
  if(gen)field(dl,'질문 생성 모델',gen.model);
  if(r.triage_note && r.disposition!=='사용자 승인')field(dl,'처리 사유',r.triage_note);
  const retryButton=node('button','같은 발화로 다시 실행');retryButton.className='button';retryButton.onclick=()=>start(r.id,!needsReview(r));audit.append(retryButton);
}
function needsReview(r){return !r.human_reviewed && !r.case_completed && ['실패','검토','오류'].includes(r.status);}
function draw(){
  const counts=data.counts, passed=counts['통과']??0, failed=counts['실패']??0, review=counts['검토']??0;
  const completed=passed+failed+review;
  const values=[['평가 대기',data.waiting+'건'],['실행',Object.values(counts).reduce((a,b)=>a+b,0)+'건'],['통과율',completed?Math.round(100*passed/completed)+'%':'—'],['실패 / 검토',failed+' / '+review],['누적 예상 비용',cost(data.usage_total.total?[data.usage_total]:[])],['기록된 GPT 토큰',(data.usage_total.total??0).toLocaleString()]];
  page=data.page;
  el('page').textContent=page+' / '+data.last_page;
  el('prev-page').disabled=page<=1;el('next-page').disabled=page>=data.last_page;
  el('metrics').replaceChildren(...values.map(([k,v])=>{const n=node('div',k);n.append(node('strong',v));return n;}));
  el('inbox-count').textContent=data.waiting;
  el('history-count').textContent=data.history_count;
  const list=data.runs;
  if(!list.some(r=>r.id===selected))selected=list[0]?.id;
  el('queue').replaceChildren(...list.map(r=>{
    const status=r.attention?.label??(r.human_reviewed?'내 평가 · '+r.status:r.rerun_passed?'재실행 통과':r.case_completed?'처리 이력 · '+r.status:r.status);
    const b=node('button',status+' · '+(r.text||'발화 생성 전'));
    b.className='question'; b.setAttribute('aria-pressed',String(selected===r.id));
    const time=node('span','행동 응답 · '+timing(r.stage_times?.action));time.className='queue-time';b.append(time);
    b.onclick=()=>{selected=r.id;draw();};return b;
  }));
  if(!list.length)el('queue').append(node('p','해당하는 사례가 없습니다.'));
  showDetail();
  const m=data.model;
  el('training').textContent=m?'모델 #'+m.id+' · 학습 '+m.samples+'문장 · 승인 사례 '+m.approved+'건 · 독립 진단 '+m.evaluation.diagnostic.before.correct+' → '+m.evaluation.diagnostic.after.correct+' / '+m.evaluation.diagnostic.after.total+' · 합성 시험 '+m.evaluation.synthetic.before.correct+' → '+m.evaluation.synthetic.after.correct+' / '+m.evaluation.synthetic.after.total:'승인한 단일 의도 사례가 생기면 기존 모델과 재학습 모델의 점수가 표시됩니다.';
  if(m){const link=node('a','학습한 모델 내려받기');link.href='/api/runs/models/'+m.id;el('training').append(document.createElement('br'),link);}
}
async function refreshList(){
  const request=++listRequestId;
  const params=new URLSearchParams({view,result:filter,page:String(page)});
  try{
    const runs=await api('/api/runs?'+params);
    if(request!==listRequestId)return;
    if(view!==displayedView){
      el('inbox-tab').setAttribute('aria-pressed',String(view==='평가 대기'));
      el('history-tab').setAttribute('aria-pressed',String(view==='평가 기록'));
      el('list-heading').textContent=view;
      const filters=view==='평가 대기'?['실패','검토','오류']:['자동 통과','직원 안내 통과','내 평가'];
      el('filter').replaceChildren(new Option('전체',''),...filters.map(value=>new Option(value,value)));
    }
    displayedView=view;
    displayedFilter=filter;
    el('filter').value=filter;
    const first=!data;
    data=runs;
    draw();
    if(first){
      options(el('scenario'));
      el('scenario').onchange();
      el('case-start').disabled=false;
      el('queue-status').hidden=true;
      el('list-retry').hidden=true;
    }
  }catch(error){
    if(request!==listRequestId)return;
    view=displayedView;
    filter=displayedFilter;
    page=data?.page??1;
    el('filter').value=filter;
    throw error;
  }finally{
    if(request===listRequestId){
      el('workspace').inert=false;
      el('workspace').removeAttribute('aria-busy');
    }
  }
}
async function refresh(){
  await Promise.all([refreshList(),loadComparisons()]);
}
function loadComparisons(){
  return refreshComparisons().catch(()=>{
    el('comparison-results').textContent='전후 비교 기록을 불러오지 못했습니다.';
  });
}
async function refreshComparisons(){
  const request=++comparisonRequestId;
  const comparisons=await api('/api/comparisons');
  if(request!==comparisonRequestId)return;
  const select=el('comparison-case');
  if(!select.length){
    for(const [key,label] of Object.entries(comparisons.cases))select.add(new Option(label,key));
    select.add(new Option('전체 7개 상황','all'));
  }
  el('comparison-start').disabled=false;
  const target=el('comparison-results');target.replaceChildren();
  for(const report of comparisons.reports){
    const section=node('details','');section.open=target.childElementCount===0;
    section.append(node('summary',report.status+' · '+report.planned+'개 상황 · 승인 사례 '+report.approved+'건'));
    const arms=(report.arms??[{key:'before',label:'적용 전'},{key:'after',label:'적용 후'}]).map(a=>[a.key,a.label]);
    const table=node('table','');table.className='comparison-table';
    const head=table.createTHead().insertRow();
    for(const h of ['조건','상태 일치','판정 통과','오류','중앙값','p95','토큰','비용'])head.append(node('th',h));
    const body=table.createTBody();
    for(const [arm,name] of arms){
      const s=report.summary[arm];if(!s)continue;
      const tr=body.insertRow();
      for(const v of [name,(s.state_match??'—')+'/'+s.completed,s.passed+'/'+s.completed,s.errors+'건',
        s.median_ms!=null?(s.median_ms/1000).toFixed(2)+'초':'—',s.p95_ms!=null?(s.p95_ms/1000).toFixed(2)+'초':'—',
        s.tokens.toLocaleString(),cost([s])])tr.append(node('td',v));
    }
    section.append(table);
    for(const row of report.results){
      const detail=node('details','');detail.append(node('summary',row.title+' · '+arms.map(([arm])=>row[arm]?.status??'대기').join(' → ')));
      detail.append(node('p',row.text));
      for(const [arm,name] of arms){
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
    const mode=el('comparison-mode').value;
    const options=mode==='curve'?{sizes:[0,100,300,100000]}:mode==='variants'?{variants:true}:{};
    try{await api('/api/comparisons',{id:crypto.randomUUID(),case:el('comparison-case').value,...options});}
    finally{clearInterval(progress);}
  },'전후 비교를 저장했습니다.');
};
function similarNote(r){return r?.similar_reevaluation?' 비슷한 평가 대기 질문 '+r.similar_reevaluation+'건을 새 정답으로 다시 평가합니다. 통과하면 대기에서 빠집니다.':'';}
async function task(fn,success){
 if(busy)return;busy=true;document.querySelector('main').setAttribute('inert','');el('notice').textContent='처리 중입니다…';
 try{const message=await fn();await refresh();el('notice').textContent=success??message;}
 catch(e){el('notice').textContent=e.message;}
 finally{busy=false;document.querySelector('main').removeAttribute('inert');}
}
function start(parent=null, completedCase=false, evaluateSaved=false){
  return task(async()=>{
    const id=crypto.randomUUID();
    const result=await api('/api/runs',{id,kind:el('scenario').value,text:el('utterance').value,generate:el('generate').checked,parent,evaluate_saved:evaluateSaved});
    const autoPassed=['자동 승인','기존 승인 유지'].includes(result.auto_retry?.disposition);
    switchView(completedCase||result.status==='통과'||autoPassed?'평가 기록':'평가 대기',false);selected=id;
  },'실행 결과와 응답 시간을 저장했습니다.');
}
el('start').onsubmit=e=>{e.preventDefault();start();};
el('scenario').onchange=()=>{el('utterance').value=data.cases[el('scenario').value].example;};
el('generate').onchange=()=>{el('utterance').disabled=el('scenario').disabled=el('generate').checked;};
function updateList(){
  const workspace=el('workspace');
  el('notice').textContent='';
  if(!data){
    el('queue-status').textContent='평가 목록을 불러오는 중입니다.';
    el('list-retry').hidden=true;
  }
  workspace.inert=view!==displayedView;
  workspace.setAttribute('aria-busy','true');
  refreshList().catch(e=>{
    if(data){
      el('notice').textContent=e.message;
    }else{
      el('queue-status').textContent='평가 목록을 불러오지 못했습니다.';
      el('list-retry').hidden=false;
    }
  });
}
function showCurve(on){
  el('curve-panel').hidden=!on; el('workspace').hidden=on;
  el('curve-tab').setAttribute('aria-pressed',String(on));
  if(on){el('inbox-tab').setAttribute('aria-pressed','false');el('history-tab').setAttribute('aria-pressed','false');loadCurve();}
  else{el('inbox-tab').setAttribute('aria-pressed',String(view==='평가 대기'));el('history-tab').setAttribute('aria-pressed',String(view==='평가 기록'));}
}
function switchView(next, reload=true){
  if(!el('curve-panel').hidden){showCurve(false);if(view===next)return;}
  if(view===next && reload)return;
  view=next;page=1;filter='';
  if(reload)updateList();
}
el('inbox-tab').onclick=()=>switchView('평가 대기');
el('history-tab').onclick=()=>switchView('평가 기록');
el('list-retry').onclick=updateList;
el('curve-tab').onclick=()=>showCurve(true);
const SERIES={hit:'#2f6fb0',lexical:'#9aa7b1',state:'#245b40',judge:'#c07a12',median:'#245b40',p95:'#b5473a'};
function lineChart(target,series,{max,unit,xLabel='승인 사례 수 (건)'}){
  const W=520,H=260,L=46,R=12,T=14,B=34,ns='http://www.w3.org/2000/svg';
  const xs=series.flatMap(s=>s.points.map(p=>p[0]));
  const svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox',`0 0 ${W} ${H}`);svg.setAttribute('role','img');
  const add=(tag,attrs,text)=>{const e=document.createElementNS(ns,tag);for(const[k,v]of Object.entries(attrs))e.setAttribute(k,v);if(text!=null)e.textContent=text;svg.append(e);return e;};
  if(!xs.length){target.replaceChildren(node('p','아직 기록이 없습니다.'));return;}
  const xMax=Math.max(100,...xs), yMax=max??Math.max(1,...series.flatMap(s=>s.points.map(p=>p[1])))*1.15;
  const x=v=>L+(W-L-R)*v/xMax, y=v=>H-B-(H-T-B)*v/yMax;
  for(let i=0;i<=4;i++){const v=yMax*i/4;add('line',{x1:L,x2:W-R,y1:y(v),y2:y(v),stroke:'#e3e9e5'});
    add('text',{x:L-6,y:y(v)+4,'text-anchor':'end','font-size':11,fill:'#496153'},unit==='%'?Math.round(v*100)+'%':v.toFixed(1));}
  const ticks=[...new Set(xs)].sort((a,b)=>a-b);
  for(const t of ticks)add('text',{x:x(t),y:H-B+16,'text-anchor':'middle','font-size':11,fill:'#496153'},t);
  add('text',{x:(L+W-R)/2,y:H-4,'text-anchor':'middle','font-size':11,fill:'#496153'},xLabel);
  for(const s of series){
    if(!s.points.length)continue;
    const pts=[...s.points].sort((a,b)=>a[0]-b[0]);
    add('polyline',{points:pts.map(p=>x(p[0])+','+y(p[1])).join(' '),fill:'none',stroke:s.color,'stroke-width':2.5,'stroke-dasharray':s.dash??''});
    for(const p of pts){const c=add('circle',{cx:x(p[0]),cy:y(p[1]),r:4,fill:s.color});
      const t=document.createElementNS(ns,'title');t.textContent=s.name+' · '+p[0]+'건 · '+(unit==='%'?(p[1]*100).toFixed(1)+'%':p[1].toFixed(2)+'초');c.append(t);}
  }
  const legend=node('div','');legend.className='curve-legend';
  for(const s of series){const i=node('span',s.name);i.style.setProperty('--c',s.color);legend.append(i);}
  target.replaceChildren(svg,legend);
}
let retrievalCache=null;
async function loadCurve(recompute=false){
  try{
    const c=await api('/api/curve');
    const b=await api('/api/curve/batches').catch(()=>null);
    if(b){
      lineChart(el('curve-batches'),[
        {name:'첫 판정 통과율',color:SERIES.judge,points:b.batches.map(x=>[x.end,x.passed])},
        {name:'기대 상태 일치율',color:SERIES.state,dash:'5 4',points:b.batches.map(x=>[x.end,x.state_match])},
      ],{max:1,unit:'%',xLabel:'평가한 질문 수 (건)'});
      const last=b.batches.slice(-2);
      lineChart(el('curve-speed'),[
        {name:'행동 에이전트 중앙값',color:SERIES.median,points:b.batches.filter(x=>x.median_ms!=null).map(x=>[x.end,x.median_ms/1000])},
        {name:'p95',color:SERIES.p95,dash:'5 4',points:b.batches.filter(x=>x.p95_ms!=null).map(x=>[x.end,x.p95_ms/1000])},
      ],{unit:'s',xLabel:'평가한 질문 수 (건)'});
      el('curve-batches-note').textContent='처음 평가한 질문 '+b.total+'건'+(last.length===2?' · 최근 두 묶음 통과율 변화 '+((last[1].passed-last[0].passed)*100).toFixed(1)+'%p':'')+' · 재시도는 제외';
    }
    if(recompute||!retrievalCache)retrievalCache=await (recompute?api('/api/curve/retrieval',{}):api('/api/curve/retrieval')).catch(e=>({error:e.message}));
    const done=c.points.filter(p=>p.status==='완료'&&p.summary?.completed);
    el('curve-status').textContent='현재 승인 사례 '+c.approved+'건 · 정확도·속도는 자동 실행의 랜덤 질문 100건마다 갱신'+(c.running?' · '+c.running:'')+(c.error?' · '+c.error:'')+(retrievalCache?.error?' · 검색 품질: '+retrievalCache.error:retrievalCache?.computed_at?' · 검색 품질은 승인 '+retrievalCache.approved_at_compute+'건 시점 저장값':'');
    el('curve-now').disabled=el('curve-backfill').disabled=Boolean(c.running);
    const rate=(p,k)=>[p.approved,(p.summary[k]??0)/p.summary.completed];
    const table=retrievalCache?.table??[];
    lineChart(el('curve-accuracy'),[
      {name:'검색 Hit@3 (벡터+문자)',color:SERIES.hit,points:table.filter(r=>r.retrieval==='벡터+문자').map(r=>[r.approved,r.hit_at_3])},
      {name:'검색 Hit@3 (문자만)',color:SERIES.lexical,dash:'5 4',points:table.filter(r=>r.retrieval==='문자만').map(r=>[r.approved,r.hit_at_3])},
    ],{max:1,unit:'%'});
    const t=node('table','');t.className='comparison-table';
    const h=t.createTHead().insertRow();for(const v of ['승인 사례','방식','상태 일치','판정 통과','중앙값','p95','비용'])h.append(node('th',v));
    const kinds={auto:'자동 100건',manual:'수동',backfill:'곡선 재현'};
    for(const p of c.points){const r=t.createTBody().insertRow(),s=p.summary??{};
      for(const v of [p.approved+'건',kinds[p.kind]??p.kind,p.status==='완료'?s.state_match+'/'+s.completed:p.status,p.status==='완료'?s.passed+'/'+s.completed:'—',
        s.median_ms!=null?(s.median_ms/1000).toFixed(2)+'초':'—',s.p95_ms!=null?(s.p95_ms/1000).toFixed(2)+'초':'—',s.completed?cost([s]):'—'])r.append(node('td',v));}
    el('curve-table').replaceChildren(t);
    if(c.running&&!el('curve-panel').hidden)setTimeout(()=>loadCurve(),5000);
  }catch(e){el('curve-status').textContent=e.message;}
}
el('curve-now').onclick=()=>api('/api/curve',{mode:'now'}).then(r=>{el('notice').textContent='GPT 평가 '+r.planned+'건을 시작했습니다.';loadCurve();}).catch(e=>el('notice').textContent=e.message);
el('curve-backfill').onclick=()=>api('/api/curve',{mode:'backfill'}).then(r=>{el('notice').textContent='곡선 재현 GPT 평가 '+r.planned+'건을 시작했습니다.';loadCurve();}).catch(e=>el('notice').textContent=e.message);
el('curve-retrieval-run').onclick=()=>{el('curve-status').textContent='검색 품질을 계산하는 중입니다…';loadCurve(true);};
el('filter').onchange=()=>{filter=el('filter').value;page=1;updateList();};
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
updateList();
loadComparisons();
jobStatus().catch(()=>el('auto-state').textContent='자동 실행 상태를 불러오지 못했습니다.');
