'use strict';
const categoryUI=(()=>{
    const labels='태그 식사 카페 배달 매장 쇼핑 대중교통 자동차 주유 집 통신 의료 교육 여행 문화 선물 금융 지갑 게임 음악 반려동물 수리 의류 건강 전기차충전 주차 세차 택시 숙박 디저트 주류 약국 미용 운동 가족·육아 전자기기'.split(' ');
    let styles=new Map(), state, filter='', busy=false;
    const glyph=(key,color)=>`<i aria-hidden="true" class="cat-symbol cat-${esc(key)}" style="color:${esc(color)}"></i>`;
    function init(items){
        endDrag(false);
        styles=new Map((items||[]).map(x=>[x.name,x]));
        state=null;
        filter='';
    }
    function label(name){
        const item=styles.get(name);
        return (item?glyph(item.icon,item.color):'')+esc(name);
    }
    const count=n=>state.counts[n]||0;
    const rules=n=>state.rules[n]||0;
    function panelHtml(){
        return `<section class="panel cat-panel"><div class="cat-bar"><h3>카테고리 관리</h3><button type="button" class="soft" id="catToggle" aria-expanded="false">관리 열기</button></div><div id="catArea" hidden></div></section>`;
    }
    let orderTask=null;
    const SAVE_DELAY=300;
    let saveTimer, releaseDelay, latestDelay;
    function deferOrderSave(){
        clearTimeout(saveTimer);
        if(releaseDelay)releaseDelay();
        latestDelay=new Promise(resolve=>{
            releaseDelay=resolve;
            saveTimer=setTimeout(resolve,SAVE_DELAY);
        });
    }
    let drag=null, flashTimer, lastRow;
    function commitMove(box,from,to,keyboard=false){
        if(from===to||!state.items[to])return;
        const row=box.children[from], target=box.children[to];
        const top=box.scrollTop;
        box.insertBefore(row,from<to?target.nextSibling:target);
        box.scrollTop=top;
        const [item]=state.items.splice(from,1);
        state.items.splice(to,0,item);
        categories=state.items.map(i=>i.name);
        Array.from(box.children).forEach((el,i)=>{
            el.dataset.index=i;
            
        });
        clearTimeout(flashTimer);
        lastRow?.classList.remove('cat-placed');
        lastRow=row;
        row.classList.add('cat-placed');
        flashTimer=setTimeout(()=>row.classList.remove('cat-placed'),320);
        if(keyboard){
            row.querySelector('.cat-grip').focus({preventScroll:true});
            row.scrollIntoView({block:'nearest'});
        }
        $('#catPosition').textContent=item.name+' · '+(to+1)+'번째';
        deferOrderSave();
        if(!orderTask)orderTask=storeOrder(state).finally(()=>{orderTask=null;});
    }
    function drawDrag(d){
        const rect=d.box.getBoundingClientRect();
        const y=d.y-rect.top+d.box.scrollTop-d.offset;
        const top=Math.max(0,Math.min(y,d.limit));
        d.row.style.transform='translate3d(0,'+(top-d.start)+'px,0)';
        let to=d.from;
        while(to>0 && top<d.centers[to-1])to--;
        while(to<d.rows.length-1 && top+d.height>d.centers[to+1])to++;
        if(d.to===to)return;
        d.to=to;
        d.rows.forEach((el,i)=>{
            if(i===d.from)return;
            const shift=i<d.from&&i>=to?1:i>d.from&&i<=to?-1:0;
            el.style.transform=shift?'translate3d(0,'+shift*d.height+'px,0)':'';
            
        });
    }
    function frame(){
        const d=drag;
        if(!d)return;
        if(!d.box.isConnected||d.owner!==state||d.box.clientHeight===0){endDrag(false);return;}
        d.frame=0;
        const b=d.box.getBoundingClientRect();
        const edge=Math.min(50,b.height/4);
        const above=Math.max(0,b.top),below=Math.min(window.innerHeight,b.bottom);
        const speed=Math.max(-12,Math.min(12,Math.round((Math.max(0,d.y-below+edge)-Math.max(0,above+edge-d.y))*.25)));
        const pos=d.box.scrollTop;
        if(speed&&Math.abs(d.y-d.initial)>3)d.box.scrollTop+=speed;
        drawDrag(d);
        if(d.box.scrollTop!==pos)d.frame=requestAnimationFrame(frame);
    }
    function endDrag(accept){
        const d=drag;
        if(!d)return;
        drag=null;
        cancelAnimationFrame(d.frame);
        if(d.handle.hasPointerCapture(d.id))d.handle.releasePointerCapture(d.id);
        d.box.classList.remove('cat-sorting');
        d.row.classList.remove('cat-lift');
        d.rows.forEach((el,i)=>{el.style.transform='';});
        if(accept&&d.owner===state&&d.box.isConnected&&!busy&&!filter)
            commitMove(d.box,d.from,d.to);
    }
    function bindHandles(box){
        box.addEventListener('pointerdown',e=>{
            const handle=e.target.closest('.cat-grip');
            if(!handle||!e.isPrimary||e.button!==0||drag||filter||busy||handle.disabled)return;
            const row=handle.closest('.cat-row'),rows=Array.from(box.children);
            if(rows.length<2)return;
            e.preventDefault();
            handle.setPointerCapture(e.pointerId);
            const base=box.getBoundingClientRect().top-box.scrollTop;
            const r=row.getBoundingClientRect(),from=Number(row.dataset.index);
            const centers=rows.map(el=>{const b=el.getBoundingClientRect();return b.top-base+b.height/2;});
            drag={owner:state,box,row,rows,handle,id:e.pointerId,from,to:from,
                start:r.top-base,offset:e.clientY-r.top,initial:e.clientY,y:e.clientY,
                limit:box.scrollHeight-r.height,height:r.height,centers,frame:0};
            lastRow?.classList.remove('cat-placed');
            box.classList.add('cat-sorting');
            row.classList.add('cat-lift');
        });
        box.addEventListener('pointermove',e=>{
            if(drag?.id!==e.pointerId)return;
            drag.y=e.clientY;
            if(!drag.frame)drag.frame=requestAnimationFrame(frame);
        });
        box.addEventListener('pointerup',e=>{
            if(drag?.id!==e.pointerId)return;
            drag.y=e.clientY;
            drawDrag(drag);
            endDrag(true);
        });
        for(const evt of ['lostpointercapture','pointercancel'])
            box.addEventListener(evt,e=>{if(drag?.id===e.pointerId)endDrag(false);});
        box.addEventListener('keydown',e=>{
            const handle=e.target.closest('.cat-grip');
            if(!handle||filter||busy||drag||!['ArrowUp','ArrowDown'].includes(e.key))return;
            e.preventDefault();
            const i=Number(handle.closest('.cat-row').dataset.index);
            commitMove(box,i,i+(e.key==='ArrowUp'?-1:1),true);
        });
        box.addEventListener('contextmenu',e=>{if(e.target.closest('.cat-grip'))e.preventDefault();});
    }
    document.addEventListener('keydown',e=>{if(e.key==='Escape')endDrag(false);});
    window.addEventListener('blur',()=>endDrag(false));
    window.addEventListener('resize',()=>endDrag(false));
    async function storeOrder(owner){
        const names=()=>owner.items.map(i=>i.name);
        const lookup=new Map(owner.items.map(i=>[i.name,i]));
        let confirmed=[...owner.savedOrder];
        try{
            while(state===owner){
                // 새 이동이 들어오면 이전 대기를 버리고 마지막 순서만 전송한다.
                const delay=latestDelay;
                await delay;
                if(delay!==latestDelay)continue;
                if(state!==owner)return false;
                const order=names();
                if(order.every((n,i)=>n===confirmed[i]))break;
                await api('/api/categories','POST',{action:'order',order,revision:owner.revision});
                owner.revision++;
                owner.savedOrder=confirmed=order;
            }
            return state===owner;
        }catch(e){
            if(state!==owner)return false;
            endDrag(false);
            busy=true;
            try{
                const latest=await api('/api/categories');
                if(state!==owner)return false;
                Object.assign(owner,latest);
                owner.savedOrder=names();
                error('순서 저장에 실패해 서버 목록을 다시 불러왔습니다. '+e.message);
            }catch{
                if(state!==owner)return false;
                owner.items=confirmed.map(n=>lookup.get(n));
                error('저장 결과를 확인할 수 없어 마지막 확인 순서로 되돌렸습니다. 연결 후 목록을 다시 열어 주세요.');
            }finally{busy=false;}
            categories=names();
            styles=new Map(owner.items.map(i=>[i.name,i]));
            if($('#catRows'))listing();
            return false;
        }
    }
    function listing(){
        endDrag(false);
        const box=$('#catRows');
        const rows=state.items.map(({name,icon,color},i)=>{
            if(!name.toLowerCase().includes(filter.toLowerCase()))return '';
            return `<div class="cat-row" data-index="${i}">
              <button type="button" class="cat-grip" aria-label="${esc(name)} 순서 이동" title="드래그 또는 키보드 위·아래 키로 이동" ${filter||state.items.length<2?'disabled':''}></button>
              <button class="cat-edit" data-act="edit" title="이름과 디자인 수정">${glyph(icon,color)}<span>${esc(name)}<small>거래 ${count(name)}건 · 규칙 ${rules(name)}개${state.locked.includes(name)?' · 기본 고정':''}</small></span></button>
              <button class="soft" data-act="edit">수정</button>
            </div>`;
        }).join('');
        box.innerHTML=rows||'<p>일치하는 카테고리가 없습니다.</p>';
    }
    async function openList(){
        if(orderTask)await orderTask;
        const area=$('#catArea');
        const response=await api('/api/categories');
        if(!area?.isConnected)return;
        state=response; state.savedOrder=state.items.map(i=>i.name);
        filter='';
        area.hidden=false;
        $('#catToggle').textContent='접기';
        $('#catToggle').setAttribute('aria-expanded','true');
        area.innerHTML=`<div class="cat-buttons">
            <button class="primary" id="catAdd">카테고리 추가</button>
            ${state.items.some(i=>i.name.replace(/\s/g,'')==='전기차충전')?'':'<button type="button" class="soft" id="catEV"><i class="cat-symbol cat-evcharge" aria-hidden="true"></i> 전기차 충전 추가</button>'}
            <button class="soft" id="catMove">일괄 변경</button>
            <button class="soft" id="catCopy">AI 목록 복사</button>
        </div><input id="catSearch" type="search" placeholder="카테고리 검색" aria-label="카테고리 검색">
        <p class="muted">왼쪽 점 6개를 잡고 끌어 순서를 바꾸세요. 검색 중에는 이동할 수 없어요.</p><span id="catPosition" role="status" aria-live="polite"></span><div id="catRows"></div>`;
        bindHandles($('#catRows'));
        
        $('#catSearch').oninput=e=>{filter=e.target.value.trim();listing();};
        listing();
    }
    function error(msg){
        const el=document.querySelector('#modal[open] .cat-error');
        if(el)el.textContent=msg;else toast(msg);
    }
    async function save(data){
        if(orderTask){
            const pending=orderTask;
            if(!await pending || state==null)return;
        }
        if(busy)return;
        busy=true;
        const pos=$('#catRows').scrollTop;
        const search=filter;
        const source=data.source;
        try {
            const result=await api('/api/categories','POST',{...data,revision:state.revision,count:count(source),rules:rules(source)});
            if($('#modal').open)$('#modal').close();
            const selected=sessionStorage.getItem('txCategory');
            if(selected===source&&['delete','edit'].includes(data.action))sessionStorage.setItem('txCategory',data.target||data.name);
            const latest=await api('/api/categories');
            state=latest; state.savedOrder=state.items.map(i=>i.name);
            categories=latest.items.map(i=>i.name);
            styles=new Map(latest.items.map(i=>[i.name,i]));
            if($('#catRows')&&view==='settings'){
                filter=data.action==='add'?'':search;
                $('#catSearch').value=filter;
                listing();
                $('#catRows').scrollTop=data.action==='add'?$('#catRows').scrollHeight:pos;
                if(data.action!=='order')await refreshRules();
            }
            if(data.action!=='order')toast(result.changed?`거래 ${result.changed}건의 분류를 변경했습니다.`:'저장했습니다.');
        }catch(e){error(e.message);}finally{busy=false;}
    }
    async function refreshRules(){
        const y=window.scrollY;
        const pos=$('#catRows').scrollTop, q=filter;
        await render();
        if(view!=='settings'||!$('#catArea'))return;
        await openList();
        if(!$('#catRows'))return;
        filter=q;$('#catSearch').value=q;listing();$('#catRows').scrollTop=pos;window.scrollTo(0,y);
    }
    function editor(item){
        const editing=!!item;
        const {name,icon,color}=item||{name:'',icon:'tag',color:state.palette[0]};
        const locked=state.locked.includes(name);
        const options=state.icons.map((k,i)=>`<button type="button" aria-label="${labels[i]}" title="${labels[i]}" data-icon="${k}" aria-pressed="${k===icon}">${glyph(k,color)}</button>`).join('');
        const colors=state.palette.map(c=>`<button type="button" data-fill="${c}" aria-label="${c}" style="background:${c}"></button>`).join('');
        modal(editing?'카테고리 수정':'카테고리 추가',`<form id="catForm">
          <label>이름<input name="name" required maxlength="24" placeholder="예시 · 반려동물 병원" value="${esc(name)}" ${locked?'readonly':''}></label>
          ${locked?'<p class="muted">자동 처리에 사용되어 이름과 삭제가 제한됩니다.</p>':''}
          <div class="cat-palette">${colors}<input type="color" name="color" aria-label="직접 색상 선택" value="${color}"></div>
          <div class="cat-icons">${options}</div>
          <div role="alert" class="cat-error"></div>
          <div class="actions">${editing&&!locked?'<button type="button" class="cat-delete" id="catDelete">삭제</button>':''}
          <button class="primary">저장</button></div></form>`);
        const form=$('#catForm'), picker=form.elements.color;
        const preview=()=>form.querySelectorAll('i').forEach(i=>i.style.color=picker.value);
        picker.oninput=preview;
        form.onclick=e=>{
            const b=e.target.closest('button');
            if(b?.dataset.fill){picker.value=b.dataset.fill;preview();}
            if(b?.dataset.icon)form.querySelectorAll('[data-icon]').forEach(el=>el.setAttribute('aria-pressed',el===b));
            if(b?.id==='catDelete')transfer(name,true);
        };
        form.onsubmit=e=>{
            e.preventDefault();
            const next=form.elements.name.value.trim().normalize('NFC');
            const body={action:editing?'edit':'add',source:name,name:next,color:picker.value,icon:form.querySelector('[aria-pressed=true]').dataset.icon};
            if(editing&&next!==name&&(count(name)||rules(name))&&!confirm(`‘${name}’ 거래 ${count(name)}건과 규칙 ${rules(name)}개의 이름도 ‘${next}’로 변경할까요?`))return;
            save(body);
        };
    }
    function transfer(source,del){
        const names=state.items.map(i=>i.name);
        modal(del?'카테고리 삭제':'거래 분류 일괄 변경',`<form id="catTransfer">
            <label>기존 분류<select id="catFrom" ${del?'disabled':''}>${options(names,source)}</select></label>
            <p class="note" id="catUsage"></p>
            <label>옮길 분류<select id="catTo" required></select></label>
            ${del?'<p>거래와 규칙을 모두 옮긴 후 기존 분류만 삭제합니다.</p>':'<label class="check"><input type="checkbox" id="catRules">자동 분류 규칙도 함께 변경</label><p>기존 카테고리는 유지됩니다.</p>'}
            <div role="alert" class="cat-error"></div><div class="actions"><button class="${del?'cat-delete':'primary'}">${del?'삭제':'일괄 변경'}</button></div></form>`);
        const from=$('#catFrom');
        from.onchange=()=>{
            const name=from.value;
            $('#catUsage').textContent=`전체 기간 · 거래 ${count(name)}건 · 규칙 ${rules(name)}개`;
            $('#catTo').innerHTML='<option value="">선택하세요</option>'+options(names.filter(n=>n!==name),'');
            if(del&&!count(name)&&!rules(name))$('#catTo').value='미분류';
        };
        from.onchange();
        $('#catTransfer').onsubmit=e=>{
            e.preventDefault();
            const name=from.value,target=$('#catTo').value,includeRules=del||$('#catRules').checked;
            const n=includeRules?rules(name):0;
            if(!del&&!count(name)&&!n)return error('변경할 거래나 규칙이 없습니다.');
            if(confirm(`전체 기간의 ‘${name}’ 거래 ${count(name)}건과 규칙 ${n}개를 ‘${target}’로 옮기고${del?' 기존 분류를 삭제할까요?':' 저장할까요?'}`))
                save({action:del?'delete':'move',source:name,target,includeRules});
        };
    }
    document.addEventListener('click',e=>{
        const b=e.target.closest('button');
        if(!b||busy||drag)return;
        if(b.id==='catToggle'){
            const area=$('#catArea');
            if(area.hidden)safe(openList);
            else{area.hidden=true;b.textContent='관리 열기';b.setAttribute('aria-expanded','false');}
        }
        if(!state)return;
        if(b.id==='catAdd')editor();
        if(b.id==='catEV'){
            editor();
            const form=$('#catForm');
            form.elements.name.value='전기차 충전';
            form.elements.color.value='#259b82';
            form.elements.color.dispatchEvent(new Event('input'));
            form.querySelector('[data-icon="evcharge"]').click();
        }
        if(b.id==='catMove')transfer(state.items[0].name,false);
        if(b.id==='catCopy'){
            const text=JSON.stringify(state.items.map(i=>i.name));
            safe(async()=>{
                try{await navigator.clipboard.writeText(text);toast('AI 프롬프트용 카테고리 목록을 복사했습니다.');}
                catch{modal('카테고리 목록 복사',`<textarea readonly id="catText">${esc(text)}</textarea>`);$('#catText').select();}
            });
        }
        const row=b.closest('.cat-row');
        if(!row)return;
        const index=Number(row.dataset.index),act=b.dataset.act;
        if(act==='edit')editor(state.items[index]);
        
    });
    return {init,label,panelHtml};
})();
