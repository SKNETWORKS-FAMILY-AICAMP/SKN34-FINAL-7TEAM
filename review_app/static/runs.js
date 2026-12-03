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
  const link=d.similar_link, linked=d.similar_reevaluated??[];
  if(link){const p=node('p','🔗 유사 재평가 · 「'+link.source_text+'」 정답 승인으로 다시 평가됨 → '+link.status+(link.score!=null?' (유사도 '+link.score+')':''));p.className='meta similar-link';root.append(p);}
  if(linked.length){const box=node('details','');box.className='similar-link';
    box.append(node('summary','🔗 이 정답으로 연계 재평가 '+linked.length+'건 (통과 '+linked.filter(x=>x.status==='통과').length+')'));
    const ul=node('ul','');for(const x of linked)ul.append(node('li','「'+x.text+'」 → '+x.status+(x.score!=null?' (유사도 '+x.score+')':'')));
    box.append(ul);root.append(box);}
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
  const values=[['평가 대기',data.waiting+'건'],['실행',Object.values(counts).reduce((a,b)=>a+b,0)+'건'],['통과율',completed?Math.round(100*passed/completed)+'%':'—'],['실패 / 검토',failed+' / '+review],['누적 예상 비용',data.usage_total.nanodollars!=null?Math.round(data.usage_total.nanodollars/1e9*1400).toLocaleString('ko-KR')+'원':'—',data.usage_total.nanodollars!=null?'$'+(data.usage_total.nanodollars/1e9).toFixed(2):''],['기록된 GPT 토큰',(data.usage_total.total??0).toLocaleString()]];
  page=data.page;
  el('page').textContent=page+' / '+data.last_page;
  el('prev-page').disabled=page<=1;el('next-page').disabled=page>=data.last_page;
  el('metrics').replaceChildren(...values.map(([k,v,sub])=>{const n=node('div','');n.append(node('span',k),node('strong',v));if(sub)n.append(node('small',sub));return n;}));
  el('inbox-count').textContent=data.waiting;
  el('history-count').textContent=data.history_count;
  const list=data.runs;
  if(!list.some(r=>r.id===selected))selected=list[0]?.id;
  el('queue').replaceChildren(...list.map(r=>{
    const status=r.attention?.label??(r.human_reviewed?'내 평가 · '+r.status:r.rerun_passed?'재실행 통과':r.case_completed?'처리 이력 · '+r.status:r.status);
    const b=node('button','');
    const tone=/실패|불일치/.test(status)?'bad':/검토|보류/.test(status)?'warn':/오류/.test(status)?'error':/통과|승인/.test(status)?'good':'plain';
    const badge=node('span',status);badge.className='badge '+tone;
    b.append(badge,node('span',r.text||'발화 생성 전'));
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
      const filters=view==='평가 대기'?['실패','검토','오류','유사 재평가']:['자동 통과','직원 안내 통과','범위 밖 통과','내 평가','유사 재평가'];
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
function similarNote(r){if(!r?.similar_reevaluation)return '';setTimeout(watchSimilar,3000);return ' 비슷한 평가 대기 질문 '+r.similar_reevaluation+'건을 새 정답으로 다시 평가합니다. 통과하면 대기에서 빠집니다.';}
async function watchSimilar(){
  const s=await api('/api/runs/similar-status').catch(()=>null); if(!s||!s.total)return;
  el('notice').textContent=s.running?'비슷한 평가 대기 질문 재평가 중 · '+s.done+'/'+s.total+'건 · 통과 '+s.passed+'건':'비슷한 질문 재평가 완료 · '+s.total+'건 중 '+s.passed+'건 통과해 대기에서 빠졌습니다.';
  if(s.running)setTimeout(watchSimilar,3000);else if(!busy)refresh();
}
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
const SERIES={hit:'#245b40',lexical:'#b9c2bd',state:'#245b40',judge:'#245b40',median:'#245b40',p95:'#b5473a'};
const C={main:'#245b40',avg:'#9aa9a0',accent:'#b08a3e',soft:'#8fb0a0',grid:'#edf1ee',axis:'#71837a',phase:'#f4f2f8'};
const curveDetail={};
function lineChart(target,series,{max,min=0,unit,xLabel='승인 사례 수 (건)',width=520,height=260,markers=[],bands=[],tooltip=null}){
  const W=width,H=height,L=44,R=60,T=16,ns='http://www.w3.org/2000/svg';
  const xs=series.flatMap(s=>s.points.map(p=>p[0]));
  const svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox',`0 0 ${W} ${H}`);svg.setAttribute('role','img');
  const add=(tag,attrs,text,parent=svg)=>{const e=document.createElementNS(ns,tag);for(const[k,v]of Object.entries(attrs))e.setAttribute(k,v);if(text!=null)e.textContent=text;parent.append(e);return e;};
  if(!xs.length){target.replaceChildren(node('p','아직 기록이 없습니다.'));return;}
  const xMin=Math.min(0,...xs),xMax=Math.max(100,...xs), yMax=max??Math.max(1,...series.flatMap(s=>s.points.map(p=>p[1])))*1.15;
  const B=markers.length?44:38;
  const x=v=>L+(W-L-R)*(v-xMin)/(xMax-xMin), y=v=>H-B-(H-T-B)*(Math.min(Math.max(v,min),yMax)-min)/(yMax-min);
  for(const b of bands){const x0=x(Math.max(xMin,b.from)),x1=x(Math.min(xMax,b.to));
    if(b.color)add('rect',{x:x0,y:T,width:Math.max(0,x1-x0),height:H-T-B,fill:b.color});
    add('text',{x:x0+6,y:T+12,'font-size':10.5,fill:C.axis},b.label);}
  const span=yMax-min,step=unit==='%'?(span>0.45?0.1:0.05):niceStep(span/4);
  for(let v=Math.ceil(min/step-1e-9)*step;v<=yMax+1e-9;v+=step){add('line',{x1:L,x2:W-R,y1:y(v),y2:y(v),stroke:C.grid});
    add('text',{x:L-8,y:y(v)+4,'text-anchor':'end','font-size':11,fill:C.axis},unit==='%'?Math.round(v*100)+'%':v.toFixed(step<0.1?2:1));}
  const ticks=[...new Set(xs)].sort((a,b)=>a-b);
  const every=Math.ceil(ticks.length/14);
  ticks.forEach((t,i)=>{if(i%every===0||i===ticks.length-1)add('text',{x:x(t),y:H-B+16,'text-anchor':'middle','font-size':11,fill:C.axis},t);});
  add('text',{x:L,y:H-4,'text-anchor':'start','font-size':10.5,fill:C.axis},xLabel+' →');
  // 조정 시점: 옅은 세로선과 축 아래 작은 번호(가까우면 옆으로 비켜 놓는다)
  let lastTag=-1e9;
  markers.forEach(m=>{const mx=x(m.x);add('line',{x1:mx,x2:mx,y1:T+18,y2:H-B,stroke:'#d5ddd8','stroke-width':1});
    const tx=Math.max(mx,lastTag+15);lastTag=tx;
    const g=add('g',{});add('circle',{cx:tx,cy:H-B+28,r:6.5,fill:m.color},null,g);
    add('text',{x:tx,y:H-B+31.5,'text-anchor':'middle','font-size':9.5,'font-weight':700,fill:'#fff'},m.tag,g);add('title',{},m.label,g);});
  for(const s of series)if(s.range?.length){const r=[...s.range].sort((a,b)=>a[0]-b[0]);
    add('polygon',{points:[...r.map(p=>x(p[0])+','+y(p[2])),...r.reverse().map(p=>x(p[0])+','+y(p[1]))].join(' '),fill:s.color,'fill-opacity':0.1,stroke:'none'});}
  for(const s of series){
    if(!s.points.length)continue;
    const pts=[...s.points].sort((a,b)=>a[0]-b[0]);
    add('polyline',{points:pts.map(p=>x(p[0])+','+y(p[1])).join(' '),fill:'none',stroke:s.color,'stroke-width':s.width??2.4,'stroke-dasharray':s.dash??'','stroke-linejoin':'round','stroke-linecap':'round'});
    if(s.r!==0)for(const p of pts)add('circle',{cx:x(p[0]),cy:y(p[1]),r:s.r??3,fill:'#fff',stroke:s.color,'stroke-width':1.8});
    if(s.values){const p=pts.at(-1);
      add('text',{x:x(p[0])+9,y:y(p[1])+4,'text-anchor':'start','font-size':12,'font-weight':700,fill:s.color,stroke:'#fff','stroke-width':4,'paint-order':'stroke'},unit==='%'?pct(p[1]):p[1].toFixed(2)+'초');}
  }
  const guide=add('line',{x1:0,x2:0,y1:T,y2:H-B,stroke:'#7f948a','stroke-width':1,visibility:'hidden'});
  const tip=node('div','');tip.className='chart-tip';tip.hidden=true;
  const fmt=v=>unit==='%'?pct(v):v.toFixed(2)+(unit==='s'?'초':'');
  const show=evt=>{const box=svg.getBoundingClientRect();const px=(evt.clientX-box.left)*W/box.width;
    const near=ticks.reduce((a,t)=>Math.abs(x(t)-px)<Math.abs(x(a)-px)?t:a,ticks[0]);
    guide.setAttribute('x1',x(near));guide.setAttribute('x2',x(near));guide.setAttribute('visibility','visible');
    const lines=tooltip?tooltip(near):series.map(s=>{const p=s.points.find(q=>q[0]===near);return p?s.name+': '+fmt(p[1]):null;}).filter(Boolean);
    tip.replaceChildren(...lines.map((l,i)=>i===0&&tooltip?node('strong',l):node('div',l)));tip.hidden=false;
    const left=(x(near)/W)*box.width;tip.style.left=(left>box.width-260?left-252:left+14)+'px';tip.style.top='6px';};
  add('rect',{x:L,y:T,width:W-L-R,height:H-T-B,fill:'transparent'}).addEventListener('mousemove',show);
  svg.addEventListener('mouseleave',()=>{tip.hidden=true;guide.setAttribute('visibility','hidden');});
  const legend=node('div','');legend.className='curve-legend';
  for(const s of series){const i=node('span',s.name);i.style.setProperty('--c',s.color);if(s.dash)i.classList.add('dashed');legend.append(i);
    if(s.range?.length){const r=node('span',s.rangeName??'범위');r.style.setProperty('--c',s.color);r.classList.add('area');legend.append(r);}}
  const wrap=node('div','');wrap.className='chart-wrap';wrap.append(svg,tip);
  target.replaceChildren(wrap,legend);
}
function niceStep(raw){const p=10**Math.floor(Math.log10(raw||1));return [1,2,2.5,5,10].map(m=>m*p).find(v=>v>=raw)??10*p;}
function wilson(p,n,z=1.96){if(!n)return [0,1];const d=1+z*z/n,c=(p+z*z/(2*n))/d,h=z*Math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d;return [Math.max(0,c-h),Math.min(1,c+h)];}
const pct=v=>(v*100).toFixed(1)+'%';
const EVENT_COLORS={'시험':'#8a77b0','응대':'#5f7468'};
const CORE_EXCLUDED=['외국어 손님','범위 밖'];
function movingAverage(points,k=3){return points.map((p,i)=>{const w=points.slice(Math.max(0,i-k+1),i+1);return [p[0],w.reduce((a,q)=>a+q[1],0)/w.length];}).slice(k-1);}
function coreCells(topics){
  const cells={};
  for(const [name,v] of Object.entries(topics??{})){if(CORE_EXCLUDED.includes(name))continue;
    for(const c of v){const e=(cells[c.end]??=[0,0]);e[0]+=Math.round(c.passed*c.count);e[1]+=c.count;}}
  return cells;
}
// 보이는 선(과 띠)에 맞춰 세로축을 정한다. 퍼센트는 5%p 단위로 내림한다.
function yFloor(series,unit){const v=series.flatMap(s=>[...s.points.map(p=>p[1]),...(s.range??[]).map(r=>r[1])]);const lo=Math.min(...v);
  return unit==='%'?Math.max(0,Math.floor((lo-0.03)*20)/20):Math.max(0,Math.floor((lo-0.1)*10)/10);}
// 세 그래프가 같은 조정 표시·구간을 쓰도록 묶음 기록에서 한 번 계산한다.
function curveContext(b){
  const events=b.events??[];
  const markers=events.map((e,i)=>({x:e.at-1,tag:String(i+1),label:(i+1)+'. '+e.at+'번부터 · '+e.label,color:EVENT_COLORS[e.kind]??'#5f7468'}));
  const tests=events.filter(e=>e.kind==='시험');
  const bands=tests.length?[{from:0,to:tests[0].at-1,label:'일반 랜덤 질문'},
    {from:tests[0].at-1,to:b.total,label:'유형 균형 시험',color:C.phase}]:[];
  const phase=end=>{const start=end-b.size+1;return tests.length&&start>=tests[0].at?'유형 균형 시험':tests.length&&end>=tests[0].at?'구성 전환 묶음':'일반 랜덤 질문';};
  const applied=end=>markers.filter(m=>m.x<end).map(m=>m.tag);
  return {events,markers,bands,phase,applied};
}
function renderBatchCurve(b,ctx){
  const n=b.size,detail=curveDetail.batches;
  const raw=b.batches.map(x=>[x.end,x.passed]);
  const ma=movingAverage(raw), cells=coreCells(b.topics);
  const core=Object.entries(cells).filter(([,c])=>c[1]>=30).map(([end,c])=>[Number(end),c[0]/c[1]]);
  const series=[
    {name:'묶음별 통과율',color:C.main,points:raw,values:true,...(detail?{range:raw.map(([e,p])=>[e,...wilson(p,n)]),rangeName:'95% 구간'}:{})},
    {name:'3묶음 평균',color:C.avg,dash:'5 4',width:2,r:0,points:ma},
    ...(detail?[{name:'7유형 (외국어·범위 밖 제외)',color:C.accent,dash:'2 4',width:2,r:0,points:core}]:[]),
  ];
  lineChart(el('curve-batches'),series,{max:1,min:yFloor(series,'%'),unit:'%',xLabel:'처음 평가한 질문 수',width:760,height:300,markers:ctx.markers,bands:ctx.bands,
    tooltip:end=>{const x=b.batches.find(q=>q.end===end);const [l,h]=wilson(x.passed,n);const m=ma.find(q=>q[0]===end),c=cells[end];
      return [(end-n+1)+'~'+end+'번 · '+ctx.phase(end),'통과 '+Math.round(x.passed*n)+'/'+n+' = '+pct(x.passed),'95% 구간 '+pct(l)+' ~ '+pct(h),
        m?'3묶음 평균 '+pct(m[1]):'',c?'7유형 '+c[0]+'/'+c[1]+' = '+pct(c[0]/c[1]):'',
        ctx.applied(end).length?'적용된 조정 '+ctx.applied(end).join('·'):'조정 전'].filter(Boolean);}});
  const list=node('ol','');
  ctx.events.forEach((e,i)=>{const li=node('li','');const tag=node('span',String(i+1));tag.className='event-tag';tag.style.background=EVENT_COLORS[e.kind]??'#5f7468';
    li.append(tag,node('span',e.at+'번부터'),node('em',e.kind==='시험'?'시험 구성':'응대·RAG'),node('span',e.label));list.append(li);});
  const form=node('form','');form.className='event-form';
  const input=document.createElement('input');input.placeholder='새 조정 내용 (예: 결제 안내 평가 기준 보완)';input.maxLength=200;input.setAttribute('aria-label','조정 내용');
  const kind=document.createElement('select');kind.setAttribute('aria-label','조정 종류');for(const [v,t] of [['응대','응대·RAG 수정'],['시험','시험 구성 변경']]){const o=node('option',t);o.value=v;kind.append(o);}
  const add=node('button','기록 추가');add.type='submit';add.className='button';
  form.append(input,kind,add);
  form.onsubmit=e=>{e.preventDefault();if(!input.value.trim())return;
    api('/api/curve/events',{label:input.value,kind:kind.value}).then(()=>{el('notice').textContent='조정 기록을 추가했습니다. 다음에 처음 평가하는 질문부터 적용됩니다.';loadCurve();}).catch(err=>el('notice').textContent=err.message);};
  el('curve-events').replaceChildren(list,node('p','학습 제외는 자동으로 기록됩니다. 다른 조정은 아래에 적으면 다음 질문 번호부터 표시됩니다.'),form);
  el('curve-events-count').textContent=ctx.events.length;
}
function renderSpeedCurve(b,ctx){
  const detail=curveDetail.speed;
  const rows=b.batches.filter(x=>x.median_ms!=null);
  const med=rows.map(x=>[x.end,x.median_ms/1000]);
  const series=[
    {name:'응답 시간 중앙값',color:C.main,points:med,values:true,...(detail?{range:rows.filter(x=>x.p25_ms!=null).map(x=>[x.end,x.p25_ms/1000,x.p75_ms/1000]),rangeName:'사분위 범위 (25~75%)'}:{})},
    {name:'3묶음 평균',color:C.avg,dash:'5 4',width:2,r:0,points:movingAverage(med)},
  ];
  const hi=Math.max(...series.flatMap(s=>[...s.points.map(p=>p[1]),...(s.range??[]).map(r=>r[2])]));
  lineChart(el('curve-speed'),series,{unit:'s',min:yFloor(series,'s'),max:Math.ceil((hi+0.15)*10)/10,xLabel:'처음 평가한 질문 수',width:760,height:260,markers:ctx.markers,bands:ctx.bands,
    tooltip:end=>{const x=rows.find(q=>q.end===end);if(!x)return [end+'번'];
      return [(end-b.size+1)+'~'+end+'번 · '+ctx.phase(end),'중앙값 '+(x.median_ms/1000).toFixed(2)+'초',
        x.p25_ms!=null?'사분위 '+(x.p25_ms/1000).toFixed(2)+' ~ '+(x.p75_ms/1000).toFixed(2)+'초':'',x.p95_ms!=null?'p95 '+(x.p95_ms/1000).toFixed(2)+'초':'',
        x.count?'측정 '+x.count+'건':''].filter(Boolean);}});
}
function retrievalRows(data){const rows=(data?.table??[]).filter(r=>r.approved>0);return {dense:rows.filter(r=>r.retrieval==='벡터+문자'),lexical:rows.filter(r=>r.retrieval==='문자만')};}
function renderRetrievalCurve(data){
  const meta=data?.meta??{},n=meta.test_per_seed||0,detail=curveDetail.retrieval;
  const {dense,lexical}=retrievalRows(data);
  const ci=r=>r.hit_at_3_ci??wilson(r.hit_at_3,n);
  const series=[
    {name:'Hit@3',color:C.main,points:dense.map(r=>[r.approved,r.hit_at_3]),values:true,...(detail&&n?{range:dense.map(r=>[r.approved,...ci(r)]),rangeName:'95% 구간'}:{})},
    ...(detail?[
      {name:'Hit@1',color:C.soft,dash:'2 4',width:2,r:0,points:dense.filter(r=>r.hit_at_1!=null).map(r=>[r.approved,r.hit_at_1])},
      {name:'MRR',color:C.accent,width:2,r:0,points:dense.map(r=>[r.approved,r.mrr])},
      {name:'문자 검색만 (비교)',color:C.avg,dash:'5 4',width:2,r:0,points:lexical.map(r=>[r.approved,r.hit_at_3])}]:[]),
  ];
  lineChart(el('curve-accuracy'),series,{max:1,min:yFloor(series,'%'),unit:'%',width:760,height:260,xLabel:'참고 승인 사례 수 (무작위 순서 모의 실험)',
    tooltip:size=>{const d=dense.find(r=>r.approved===size),l=lexical.find(r=>r.approved===size);if(!d)return [size+'건'];const [a,c]=ci(d);
      return ['참고 사례 '+size+'건','Hit@3 '+pct(d.hit_at_3)+' (95% '+pct(a)+' ~ '+pct(c)+')',d.hit_at_3_seed_range?'시드별 '+pct(d.hit_at_3_seed_range[0])+' ~ '+pct(d.hit_at_3_seed_range[1]):'',
        d.hit_at_2!=null?'Hit@2 '+pct(d.hit_at_2):'',d.hit_at_1!=null?'Hit@1 '+pct(d.hit_at_1):'','MRR '+d.mrr.toFixed(3),
        l?'문자 검색만 Hit@3 '+pct(l.hit_at_3):''].filter(Boolean);}});
  el('curve-retrieval-note').textContent=n?('평가 질문 '+n+'건 × 시드 '+meta.seeds+'회 평균. 의도 라벨이 있는 승인 사례 '+meta.labeled+'건 중 20%를 질문으로 떼어 두고 나머지를 무작위 순서로 쌓아 봅니다. 운영처럼 상위 3건만 고릅니다.'+(dense.some(r=>r.hit_at_1!=null)?'':' Hit@1과 의도별 표는 "검색 품질 다시 계산" 뒤에 나옵니다.')):'';
  const last=dense.at(-1);
  if(last?.intents){const t=node('table','');t.className='comparison-table';
    const h=t.createTHead().insertRow();for(const v of ['의도','Hit@3','95% 구간','평가 수'])h.append(node('th',v));
    for(const [name,v] of Object.entries(last.intents).sort((a,b)=>a[1].hit_at_3-b[1].hit_at_3)){const [a,c]=wilson(v.hit_at_3,v.count);const r=t.createTBody().insertRow();
      for(const cell of [name,pct(v.hit_at_3),pct(a)+' ~ '+pct(c),v.count])r.append(node('td',String(cell)));}
    el('curve-retrieval-intents').replaceChildren(t);el('curve-intents-box').hidden=false;
  }else{el('curve-retrieval-intents').replaceChildren();el('curve-intents-box').hidden=true;}
}
// 상단 핵심 숫자 3개: 최근 값과 직전 대비 변화
function renderKpis(b,data){
  const card=(label,value,delta,good,sub)=>{const d=node('div','');d.className='kpi';d.append(node('span',label));const v=node('strong',value);d.append(v);
    if(delta){const t=node('em',delta);t.className=good==null?'':good?'up':'down';d.append(t);}if(sub)d.append(node('small',sub));return d;};
  const cards=[];
  const bs=b?.batches??[],last=bs.at(-1),prev=bs.at(-2);
  if(last){const diff=prev?(last.passed-prev.passed)*100:null,recent=bs.slice(-3),mean=recent.reduce((a,x)=>a+x.passed,0)/recent.length;
    cards.push(card('최근 묶음 통과율',pct(last.passed),diff!=null?(diff>=0?'▲ ':'▼ ')+Math.abs(diff).toFixed(1)+'%p 직전 대비':'',diff==null?null:diff>=0,
      (last.end-b.size+1)+'~'+last.end+'번 · 최근 3묶음 평균 '+pct(mean)));
    if(last.median_ms!=null){const d=prev?.median_ms!=null?(last.median_ms-prev.median_ms)/1000:null;
      cards.push(card('응답 시간 중앙값',(last.median_ms/1000).toFixed(2)+'초',d!=null?(d<=0?'▼ ':'▲ ')+Math.abs(d).toFixed(2)+'초 직전 대비':'',d==null?null:d<=0,last.p25_ms!=null?'절반이 '+(last.p25_ms/1000).toFixed(1)+'~'+(last.p75_ms/1000).toFixed(1)+'초 안':''));}}
  const {dense}=retrievalRows(data);const r=dense.at(-1),rp=dense.at(-2);
  if(r){const d=rp?(r.hit_at_3-rp.hit_at_3)*100:null;
    cards.push(card('검색 Hit@3',pct(r.hit_at_3),d!=null?(d>=0?'▲ ':'▼ ')+Math.abs(d).toFixed(1)+'%p 사례 '+rp.approved+'건 대비':'',d==null?null:d>=0,'참고 사례 '+r.approved+'건 · MRR '+r.mrr.toFixed(3)));}
  el('curve-kpis').replaceChildren(...cards);
}
let curveCache={b:null,ctx:null};
function bindDetailToggles(){
  for(const box of document.querySelectorAll('[data-detail]'))box.onchange=()=>{curveDetail[box.dataset.detail]=box.checked;
    if(curveCache.b){renderBatchCurve(curveCache.b,curveCache.ctx);renderSpeedCurve(curveCache.b,curveCache.ctx);}renderRetrievalCurve(retrievalCache);};
}
bindDetailToggles();
let retrievalCache=null;
async function loadCurve(recompute=false){
  try{
    const c=await api('/api/curve');
    const b=await api('/api/curve/batches').catch(()=>null);
    if(b){
      const ctx=curveContext(b);curveCache={b,ctx};
      renderBatchCurve(b,ctx);
      renderSpeedCurve(b,ctx);
      const last=b.batches.slice(-2);
      const topics=Object.entries(b.topics??{});
      if(topics.length){
        const ends=[...new Set(topics.flatMap(([,v])=>v.map(x=>x.end)))].sort((x,y)=>x-y);
        const t=node('table','');t.className='comparison-table';
        const h=t.createTHead().insertRow();for(const v of ['유형',...ends.map(e=>'~'+e+'건')])h.append(node('th',v));
        for(const [name,v] of topics){const r=t.createTBody().insertRow();r.append(node('td',name));
          for(const e of ends){const c=v.find(x=>x.end===e);r.append(node('td',c?Math.round(c.passed*100)+'% ('+c.count+')':'—'));}}
        el('curve-topics').replaceChildren(node('p','유형별 첫 판정 통과율 (괄호는 질문 수)'),t);
      }
      const recent=b.batches.slice(-3),mean=recent.reduce((a,x)=>a+x.passed,0)/Math.max(1,recent.length);
      el('curve-batches-note').textContent='처음 평가한 질문 '+b.total+'건 기준(재시도 제외). 묶음마다 문제를 새로 만들어 한 묶음 값은 ±4%p 안팎으로 흔들리니 3묶음 평균을 함께 보세요.';
    }
    if(recompute||!retrievalCache)retrievalCache=await (recompute?api('/api/curve/retrieval',{}):api('/api/curve/retrieval')).catch(e=>({error:e.message}));
    const done=c.points.filter(p=>p.status==='완료'&&p.summary?.completed);
    el('curve-status').textContent='승인 사례 '+c.approved+'건 · 통과율과 응답 시간은 자동 실행 100건마다 갱신'+(c.running?' · '+c.running:'')+(c.error?' · '+c.error:'')+(retrievalCache?.error?' · 검색 품질: '+retrievalCache.error:retrievalCache?.computed_at?' · 검색 품질은 승인 '+retrievalCache.approved_at_compute+'건 시점 저장값':'');
    renderRetrievalCurve(retrievalCache);
    renderKpis(b,retrievalCache);
    if(c.running&&!el('curve-panel').hidden)setTimeout(()=>loadCurve(),5000);
  }catch(e){el('curve-status').textContent=e.message;}
}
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
