'use strict';
const ledgerAI=(()=>{
    let config;
    function usageHtml(usage){
        if(!usage)return '';
        const gem=config.mode==="gemini";
        const fmt=n=>Number(n).toLocaleString('ko-KR');
        const entries=[['today','오늘'],['week','최근 7일'],['month','이번 달']];
        return `<section class="lai-meter"><div class="lai-meter-head"><strong>${gem?'Gemini':'OpenAI'} · 가계부 API 사용량</strong>
        <div>${entries.map(([key,label])=>`<button type="button" data-lai-period="${key}" aria-pressed="${key==='month'}">${label}</button>`).join('')}</div></div>
        ${entries.map(([key])=>{
            const x=usage[key],amount=Number(x.usd);
            const price=x.measured?'$'+amount.toFixed(6):'—';
            return `<div data-lai-result="${key}" ${key==='month'?'':'hidden'}><div class="lai-stats">
             <div>호출<strong>${fmt(x.calls)}건</strong><small>오류 ${fmt(x.failed)}건</small></div>
             <div>총 토큰<strong>${fmt(x.inputs+x.outputs)}</strong><small>입력 ${fmt(x.inputs)} · 출력 ${fmt(x.outputs)}</small></div>
             <div>${gem?'사용량 수신':'예상 비용'}<strong>${gem?fmt(x.measured)+'건':price}</strong><small>캐시 입력 ${fmt(x.cached)} 토큰</small></div></div>
             <small>${x.calls>x.measured?'사용량을 받지 못한 '+fmt(x.calls-x.measured)+'건은 토큰과 비용에서 제외했습니다. ':''}설치 후 이 계정에서 호출한 내역만 집계합니다. 한국 시간 기준이며 ${gem?'무료 한도와 청구액은 AI Studio에서 확인하세요.':'실제 청구액과 다를 수 있습니다.'}</small></div>`;
        }).join('')}
        <a href="${gem?'https://aistudio.google.com/usage':'https://platform.openai.com/usage'}"  target="_blank" rel="noopener noreferrer">${gem?'AI Studio':'OpenAI'} 전체 사용량 보기 ↗</a></section>`;
    }
    document.addEventListener('click',e=>{
        const b=e.target.closest('[data-lai-period]');
        if(!b)return;
        const meter=b.closest('.lai-meter');
        meter.querySelectorAll('[data-lai-period]').forEach(el=>el.setAttribute('aria-pressed',String(el===b)));
        meter.querySelectorAll('[data-lai-result]').forEach(el=>el.hidden=el.dataset.laiResult!==b.dataset.laiPeriod);
    });
    function panelHtml(settings){
        config=settings;
        const cloud=settings.mode!=='iphone',gem=settings.mode==='gemini';
        const entries=[['iphone','아이폰 AI','단축어에서 분석한 JSON 전송'],['openai','OpenAI API','알림 원문과 내 분류명 전송'],['gemini','Gemini API','원문 대신 구조와 업종 단서 전송']];
        return `<section class="panel ledger-ai"><h3>알림 분석 방식</h3>
          <div class="lai-options">${entries.map(([key,title,text])=>`<button type="button" data-analysis="${key}" aria-pressed="${settings.mode===key}"><strong>${title}</strong><small>${key==='iphone'||settings.mode===key?'':settings.configured?.[key]?'등록됨 · ':'키 등록 필요 · '}${text}</small></button>`).join('')}</div>
          <p>${cloud?esc(settings.model)+' · 오늘 '+settings.used+' / '+settings.daily+'건 (한국 시간)':'아이폰 단축어에서 선택한 모델을 사용합니다.'}</p>
          <p class="muted">${gem?'금액·이름·가맹점 원문 등은 서버에서 복원합니다. 업종 단서가 없으면 미분류로 남을 수 있습니다.':cloud?'원문과 내 카테고리명이 OpenAI에 전송됩니다.':'서버의 외부 AI 호출은 중지되며, 등록한 키와 한도는 유지됩니다.'}</p>
          ${cloud?usageHtml(settings.usage):''}<div class="lai-actions">${cloud?`<button class="soft" data-lai-manage>키·한도 관리</button>`:''}<button class="soft" id="laiHelp">단축어 연결 방법</button></div></section>`;
    }
        // iphone-shortcut-v2
    const shortcutUrl=action=>'/api/iphone-shortcut/'+action+'?origin='+encodeURIComponent(location.origin);
    function iphoneGuide(){
        const endpoint=esc(location.origin+'/api/v1/notifications');
        return `<div class="panel lai-guide" style="margin-top:20px">
          <h3>아이폰 AI · 가계부 알림 등록</h3>
          <p>아이폰에서 알림 한 건을 분석하고 원문과 결과를 아래 주소로 보냅니다.</p>
          <pre style="white-space:pre-wrap;overflow-wrap:anywhere">${endpoint}</pre>
          <button type="button" class="primary" data-shortcut-open>단축어 다운로드</button>
          <p class="muted" role="status" data-shortcut-status></p>
          <div data-shortcut-controls></div>
          <ol style="padding-left:1.4em;line-height:1.7">
          <li>아이폰에서 파일을 열고 단축어를 추가하세요.</li>
          <li>전송 주소를 확인하고 설치 질문에 본인 수집 토큰만 붙여넣으세요. Bearer는 제외하세요.</li>
          <li>알림 자동화에서 ‘가계부 알림 등록’을 실행하고 앱 이름과 알림 내용을 입력으로 전달하세요.</li>
          </ol>
          <p class="muted">Apple Intelligence가 필요합니다. 토큰을 입력한 단축어는 공유하지 마세요.</p></div>`;
    }
    function showShortcut(){
        modal('단축어 연결 방법',guide());
        if(config.mode==='iphone')prepareShortcut(document.querySelector('#modal [data-shortcut-open]'),false);
    }
    async function prepareShortcut(btn,auto){
        if(!btn||btn.disabled)return;
        const root=btn.parentElement, msg=root.querySelector('[data-shortcut-status]');
        if(location.protocol!=='https:'){msg.textContent='HTTPS 주소로 접속해 주세요.';return;}
        btn.disabled=true;
        msg.textContent='설치 파일을 확인하고 있어요.';
        try{
            const {ready,draft}=await api(shortcutUrl('status'));
            if(!btn.isConnected||config.mode!=='iphone')return;
            const link=(label,url)=>`<a style="display:inline-block;padding:10px 14px;border-radius:10px;text-decoration:none" class="primary" download="가계부 알림 등록.shortcut" href="${esc(url)}">${label}</a>`;
            const controls=root.querySelector('[data-shortcut-controls]');
            if(user?.admin){
                controls.innerHTML=`<details ${!ready||draft?'open':''}><summary style="cursor:pointer">관리자 · 서명 및 게시</summary>
                <p>서명을 요청하면 외부 서비스 Shortcuty에 현재 사이트 주소와 단축어 양식(분석 프롬프트 포함)을 전송합니다. 실제 알림, 수집 토큰, 비밀번호는 전송하지 않습니다.</p>
                <button type="button" class="soft" data-iphone-sign>${draft||ready?'새 파일 서명 요청':'Shortcuty에 서명 요청'}</button>
                ${draft?`<p>게시 전 파일입니다. 아이폰에서 열어 실제 토큰을 넣기 전에 동작을 확인하세요. 전송은 위 가계부 주소 한 곳으로만 이뤄져야 합니다.</p>
                ${link('관리자용 파일 확인',shortcutUrl('download')+'&draft='+draft)}
                <button type="button" class="soft" data-iphone-publish="${esc(draft)}">확인 후 게시</button>`:''}</details>`;
            }
            msg.textContent=ready?'':user?.admin?'이 주소에서 처음 한 번만 서명하고 게시하세요.':'운영자가 아직 이 주소에 단축어를 게시하지 않았습니다.';
            if(ready){
                btn.insertAdjacentHTML('afterend',link('단축어 다운로드',shortcutUrl('download')));
                const a=btn.nextElementSibling;
                btn.remove();
                if(auto)a.click();
            }else btn.textContent='다시 확인';
        }catch(e){msg.textContent=e.message||'설치 파일 확인 실패';}
        finally{btn.disabled=false;}
    }
    async function signShortcut(btn){
        const msg=btn.closest('.lai-guide').querySelector('[data-shortcut-status]');
        btn.disabled=true;
        msg.textContent='서명 요청 중…';
        try{
            await api(shortcutUrl('sign'),'POST',{service:'shortcuty'});
            if(btn.isConnected&&config.mode==='iphone')showShortcut();
        }catch(e){msg.textContent=e.message;}
        finally{btn.disabled=false;}
    }
    function publishShortcut(draft){
        formModal('단축어 게시',`<p>확인한 단축어를 ${esc(location.origin)}의 모든 로그인 사용자에게 게시합니다.</p>`+authFields(),async b=>{
            await api(shortcutUrl('publish'),'POST',{...b,draft});
            showShortcut();
            toast('단축어를 게시했습니다.');
        },'게시');
    }
    function guide(){
        if(config.mode==='iphone')return iphoneGuide();
        const cloud=config.mode!=='iphone';
        return `<div class="panel lai-guide" style="margin-top:20px"><h3>아이폰 자동화 연결</h3>
        <p>${cloud?'모델 사용 단계를 빼고 요청 본문을 JSON으로 선택하세요. raw_message 값에 앱 이름과 알림 내용을 텍스트로 넣으세요.':'단축어의 모델 사용 결과를 기존처럼 JSON으로 보내세요. 한 번에 알림 한 건만 보냅니다.'}</p>
        <pre>${esc('POST '+location.origin+'/api/v1/notifications\nAuthorization: Bearer 가계부_수집_토큰\nIdempotency-Key: 생성한_UUID\nContent-Type: application/json'+(cloud?'\n\n'+JSON.stringify({raw_message:'앱 이름 및 알림 내용'},null,2):''))}</pre>
        <p class="muted">재전송할 때는 같은 UUID를 사용하세요. 외부 AI 키는 단축어에 입력하지 마세요.</p></div>`;
    }
    let switching=false;
    const titles={iphone:'아이폰 AI',openai:'OpenAI API',gemini:'Gemini API'};
    function update(result){
        if(view!=='settings')return;
        const panel=document.querySelector('.ledger-ai');
        if(!panel)return;
        panel.outerHTML=panelHtml(result);
        const help=document.querySelector('#content .lai-guide');
        if(help)help.outerHTML=guide();
    }
    async function select(mode){
        if(switching||mode===config.mode)return;
        if(mode!=='iphone'&&!config.configured?.[mode])return edit(mode,true);
        const owner=user;
        switching=true;
        const buttons=document.querySelectorAll('.ledger-ai button[data-analysis],.ledger-ai [data-lai-manage]');
        buttons.forEach(b=>b.disabled=true);
        try{
            const result=await api('/api/ledger-ai','POST',{mode});
            if(owner===user){
                update(result);
                toast(titles[result.mode]+'로 전환했습니다.');
            }
        }finally{
            switching=false;
            buttons.forEach(b=>b.disabled=false);
        }
    }
    function edit(mode,register=false){
        const name=mode==='gemini'?'Gemini':'OpenAI';
        const note=mode==='gemini'
            ?'<a href="https://aistudio.google.com/apikey" target="_blank" rel="noopener noreferrer">Google AI Studio에서 키 발급 ↗</a><br>무료 서비스 입력은 Google의 제품 개선에 사용될 수 있습니다. 결제 프로젝트는 요금이 발생할 수 있습니다.'
            :'본인의 OpenAI API 키를 사용합니다. ChatGPT 구독과 별도로 과금됩니다.';
        const cap=config.limits?.[mode]||100;
        const field=`<label>하루 호출 한도 (1~500건)<input type="number" min="1" max="500" name="daily" value="${cap}" required></label>`;
        const content=register?`<p>${note}</p>
            <label>새 ${name} API 키<input type="password" name="key" autocomplete="off" spellcheck="false" required></label>${field}
            <label class="check"><input type="checkbox" name="consent" required>${mode==='gemini'?'알림 구조와 업종 단서를 Google로':'개인정보가 포함될 수 있는 알림 원문과 분류명을 OpenAI로'} 전송하며 사용료가 발생할 수 있음을 확인했습니다.</label>
            ${authFields()}`:`${field}<p class="muted">다른 방식으로 전환해도 등록한 키와 호출 한도는 유지됩니다.</p>
            <button type="button" class="soft" id="laiReplace">새 API 키 등록</button>`;
        modal(name+(register?' API 키 등록':' 사용 한도'),`<form id="laiForm">${content}<p role="alert" style="color:var(--red)"></p><div class="actions"><button type="submit" class="primary">${register?'등록 및 사용':'한도 저장'}</button></div></form>`);
        const form=$('#laiForm'),dialog=$('#modal'),owner=user;
        dialog.addEventListener('close',()=>form.reset(),{once:true});
        const change=form.querySelector('#laiReplace');
        if(change)change.onclick=()=>{dialog.close();edit(mode,true);};
        form.onsubmit=async e=>{
            e.preventDefault();
            const data=Object.fromEntries(new FormData(form));
            const btn=form.querySelector('[type=submit]');
            if(btn.disabled||switching)return;
            const payload={mode,daily:Number(data.daily)};
            if(register)Object.assign(payload,{key:data.key.trim(),password:data.password,otp:data.otp||'',consent:!!data.consent});
            if(register&&!payload.key){form.querySelector('[role=alert]').textContent='키를 입력하세요.';return;}
            btn.disabled=true;
            switching=true;
            if(change)change.disabled=true;
            try{
                const result=await api('/api/ledger-ai','POST',payload);
                if(form.isConnected)dialog.close();
                if(owner===user){
                    update(result);
                    toast(register?'새 키를 등록했습니다.':'호출 한도를 저장했습니다.');
                }
            }catch(err){
                form.querySelector('[role=alert]').textContent=err.message;
            }finally{btn.disabled=false;switching=false;if(change)change.disabled=false;}
        };
    }
    document.addEventListener('click',e=>{
        const b=e.target.closest('button');
        if(b?.dataset.analysis)safe(()=>select(b.dataset.analysis));
        if(b?.hasAttribute('data-lai-manage')&&!switching)edit(config.mode);
        if(b?.hasAttribute('data-shortcut-open'))prepareShortcut(b,true);
        if(b?.hasAttribute('data-iphone-sign'))signShortcut(b);
        if(b?.dataset.iphonePublish)publishShortcut(b.dataset.iphonePublish);
        if(b?.id==='laiHelp')showShortcut();
    });
    return {panelHtml,guide};
})();

