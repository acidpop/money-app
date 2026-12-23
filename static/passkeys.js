'use strict';
const pkButton = document.getElementById('pkLogin');
const passkeyOrigin = pkButton.dataset.origin;
const canUseKey = () => window.isSecureContext && window.PublicKeyCredential &&
    navigator.credentials && location.origin === passkeyOrigin;
pkButton.hidden = !canUseKey();

function pkEncode(buffer) {
    return btoa(Array.from(new Uint8Array(buffer), b => String.fromCharCode(b)).join(''))
        .replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');
}
function pkDecode(text) {
    return Uint8Array.from(atob(text.replace(/-/g,'+').replace(/_/g,'/')), c => c.charCodeAt(0));
}
async function keyCeremony(kind, fields) {
    const path = '/api/passkeys/' + kind;
    const options = await api(path+'/options','POST',fields);
    options.challenge = pkDecode(options.challenge);
    if (options.user) options.user.id = pkDecode(options.user.id);
    for (const item of options.excludeCredentials || []) item.id = pkDecode(item.id);
    let key;
    try {
        key = await navigator.credentials[kind==='register'?'create':'get']({publicKey:options});
    } catch (err) {
        if (err.name==='InvalidStateError') throw Error('이미 등록된 패스키입니다.');
        if (err.name==='NotAllowedError') throw Error('인증을 취소했거나 사용할 패스키가 없습니다.');
        throw Error('패스키 인증에 실패했습니다. 기기 설정과 접속 주소를 확인하세요.');
    }
    const response = {};
    for (const field of ['clientDataJSON','attestationObject','authenticatorData','signature','userHandle']) {
        if (key.response[field]) response[field]=pkEncode(key.response[field]);
    }
    await api(path+'/verify','POST',{id:key.id,rawId:pkEncode(key.rawId),type:key.type,response});
}

function keyPanel(keys) {
    const rows = keys.map(k => `<div class="pk-row"><div><b>${esc(k.label)}</b>
        <br><small>등록 ${esc(k.created.slice(0,10))} · ${k.last_used?'최근 사용 '+esc(k.last_used.slice(0,10)):'사용 전'}</small></div>
        <button class="soft" data-pk-remove="${k.id}" aria-label="${esc(k.label)} 삭제">삭제</button></div>`).join('');
    return panel('패스키', `<p class="muted">Face ID, Touch ID 또는 기기 잠금 해제로 로그인합니다. 패스키 로그인 시 OTP 입력은 생략됩니다.</p>
        ${rows}${canUseKey()?'<button class="soft" id="pkAdd"><i class="ledger-icon ri-add-line" aria-hidden="true"></i> 패스키 등록</button>':'<small>등록하려면 지원 브라우저에서 '+esc(passkeyOrigin)+'에 접속하세요.</small>'}`);
}
document.addEventListener('click', e => {
    const btn = e.target.closest('button');
    if (!btn) return;
    if (btn.id==='pkLogin') safe(async()=>{
        btn.disabled=true;
        try {
            await keyCeremony('login',{});
            $('#loginForm').reset();
            await sessionLoad();
            await render();
        } finally { btn.disabled=false; }
    });
    if (btn.id==='pkAdd') formModal('패스키 등록',
        '<label>패스키 이름<input name="label" maxlength="40" value="내 패스키" required></label>'+authFields()+'<div class="pk-error" role="alert"></div>'+
        '<p class="muted">OTP 사용자는 새로 표시된 번호를 입력하세요. 등록 후에는 패스키만으로 로그인할 수 있습니다.</p>',
        async b=>{
            await keyCeremony('register',b);
            $('#modal').close();
            toast('패스키를 등록했습니다.');
            await render();
        },'등록');
    if (btn.dataset.pkRemove) formModal('패스키 삭제',
        '<p>동기화된 모든 기기에서 이 패스키로 로그인할 수 없게 됩니다. 다른 로그인 세션도 종료됩니다.</p>'+authFields()+'<div class="pk-error" role="alert"></div>',
        async b=>{
            await api('/api/passkeys/'+btn.dataset.pkRemove,'DELETE',b);
            $('#modal').close();
            toast('패스키 등록을 해제했습니다.');
            await render();
        },'삭제');
});
