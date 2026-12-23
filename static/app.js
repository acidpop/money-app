'use strict';
const $=s=>document.querySelector(s);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let csrf='',user=null,categories=[],flows=[],view='dashboard',page=1,txMap=new Map(),inboxMap=new Map();
const titles={dashboard:'대시보드',transactions:'거래 내역',calendar:'소비 달력',analysis:'소비 분석',inbox:'알림 수신함',settings:'설정'};
function toast(message){const pkErr=document.querySelector('dialog[open] .pk-error');if(pkErr){pkErr.textContent=message;return;}const el=document.createElement('div');el.textContent=message;$('#toast').append(el);setTimeout(()=>el.remove(),5500)}
async function api(path,method='GET',data){const r=await fetch(path,{method,headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:data===undefined?undefined:JSON.stringify(data)});let b;try{b=await r.json()}catch{throw Error('서버 응답을 확인할 수 없습니다.')}if(!r.ok){if(r.status===401&&user){await sessionLoad()}throw Error(b.error||'처리에 실패했습니다.')}return b}
async function safe(fn){try{await fn()}catch(e){toast(e.message)}}
function dateString(d){return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`}
function setRange(mode){const d=new Date(),start=new Date(d),end=new Date(d);if(mode==='month'){start.setDate(1);end.setMonth(end.getMonth()+1,0)}if(mode==='week'){start.setDate(d.getDate()-(d.getDay()+6)%7);end.setDate(start.getDate()+6)}if(mode==='year'){start.setMonth(0,1);end.setMonth(11,31)}$('#startDate').value=dateString(start);$('#endDate').value=dateString(end);document.querySelectorAll('[data-range]').forEach(b=>b.classList.toggle('selected',b.dataset.range===mode))}
function params(extra={}){return new URLSearchParams({start:$('#startDate').value,end:$('#endDate').value,currency:$('#currency').value,...extra}).toString()}
function money(value,currency=$('#currency').value){return new Intl.NumberFormat('ko-KR',{maximumFractionDigits:6}).format(Number(value||0))+(currency==='KRW'?'원':` ${currency}`)}
function options(items,current){return items.map(x=>`<option ${x===current?'selected':''}>${esc(x)}</option>`).join('')}
function empty(message='아직 기록이 없어요',detail='알림 자동화를 연결하거나 첫 거래를 직접 기록해보세요.'){return `<div class="empty"><strong>${message}</strong>${detail}</div>`}
function panel(title,html){return `<div class="panel"><h3>${title}</h3>${html}</div>`}
function ranks(values){const rows=Object.entries(values).filter(([,v])=>Number(v)!==0).sort((a,b)=>Number(b[1])-Number(a[1]));const max=Math.max(...rows.map(([,v])=>Math.abs(Number(v))),1);return rows.length?rows.slice(0,10).map(([k,v])=>`<div class="rank"><div class="rank-top"><span>${esc(k)}</span><b>${money(v)}</b></div><div class="track"><div style="width:${Math.abs(Number(v))/max*100}%"></div></div></div>`).join(''):empty('집계할 지출이 없어요','선택한 기간과 통화를 확인하세요.')}
function bars(days){const entries=Object.entries(days).sort().filter(([,v])=>Number(v)!==0);const max=Math.max(...entries.map(([,v])=>Math.abs(Number(v))),1);return entries.length?`<div class="chart">${entries.map(([d,v])=>`<div class="bar-col" title="${esc(d)} ${esc(money(v))}"><div class="bar" style="height:${Math.max(2,Math.abs(Number(v))/max*150)}px;${Number(v)<0?'background:var(--blue)':''}"></div><small>${esc(d.slice(5))}</small></div>`).join('')}</div>`:empty('소비 흐름을 기다리고 있어요','거래가 쌓이면 날짜별 순지출이 표시됩니다.')}
function table( rows ) {
    rows.forEach(r=>txMap.set(r.id,r));return rows.length?`<div class="table-wrap">
<table class="custom-table" data-label="거래 내역"><thead><tr><th>일시</th><th>거래처</th><th>분류</th><th>구분</th><th class="amount">금액</th></tr></thead><tbody>${rows.map(r=>`<tr data-tx="${r.id}" tabindex="0"><td>${esc(r.occurred.slice(5,10))}<small>${esc(r.occurred.slice(11,16))}</small></td><td>${esc(r.merchant)}<small>${esc(r.data?.card_company||r.data?.bank_name||r.data?.payment_provider||r.data?.payment_method)}</small></td><td><span class="badge ${r.review?'warn':''}">${categoryUI.label(r.category)}</span></td><td>${esc(r.flow)}${r.review?'<small>확인 필요</small>':''}${r.matched_id?'<small>승인·취소 연결</small>':''}</td><td class="amount ${['수입','환불'].includes(r.flow)?'income':''}">${money(r.amount,r.currency)}${usdHint(r)}</td></tr>`).join('')}</tbody></table></div>`:empty()}
async function sessionLoad(){
    const info=await loadMoneySession();
    moneyAppearance.load(user?.username);
    return info;
}
async function loadMoneySession(){const s=await api('/api/session');csrf=s.csrf;user=s.user;categories=s.categories;categoryUI.init(s.category_styles);flows=s.flows;$('#auth').hidden=!!user;$('#app').hidden=!user;if(!user){releaseMonth();++renderTicket;const el=document.getElementById('content');el.replaceChildren();delete el.dataset.screen;el.inert=false;el.removeAttribute('aria-busy');el.closest('main').removeAttribute('data-pending');}if(user)$('#userName').textContent=user.username+' 님';return s}
let renderTicket = 0;
async function render(){
    if (!user) return;
    selectCalendarMode(view);
    const ticket = ++renderTicket;
    const owner = user;
    const selected = view;
    const currentPage = page;
    const area = document.getElementById('content');
    const scroll = area.parentElement;
    const main = area.closest('main');
    const current = () => ticket === renderTicket && owner === user;
    const requestData = async (...args) => {
        const result = await api(...args);
        if (!current()) throw new Error('stale');
        return result;
    };
    document.querySelectorAll('[data-view]').forEach(b=>b.classList.toggle('active',b.dataset.view===selected));
    main.setAttribute('data-pending','');
    area.setAttribute('aria-busy','true');
    area.inert = true;
    try {
        await renderBody(selected,currentPage,requestData);
    } catch (err) {
        if (!current()) return;
        area.replaceChildren();
        const msg = document.createElement('div');
        msg.className = 'empty';
        msg.textContent = err.message || '화면을 불러오지 못했습니다.';
        area.append(msg);
    } finally {
        if (ticket === renderTicket) {
            if(selected!=='calendar') releaseMonth();
            main.removeAttribute('data-pending');
            area.removeAttribute('aria-busy');
            area.inert = false;
            if (current()) {
                const changed = area.dataset.screen !== selected;
                document.getElementById('viewTitle').textContent = titles[selected];
                document.getElementById('rangeBar').hidden = ['inbox','settings'].includes(selected);
                area.dataset.screen = selected;
                if (changed || selected === 'transactions') {
                    scroll.scrollTop = 0;
                    if (window.scrollY) window.scrollTo(0,0);
                }
            }
        }
    }
}
async function renderBody(view,page,api){

 if(view==='calendar') return showCalendar(api);
 if(['dashboard','analysis'].includes(view)){const s=await api('/api/summary?'+params());const c=$('#currency').value;const t=s.totals[c]||{};
 if(view==='dashboard'){const tx=await api('/api/transactions?'+params());const budget=await api('/api/budget?month='+$('#startDate').value.slice(0,7));$('#content').innerHTML=`<div class="cards"><div class="card feature"><span class="label">선택 기간 순지출</span><strong>${money(t.expense)}</strong><small>${fxNote(s)||'지출에서 환불을 반영한 금액'}</small></div><div class="card"><span class="label">수입</span><strong>${money(t.income)}</strong><small>확정된 수입 기준</small></div><div class="card"><span class="label">수입 − 순지출</span><strong>${money(Number(t.income||0)-Number(t.expense||0))}</strong><small>현재 자산 잔액과 다를 수 있어요</small></div><div class="card"><span class="label">확인할 거래</span><strong>${s.review}<small> 건</small></strong><small>총 ${s.count}건 중 분류·내용 확인</small></div></div><div class="two"><div>${panel('날짜별 소비 흐름',bars(s.days))}</div><div>${panel('어디에 사용했을까요?',ranks(s.categories))}</div></div><div class="panel"><div class="panel-head"><h3>최근 거래</h3><button data-go="transactions" class="link">전체 내역</button></div>${table(tx.items.slice(0,6))}</div><div class="note">${$('#startDate').value.slice(0,7)} 월 예산 ${budget.amount?money(budget.amount,'KRW'):'미설정'} · 원화 순지출에 USD 예상 환산액을 포함합니다. 다른 외화는 별도 집계합니다. 미확정·이체·카드대금정산은 수입·지출 합계에서 제외됩니다.</div>`;}
 if(view==='analysis'){$('#content').innerHTML=`${fxNote(s)?'<p class="note">'+fxNote(s)+'</p>':''}<div class="two equal">${panel('카테고리별 순지출',ranks(s.categories))}${panel('거래처별 순지출',ranks(s.merchants))}${panel('카드·결제수단별',ranks(s.cards))}${panel('요일별 소비',ranks(Object.fromEntries(Object.entries(s.weekdays).map(([k,v])=>[['월','화','수','목','금','토','일'][k]+'요일',v]))))}${panel('월별 순지출',ranks(s.months))}${panel('날짜별 추이',bars(s.days))}</div><p class="muted">선택 통화 ${esc(c)} 기준 · 환불은 환불 발생일에 차감합니다.</p>`;}
 }
 if(view==='transactions'){const q=sessionStorage.getItem('txQuery')||'',cat=sessionStorage.getItem('txCategory')||'',review=sessionStorage.getItem('txReview')||'';const tx=await api('/api/transactions?'+params({page,q,category:cat,review}));$('#content').innerHTML=`<div class="panel"><div class="toolbar"><input id="query" placeholder="거래처 또는 메모 검색" value="${esc(q)}"><select id="filterCategory"><option value="">모든 분류</option>${options(categories,cat)}</select><label class="check"><input id="filterReview" type="checkbox" ${review==='1'?'checked':''}>확인 필요</label><button id="searchButton" class="soft">검색</button><button id="exportButton" class="soft">CSV 내보내기</button></div>${table(tx.items)}<div class="pagination"><button id="prevPage" ${page<=1?'disabled':''}><i class="ledger-icon ri-arrow-left-s-line" aria-hidden="true"></i> 이전</button><span>${page} / ${Math.max(1,Math.ceil(tx.total/50))} · ${tx.total}건</span><button id="nextPage" ${page*50>=tx.total?'disabled':''}>다음 <i class="ledger-icon ri-arrow-right-s-line" aria-hidden="true"></i></button></div></div>`;}
 if(view==='inbox'){const rows=await api('/api/notifications');inboxMap=new Map(rows.map(r=>[r.id,r]));const status={processing:'분석 중',saved:'등록 완료',review:'확인 필요',invalid:'분석 오류',ignored:'등록 제외',deleted:'거래 삭제됨'};$('#content').innerHTML=panel('최근 수신 알림 · 최대 100건',rows.length?`<div class="table-wrap"><table><thead><tr><th>수신 시각</th><th>내용</th><th>상태</th></tr></thead><tbody>${rows.map(r=>`<tr data-notification="${r.id}"><td>${esc(r.received.slice(5,16).replace('T',' '))}</td><td>${esc(r.raw ? r.raw.slice(0,75) : 'AI 분석 결과 직접 수신')}</td><td><span class="badge ${['invalid','review'].includes(r.status)?'warn':''}">${status[r.status]}</span></td></tr>`).join('')}</tbody></table></div>`:empty('도착한 알림이 없어요','설정에서 수집 토큰을 발급하고 아이폰 자동화를 연결하세요.'));}
 if(view==='settings'){const [tokens,rules,aiPrefs,keyPrefs]=await Promise.all([api('/api/tokens'),api('/api/rules'),api('/api/ledger-ai'),api('/api/passkeys')]);$('#content').innerHTML=`<div class="settings-grid">${moneyAppearance.settings()}${categoryUI.panelHtml()}${ledgerAI.panelHtml(aiPrefs)}${keyPanel(keyPrefs)}${panel('계정',`<p>${esc(user.username)} 님의 개인 가계부입니다.</p><button id="passwordButton" class="soft">비밀번호 변경</button> <button id="mobileTheme" class="soft">테마 변경</button> <button id="mobileLogout" class="link">로그아웃</button>${user.admin?'<p><button id="userButton" class="soft">사용자 추가</button></p>':''}`)}${panel('로그인 OTP',`<p>현재 ${user.otp_enabled?'사용 중':'사용 안 함'} · 인증 앱으로 로그인 인증번호를 확인합니다.</p><button id="otpButton" class="soft">${user.otp_enabled?'OTP 해제':'OTP 설정'}</button>`)}${panel('Pushover 비밀번호 복구',`<p>${user.push_verified?'연결 확인 완료':'연결이 필요합니다.'} · 인증번호를 받아 비밀번호를 재설정할 수 있어요.</p><button id="pushButton" class="soft">연결 및 인증</button>`)}${panel('월 예산',`<form id="budgetForm"><label>월<input name="month" type="month" value="${dateString(new Date()).slice(0,7)}" required></label><label>예산 금액 · KRW<input name="amount" type="number" min="1" required inputmode="numeric" max="1000000000000000" aria-describedby="budgetKorean"><span id="budgetKorean" aria-live="polite" aria-atomic="true" style="min-height:1.6em;color:var(--accent);font-size:14px;font-weight:600;overflow-wrap:anywhere"></span></label><button class="soft">예산 저장</button></form>`)}${panel('자동화 수집 토큰',`<p>토큰은 발급할 때 한 번만 표시됩니다. 알림 등록에만 사용할 수 있습니다.</p><button id="tokenButton" class="soft">토큰 발급</button>${tokens.map(t=>`<div class="rank"><span>${esc(t.label)}</span> <small>${t.revoked?'폐기됨':'사용 가능'}</small>${t.revoked?'':`<button class="link" data-revoke="${t.id}">폐기</button>`}<small class="muted">${esc(t.last_used?'최근 사용 '+t.last_used.slice(0,16):'아직 사용하지 않음')}</small></div>`).join('')}`)}${panel('나의 분류 규칙',`<p>거래 상세에서 규칙 저장을 선택하면 이후 같은 거래처에 적용됩니다.</p>${rules.length?rules.map(r=>`<div>${esc(r.merchant)} <i class="ledger-icon ri-arrow-right-line" aria-hidden="true"></i> ${categoryUI.label(r.category)} · ${esc(r.flow)} <button class="link" data-rule="${r.id}">삭제</button></div>`).join(''):empty('등록된 규칙이 없어요','')}`)}</div>${ledgerAI.guide()}`;}}
function modal(title,html){$('#modalTitle').textContent=title;$('#modalBody').innerHTML=html;$('#modal').showModal()}
function authFields(){return '<label>현재 비밀번호<input name="password" type="password" autocomplete="current-password" required></label>'+(user?.otp_enabled?'<label>OTP 인증번호<input name="otp" inputmode="numeric" maxlength="6" required></label>':'')}
function formModal(title,fields,onSubmit,button='저장'){modal(title,`<form id="modalForm">${fields}<div class="actions"><button type="submit" class="primary">${button}</button></div></form>`);$('#modalForm').onsubmit=e=>{e.preventDefault();const b=Object.fromEntries(new FormData(e.target));const btn=e.target.querySelector('button[type=submit]')||e.target.querySelector('.actions button');btn.disabled=true;safe(async()=>{await onSubmit(b)}).finally(()=>{btn.disabled=false})}}
function txDetail(id){const r=txMap.get(id);formModal('거래 상세',`<p><b>${esc(r.merchant)}</b> · ${money(r.amount,r.currency)}${usdHint(r,true)}</p><button type="button" class="danger" data-delete-tx="${id}">거래 삭제</button><p class="muted">${esc(r.occurred.replace('T',' '))}<br>${esc(r.time_basis)}${r.matched_id?' · 연결 거래 #'+r.matched_id:''}</p><div class="form-grid"><label>분류<select name="category">${options(categories,r.category)}</select></label><label>수입·지출 구분<select name="flow">${options(flows,r.flow)}</select></label></div><label>메모<textarea name="note">${esc(r.note)}</textarea></label><label class="check"><input type="checkbox" name="save_rule">같은 거래처에 이 분류와 구분을 앞으로 적용</label><p class="note">AI 분류 · ${esc(r.data?.category||'없음')}<br>${esc(r.data?.category_reason||'거래 목적 확인 필요')}</p><details><summary>원래 분석 결과</summary><pre>${esc(JSON.stringify(r.data,null,2))}</pre></details>`,async b=>{b.save_rule=!!b.save_rule;await api('/api/transactions/'+id,'PATCH',b);$('#modal').close();toast('변경했습니다.');await render()})}
function deleteTransaction(id){const r=txMap.get(id);if(!r)return;
modal('거래를 삭제할까요?',`<p><b>${esc(r.merchant)}</b> · ${money(r.amount,r.currency)}</p><p>삭제하면 거래 내역과 통계에서 제거되며 복구할 수 없습니다.</p>${r.matched_id?'<p class="note">연결된 승인·취소 거래는 남고 연결만 해제됩니다. 남은 거래도 확인해주세요.</p>':''}<p class="muted">수신 알림은 삭제 이력과 중복 방지를 위해 보관합니다. 저장한 분류 규칙은 유지됩니다.</p><div class="actions"><button type="button" id="cancelDelete">취소</button><button type="button" class="danger" id="confirmDelete">삭제</button></div>`);
$('#cancelDelete').onclick=()=>txDetail(id);
$('#confirmDelete').onclick=()=>safe(async()=>{const btn=$('#confirmDelete');btn.disabled=true;try{await api('/api/transactions/'+id,'DELETE',{});txMap.delete(id);$('#modal').close();page=1;toast('거래를 삭제했습니다.');await render()}finally{btn.disabled=false}});
}
function addTransaction(){const d=new Date();const local=dateString(d)+'T'+String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0');formModal('직접 기록',`<label>거래처<input name="merchant" required></label><div class="form-grid"><label>금액<input name="amount" type="number" min="0.000001" step="any" required></label><label>통화<select name="currency">${options(['KRW','USD','JPY','EUR'],'KRW')}</select></label><label>구분<select name="flow">${options(flows,'지출')}</select></label><label>분류<select name="category">${options(categories,'식비')}</select></label></div><label>거래 일시 · 한국 시간<input name="occurred" type="datetime-local" value="${local}" required></label>`,async b=>{b.occurred+=':00+09:00';await api('/api/transactions','POST',b);$('#modal').close();toast('기록했습니다.');await render()})}
function resetPassword(){formModal('비밀번호 찾기','<p class="muted">등록된 Pushover로 인증번호를 보냅니다. 재설정하면 패스키와 자동화 토큰이 해제됩니다.</p><label>아이디<input name="username" required></label>',async b=>{const r=await api('/api/recovery/request','POST',b);toast(r.message);formModal('인증번호 확인','<label>인증번호<input name="code" inputmode="numeric" maxlength="6" required></label><label>새 비밀번호 · 12자 이상<input name="new_password" type="password" minlength="12" autocomplete="new-password" required></label>',async x=>{await api('/api/recovery/confirm','POST',{...x,challenge_id:r.challenge_id});$('#modal').close();await sessionLoad();toast('비밀번호를 변경했습니다. OTP 설정은 유지됩니다.')})},'인증번호 받기')}
async function settingAction(id){if(id==='passwordButton')formModal('비밀번호 변경',authFields()+'<label>새 비밀번호<input name="new_password" type="password" minlength="12" autocomplete="new-password" required></label>',async b=>{await api('/api/password','POST',b);$('#modal').close();await sessionLoad();toast('변경했습니다. 다시 로그인하세요.')});
if(id==='tokenButton')formModal('수집 토큰 발급','<label>기기 이름<input name="label" value="내 아이폰" required></label>'+authFields(),async b=>{const r=await api('/api/tokens','POST',b);modal('토큰을 복사해 보관하세요',`<p>이 화면을 닫으면 토큰 원문을 다시 확인할 수 없습니다.</p><pre class="token">${esc(r.token)}</pre><button id="copyToken" class="primary">복사</button>`);$('#copyToken').onclick=()=>safe(async()=>{await navigator.clipboard.writeText(r.token);toast('복사했습니다.')});await render()});
if(id==='userButton')formModal('사용자 추가','<label>새 사용자 ID<input name="username" pattern="[A-Za-z0-9_.-]{3,40}" required></label><label>새 사용자 비밀번호<input name="new_password" type="password" minlength="12" required></label>'+authFields(),async b=>{await api('/api/users','POST',b);$('#modal').close();toast('사용자를 추가했습니다.')});
if(id==='pushButton')formModal('Pushover 연결','<label>User Key<input name="user_key" autocomplete="off" required></label><label>Application API Token<input name="app_token" type="password" autocomplete="off" required></label>'+authFields(),async b=>{const r=await api('/api/pushover','POST',b);formModal('Pushover 인증','<label>받은 인증번호<input name="code" inputmode="numeric" maxlength="6" required></label>',async x=>{await api('/api/pushover/verify','POST',{...x,challenge_id:r.challenge_id});$('#modal').close();await sessionLoad();await render();toast('Pushover 연결을 확인했습니다.')})},'인증번호 보내기');
if(id==='otpButton'){if(user.otp_enabled)formModal('OTP 해제',authFields(),async b=>{await api('/api/otp/disable','POST',b);$('#modal').close();await sessionLoad();toast('OTP를 해제했습니다. 다시 로그인하세요.')});else formModal('OTP 설정',authFields(),async b=>{const r=await api('/api/otp/setup','POST',b);formModal('인증 앱에 추가',`<p>인증 앱으로 QR을 스캔하거나 설정 키를 직접 입력하세요.</p><img class="qr" src="${r.qr}" alt="OTP 등록 QR"><pre>${esc(r.secret)}</pre><label>인증 앱의 6자리 번호<input name="code" inputmode="numeric" maxlength="6" required></label><p class="hint">기기를 분실한 경우 서버 관리자가 OTP를 초기화할 수 있습니다.</p>`,async x=>{await api('/api/otp/enable','POST',x);$('#modal').close();await sessionLoad();toast('OTP가 활성화되었습니다. 다시 로그인하세요.')})},'설정 시작');}}
function toggleTheme(){moneyAppearance.open();}
async function logout(){await api('/api/logout','POST',{});await sessionLoad()}
document.addEventListener('click',e=>safe(async()=>{const button=e.target.closest('button');const tx=e.target.closest('[data-tx]');if(tx){txDetail(Number(tx.dataset.tx));return}const ni=e.target.closest('[data-notification]');if(ni){const r=inboxMap.get(Number(ni.dataset.notification));const html=`<pre>${esc(r.raw)}</pre><p>${esc(r.error||r.status)}</p>`;if(r.status==='invalid'){formModal('알림 재처리',html+`<label>수정할 AI 응답<textarea name="ai_response" required>${esc(typeof JSON.parse(r.response)==='string'?JSON.parse(r.response):r.response)}</textarea></label>`,async b=>{await api('/api/notifications/'+r.id+'/retry','POST',b);$('#modal').close();await render();toast('재처리했습니다.')})}else modal('수신 알림',html+`<details><summary>AI 응답</summary><pre>${esc(r.response)}</pre></details>`);return}if(!button)return;const id=button.id;
if(button.dataset.deleteTx){deleteTransaction(Number(button.dataset.deleteTx));return}
if(button.dataset.view||button.dataset.go){view=button.dataset.view||button.dataset.go;page=1;await render()}
if(button.dataset.range){setRange(button.dataset.range);page=1;await render()}
if(id==='applyRange'){page=1;await render()}
if(id==='closeModal')$('#modal').close();
if(['themeButton','mobileTheme'].includes(id))toggleTheme();
if(['logoutButton','mobileLogout'].includes(id))await logout();
if(id==='addButton')addTransaction();
if(id==='forgotButton')resetPassword();
if(id==='searchButton'){sessionStorage.setItem('txQuery',$('#query').value);sessionStorage.setItem('txCategory',$('#filterCategory').value);sessionStorage.setItem('txReview',$('#filterReview').checked?'1':'');page=1;await render()}
if(id==='prevPage'){page--;await render()}if(id==='nextPage'){page++;await render()}
if(id==='exportButton')location.href='/api/export?'+params({q:sessionStorage.getItem('txQuery')||'',category:sessionStorage.getItem('txCategory')||'',review:sessionStorage.getItem('txReview')||''});
if(['passwordButton','tokenButton','otpButton','pushButton','userButton'].includes(id))await settingAction(id);
if(button.dataset.revoke){formModal('토큰 폐기','<p>이 토큰을 사용하는 자동화의 등록이 중단됩니다.</p>',async()=>{await api('/api/tokens/'+button.dataset.revoke,'DELETE',{});$('#modal').close();await render()},'폐기')}
if(button.dataset.rule){await api('/api/rules','DELETE',{id:Number(button.dataset.rule)});await render()}
}));
document.addEventListener('submit',e=>{if(e.target.id==='budgetForm'){e.preventDefault();safe(async()=>{await api('/api/budget','POST',Object.fromEntries(new FormData(e.target)));toast('예산을 저장했습니다.')})}});
$('#loginForm').onsubmit=e=>{e.preventDefault();safe(async()=>{await api('/api/login','POST',Object.fromEntries(new FormData(e.target)));e.target.reset();await sessionLoad();await render()})};
$('#currency').onchange=()=>safe(render);
document.addEventListener('keydown',e=>{if(e.key==='Enter'&&e.target.matches('[data-tx]'))txDetail(Number(e.target.dataset.tx))});
if(localStorage.getItem('theme')==='dark')document.body.classList.add('dark');
/* instant-splash-v1 */
setRange('month');
safe(async () => {
    try {
        await sessionLoad();
        if (user) await render();
    } finally {
        document.getElementById('splash')?.remove();
    }
});

function usdHint(r,detail=false){
    if(r.fx_pending) return '<small>환율 조회 대기 · 원화 합계 미반영</small>';
    if(r.krw_estimate==null) return '';
    const rate = esc(r.fx_date)+' 기준 · 1 USD ≈ '+money(r.fx_rate,'KRW');
    const label = '약 '+money(r.krw_estimate,'KRW');
    return detail ? '<br><small class="muted">'+label+' · '+rate+'</small>' :
        ' <small style="display:inline-block;font-size:12px" title="'+rate+'">('+label+')</small>';
}
function fxNote(s){
    if(s.currency!=='KRW')return '';
    const note=[];
    if(s.fx_count)note.push('USD '+s.fx_count+'건 예상 환산 포함');
    if(s.fx_pending)note.push('환율 대기 '+s.fx_pending+'건 합계 미반영');
    return note.join(' · ');
}

function selectCalendarMode(screen) {
    const select = $('#currency');
    const all = select.querySelector('option[value="ALL"]');
    if (screen === 'calendar' && !all) {
        select.dataset.otherCurrency = select.value;
        select.add(new Option('전체', 'ALL'), 0);
        select.value = 'ALL';
    } else if (screen !== 'calendar' && all) {
        all.remove();
        select.value = select.dataset.otherCurrency || 'KRW';
        delete select.dataset.otherCurrency;
    }
}

async function legacyMonthView(api){
    const selected = $('#currency').value;
    const multi = selected === 'ALL';
    const date = new Date($('#startDate').value+'T00:00:00');
    const yr = date.getFullYear(), mo = date.getMonth();
    const first = new Date(yr,mo,1), last = new Date(yr,mo+1,0);
    const summary = await api('/api/summary?'+new URLSearchParams({
        start:dateString(first), end:dateString(last), currency:selected
    }));
    if (multi && !summary.currency_days) throw Error('서버에 전체 통화 패치를 적용한 후 다시 시도하세요.');
    const symbols = {KRW:'₩',USD:'$',EUR:'€',JPY:'¥'};
    const codes = multi ? Object.keys(summary.currency_totals).sort((a,b)=>
        (a==='KRW'?0:a==='USD'?1:2)-(b==='KRW'?0:b==='USD'?1:2) || a.localeCompare(b)) : [selected];
    const header = multi ? '<div class="cal-totals">'+codes.map(c=>
        `<span data-ccy="${esc(c)}">${esc(c)} <b>${esc(money(summary.currency_totals[c],c).replace(/ (?:[A-Z]{3})$/,''))}</b></span>`
    ).join('')+'</div>' : (fxNote(summary)?'<p class="hint">'+fxNote(summary)+'</p>':'');
    let html=['월','화','수','목','금','토','일'].map(x=>`<div class="day-name">${x}</div>`).join('');
    html+='<div></div>'.repeat((first.getDay()+6)%7);
    for(let d=1;d<=last.getDate();d++){
        const key=dateString(new Date(yr,mo,d));
        const amounts=multi ? summary.currency_days[key] || {} : {[selected]:summary.days[key]};
        const lines=codes.filter(c=>amounts[c]!=null).map(c=>{
            const full=esc(money(amounts[c],c));
            const n=new Intl.NumberFormat('ko-KR',{maximumFractionDigits:6}).format(Number(amounts[c]));
            const label=multi ? (c==='KRW'?n+'원':(symbols[c]||c+' ')+n) : full;
            return `<strong data-ccy="${esc(c)}" aria-label="${full}" title="${full}">${esc(label)}</strong>`;
        }).join('');
        html+=`<div class="day ${key===dateString(new Date())?'today':''}" data-date="${key}"><span>${d}</span>${lines}</div>`;
    }
    $('#content').innerHTML=panel(`${yr}년 ${mo+1}월 · ${multi?'통화별 순지출':'순지출'}`,
        header+`<div class="calendar-grid${multi?' cal-multi':''}">${html}</div>`+
        (multi?'<p class="hint">원화는 원화 결제만 집계합니다. 달러 환산액을 포함하려면 KRW를 선택하세요.</p>':''));
}

;
let activeMonth = null;
function releaseMonth(){
    if(activeMonth){activeMonth.destroy();activeMonth=null;}
}
function ledgerIcon(name){
    return '<i class="ledger-icon ri-'+name+'" aria-hidden="true"></i>';
}
async function showCalendar(api){
    const code=$('#currency').value, date=new Date($('#startDate').value+'T00:00:00');
    const year=date.getFullYear(), month=date.getMonth();
    const start=dateString(new Date(year,month,1)),end=dateString(new Date(year,month+1,0));
    const data=await api('/api/calendar?'+new URLSearchParams({start,end,currency:code}));
    const limitKey='calendar.entries.'+user.username;
    const allowed=['2','3','4','5','all'];
    let limit='4';
    try {const last=localStorage.getItem(limitKey); if(allowed.includes(last))limit=last;}catch{}
    const fmt=new Intl.NumberFormat('ko-KR',{maximumFractionDigits:6});
    const compact=(v,c)=>{
        const sym={USD:'$',JPY:'¥',EUR:'€',KRW:''}[c]??c+' ';
        return (Number(v)<0?'−':'')+sym+fmt.format(Math.abs(Number(v)))+(c==='KRW'?'원':'');
    };
    function cellPrice(v,c){
        const full=esc(compact(v,c));
        if(c!=='KRW' || full.length<8) return full;
        const plain=full.replace(/,/g,'').replace('원','');
        return '<span class="price-wide">'+full+'</span><span class="price-short" title="'+full+'">'+plain+'</span>';
    }
    function badges(totals){
        return Object.keys(totals).sort((a,b)=> Number(b==='KRW')-Number(a==='KRW')||a.localeCompare(b))
            .map(c=>`<span data-ccy="${esc(c)}">${esc(c)} <b>${esc(fmt.format(Number(totals[c])))}</b></span>`).join('');
    }
    function dayList(key){
        const day=data.days[key];
        if(!day)return;
        modal(key.slice(5,7)+'월 '+key.slice(8)+'일 · '+day.items.length+'건',
            '<div class="cal-totals">'+badges(day.totals)+'</div>'+
            day.items.map(r=>`<div class="ledger-line"><small>${esc(r.time)}</small><span>${esc(r.merchant||'사용처 미상')}</span><b>${esc(money(r.amount,r.currency))}${r.unit!==r.currency?'<small>'+esc(money(r.original,r.unit))+'</small>':''}</b></div>`).join(''));
    }
    releaseMonth();
    $('#content').innerHTML=`<section class="panel ledger-month">
        <div class="month-head"><div><button type="button" data-shift="-1" aria-label="이전 달">${ledgerIcon('arrow-left-s-line')}</button>
        <h3>${year}년 ${month+1}월</h3><button type="button" data-shift="1" aria-label="다음 달">${ledgerIcon('arrow-right-s-line')}</button></div>
        <label>하루 표시<select id="dayLimit">${allowed.map(v=>`<option value="${v}" ${v===limit?'selected':''}>${v==='all'?'전체 보기':v+'개'}</option>`).join('')}</select></label></div>
        <div class="cal-totals"><small>순지출</small>${badges(data.totals)||'거래 없음'}</div>
        <div id="ledgerDays"></div><p class="hint">${code==='ALL'?'결제 통화별로 표시합니다. USD 환산액은 KRW에서 확인하세요.':esc(fxNote(data))}</p>
        </section>`;
    const host=$('#ledgerDays');
    function fill(cell,key){
        const day=data.days[key];
        if(!day)return;
        const n=limit==='all'?day.items.length:Number(limit);
        const rows=day.items.slice(0,n);
        const more=day.items.length-rows.length;
        cell.innerHTML=rows.map(r=>{
            const merchant=esc(r.merchant||'사용처 미상');
            const price=esc(compact(r.amount,r.currency));
            return `<span class="cal-entry${Number(r.amount)<0?' refund':''}" title="${merchant} · ${price}"><span class="place">${merchant}</span><b>${cellPrice(r.amount,r.currency)}</b></span>`;
        }).join('')+(more?`<span class="cal-more">${more}건 더</span>`:'');
    }
    activeMonth=new FullCalendar.Calendar(host,{
        initialView:'dayGridMonth',initialDate:start,firstDay:0,locale:'ko',fixedWeekCount:false,
        showNonCurrentDates:false,headerToolbar:false,height:'auto',handleWindowResize:true,
        dayHeaderContent:arg=>'일월화수목금토'[arg.date.getDay()],
        dayCellContent:arg=>String(arg.date.getDate()),
        dayCellDidMount(arg){
            const key=dateString(arg.date),day=data.days[key];
            if(!day)return;
            const button=document.createElement('button');
            button.type='button';button.className='ledger-items';button.dataset.key=key;
            button.setAttribute('aria-label',key+' 거래 '+day.items.length+'건 모두 보기');
            fill(button,key);
            arg.el.onclick=()=>dayList(key);arg.el.style.cursor='pointer';
            arg.el.querySelector('.fc-daygrid-day-frame').append(button);
        }
    });
    activeMonth.render();
    $('#dayLimit').onchange=e=>{
        limit=e.target.value;
        try{localStorage.setItem(limitKey,limit);}catch{}
        host.querySelectorAll('.ledger-items').forEach(b=>fill(b,b.dataset.key));
        activeMonth.updateSize();
    };
    document.querySelectorAll('[data-shift]').forEach(b=>b.onclick=()=>{
        const m=month+Number(b.dataset.shift);
        $('#startDate').value=dateString(new Date(year,m,1));
        $('#endDate').value=dateString(new Date(year,m+1,0));
        document.querySelectorAll('[data-range]').forEach(el=>el.classList.remove('selected'));
        safe(render);
    });
}
