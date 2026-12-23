'use strict';
(()=>{
    const original=txDetail;
    let epoch=0;
    const asMoney=(amount,unit)=>new Intl.NumberFormat('ko-KR',{
        minimumFractionDigits:unit==='USD'?2:0,maximumFractionDigits:6
    }).format(Number(amount))+(unit==='KRW'?'원':' '+unit);
    function attach(r,full){
        const dialog=$('#modal'),form=$('#modalBody form');
        if(!form||!dialog.open)return;
        const box=document.createElement('section');
        box.className='lr-box';
        const units=[...new Set([r.currency,'KRW','USD','JPY','EUR','GBP','CNY'])];
        box.innerHTML=`<div class="lr-why"></div>
          <div class="lr-grid"><label>거래 금액<input type="number" required min="0.000001" max="1000000000000000" step="any" inputmode="decimal" name="amount" value="${esc(r.amount)}"></label>
          <label>통화<select name="currency">${options(units,r.currency)}</select></label></div>
          <small class="lr-fx muted"></small>
          ${r.matched_id?'<small>금액·통화나 구분을 변경하면 승인·취소 연결이 해제되고 상대 거래는 확인 필요로 표시됩니다.</small>':''}
          <div class="lr-tools"></div><div class="lr-preview" hidden></div>
          <div role="status" class="lr-msg"></div>`;
        const first=form.querySelector('.form-grid,[name=category]');
        if(first)first.closest('.form-grid,label')?.before(box);
        if(!box.isConnected)form.prepend(box);
        const el=s=>box.querySelector(s), amount=el('[name=amount]'),currency=el('[name=currency]');
        const tools=el('.lr-tools'),message=el('.lr-msg'),preview=el('.lr-preview');
        const refresh=()=>{
            const unit=currency.value;
            amount.step=unit==='USD'?'0.01':['JPY','KRW'].includes(unit)?'1':'any';
            amount.min=amount.step==='any'?'0.000001':amount.step;
            const n=Number(amount.value);
            el('.lr-fx').textContent=unit==='USD'&&n>0
                ? (r.fx_rate?'약 '+money(Math.round(n*Number(r.fx_rate)),'KRW')+' · '+r.fx_date+' 기준':'저장 후 거래일 기준으로 환산합니다.'):'';
        };
        amount.oninput=currency.onchange=refresh;
        refresh();
        function setMoney(value,unit){
            if(!Array.from(currency.options).some(o=>o.value===unit))currency.add(new Option(unit,unit));
            currency.value=unit;
            amount.value=value;
            refresh();
        }
        function button(text,fn,target=tools){
            const b=document.createElement('button');
            b.type='button';b.className='soft';b.textContent=text;b.onclick=fn;target.append(b);return b;
        }
        const status=s=>{message.textContent=s;};
        function details(d){
            if(!box.isConnected||!dialog.open)return;
            if(String(d.amount)!==String(r.amount)||d.currency!==r.currency||d.review!==r.review){
                status('거래가 변경됐습니다. 목록을 새로고침한 뒤 다시 열어 주세요.');
                form.addEventListener('submit',e=>{e.preventDefault();e.stopImmediatePropagation();},true);
                return;
            }
            const token=document.createElement('input');
            token.name='version';token.type='hidden';token.value=d.version;box.append(token);
            el('.lr-why').innerHTML=(d.reasons.length?`<div class="note"><b>${d.review?'확인 필요':'원문 대조'}</b><ul>${d.reasons.map(x=>'<li>'+esc(x)+'</li>').join('')}</ul></div>`:'')+
                (d.raw?`<details ${d.review?'open':''}><summary>알림 원문</summary><pre>${esc(d.raw)}</pre></details>`:'');
            if(d.usd_hint)button('원문 '+d.usd_hint+' USD 적용',()=>{
                setMoney(d.usd_hint,'USD');status('금액을 바꿨어요. 저장하면 합계에 반영됩니다.');
            });
            if(!d.review)return;
            const save=form.querySelector('.actions [type=submit],.actions button.primary');
            if(save)save.textContent='저장 및 확인 완료';
            if(d.preview_available){
                const btn=button('AI 재분석',async()=>{
                    if(btn.disabled)return;
                    btn.disabled=true;
                    btn.textContent='분석 중…';
                    status('');preview.hidden=true;
                    try{
                        const p=await api('/api/notifications/'+r.notification_id+'/review-preview','POST',{});
                        if(!box.isConnected)return;
                        preview.innerHTML=`<b>재분석 제안</b><p>${esc(asMoney(p.amount,p.currency))} · ${esc(p.category)} · ${esc(p.flow)}</p>
                            <small>${esc([p.reason,...p.reasons].filter(Boolean).join(' '))}</small>`;
                        button('금액·통화·분류·구분 적용',()=>{
                            setMoney(p.amount,p.currency);
                            form.elements.category.value=p.category;
                            form.elements.flow.value=p.flow;
                            preview.hidden=true;
                            status('제안이 입력됐습니다. 저장 전까지 기존 거래는 유지됩니다.');
                        },preview);
                        preview.hidden=false;
                    }catch(e){status(e.message);}
                    finally{btn.disabled=false;btn.textContent='AI 재분석';}
                });
                const help=document.createElement('small');
                help.textContent='선택한 외부 AI로 재분석하며 API 비용이 발생할 수 있습니다.';
                tools.append(help);
            }
            const confirmButton=button('현재 거래 확인 완료',async()=>{
                if(!confirm('저장된 거래를 그대로 확인 완료할까요? 입력한 수정 사항은 저장되지 않습니다.'))return;
                confirmButton.disabled=true;
                try{
                    await api('/api/transactions/'+r.id,'PATCH',{version:d.version});
                    if(box.isConnected)dialog.close();
                    toast('확인 완료했습니다.');
                    await render();
                }catch(e){status(e.message);confirmButton.disabled=false;}
            });
        }
        if(full)details(r);
        else if(r.notification_id)api('/api/ledger-review/tx/'+r.id).then(details).catch(e=>status(e.message));
    }
    txDetail=function(id){
        ++epoch;
        const r=txMap.get(id);
        if(!r)return;
        original(id);
        attach(r,!!r.version);
    };
    document.addEventListener('click',e=>{
        const row=e.target.closest('[data-notification]');
        if(!row||view!=='inbox')return;
        const n=inboxMap.get(Number(row.dataset.notification));
        if(n?.status!=='review')return;
        e.stopImmediatePropagation();
        const current=++epoch,owner=user;
        safe(async()=>{
            const r=await api('/api/ledger-review/notification/'+n.id);
            if(view!=='inbox'||current!==epoch||owner!==user||$('#modal').open)return;
            txMap.set(r.id,r);
            txDetail(r.id);
        });
    },true);
})();