// ledger-retry-v1
(()=>{
    const pending=new Set();
    window.addEventListener('click',event=>{
        const row=event.target.closest('[data-notification]');
        if(!row||view!=='inbox')return;
        const n=inboxMap.get(Number(row.dataset.notification));
        const dialog=$('#modal'),container=$('#modalBody');
        if(!n||n.status!=='invalid'||!dialog?.open||!container||container.querySelector('.lai-retry'))return;
        const block=document.createElement('section');
        block.className='lai-retry';
        container.prepend(block);
        if(!n.raw?.trim()||n.raw.length>4000){
            block.textContent='원문이 없거나 4,000자를 초과해 직접 수정만 가능합니다.';
            return;
        }
        block.innerHTML='<button type="button" class="primary">원문으로 다시 분석</button><small>선택한 분석 방식으로 다시 처리합니다. API 비용이 발생할 수 있습니다.</small><div role="status" aria-live="polite"></div>';
        const btn=block.querySelector('button'),msg=block.querySelector('[role=status]');
        const manual=container.querySelector('form');
        const submit=manual?.querySelector('button[type=submit],.actions .primary');
        const owner=user;
        if(pending.has(n.id)){
            btn.disabled=true;
            msg.textContent='이미 분석 중입니다. 잠시 후 수신함을 확인하세요.';
        }
        btn.onclick=async ()=>{
            if(pending.has(n.id)||owner!==user||btn.disabled)return;
            pending.add(n.id);
            const wasDisabled=submit?.disabled;
            if(submit)submit.disabled=true;
            btn.disabled=true;
            btn.textContent='분석 중…';
            msg.textContent='';
            let done=false;
            try{
                const result=await api('/api/notifications/'+n.id+'/reanalyze','POST',{});
                if(owner!==user)return;
                const labels={saved:'거래를 등록했습니다.',review:'거래를 등록했습니다. 분류를 확인하세요.',ignored:'등록 제외'};
                const failed=result.status==='invalid';
                done=!failed;
                const text=failed?(result.message||'분석에 실패했습니다.'):
                    (result.status==='ignored'?result.message:labels[result.status])||'재분석을 마쳤습니다.';
                if(block.isConnected&&dialog.open){
                    if(failed){
                        msg.textContent=text;
                        const prev=Array.from(container.querySelectorAll('p')).find(p=>p.textContent===n.error);
                        if(prev)prev.textContent='';
                    }else dialog.close();
                }
                if(!failed||!block.isConnected||!dialog.open)toast(text);
                if(view==='inbox')await render();
            }catch(err){
                if(owner!==user)return;
                if(block.isConnected&&dialog.open)msg.textContent=err.message;
                else toast(err.message);
            }finally{
                pending.delete(n.id);
                btn.disabled=done;
                btn.textContent='원문으로 다시 분석';
                if(submit)submit.disabled=done||wasDisabled;
            }
        };
    });
})();
