'use strict';
const moneyAppearance = (() => {
    const themes = [
        ['light', '라이트'],
        ['apple-light', '애플 라이트'],
        ['dark', '포레스트 다크'],
        ['onyx', '오닉스 다크'],
        ['vscode', 'VS Code 다크'],
        ['denim', '스모크드 인디고 데님'],
        ['apple', '애플 다크']
    ];
    const read = key => { try { return localStorage.getItem(key); } catch { return null; } };
    const save = (key, value) => { try { localStorage.setItem(key,value); } catch { /* Session only */ } };
    const initial = read('theme') || 'light';
    let active, account;
    const keyFor = name => 'money.appearance.'+name;
    function apply(id) {
        
        const [value,title] = themes.find(t=>t[0]===id) || themes[0];
        active = value;
        document.body.classList.toggle('dark', !['light','apple-light'].includes(value));
        for(const theme of ['vscode','onyx','denim','apple','apple-light']){
            document.body.classList.toggle(theme,value===theme);
        }
        const meta = document.querySelector('meta[name="theme-color"]');
        if(meta) meta.content = {light:'#163b32',dark:'#191f23',vscode:'#1e1e1e',onyx:'#131315',denim:'#0b0e14',apple:'#000000','apple-light':'#f2f2f7'}[value];
        const shortcut = document.getElementById('themeButton');
        if(shortcut){
            shortcut.textContent = title;
            shortcut.title = '테마 변경';
            shortcut.setAttribute('aria-label','테마 변경 · '+title);
            shortcut.setAttribute('aria-haspopup','dialog');
        }
        document.querySelectorAll('[data-appearance]').forEach(b=>{
            b.setAttribute('aria-pressed', String(b.dataset.appearance===value));
        });
    }
    function load(name){
        account=name;
        if(name && !read('money.originalTheme')) save('money.originalTheme',initial);
        if(name) apply(read(keyFor(name)) || read('money.originalTheme') || initial);
    }
    function choices(){
        const bars=[34,62,48,82,55,68,94,74].map(h=>`<i style="height:${h}%"></i>`).join('');
        return `<div class="am-choices" role="group" aria-label="화면 테마">${themes.map(([id,name])=>
          `<button type="button" data-appearance="${id}" aria-pressed="${id===active}">
            <span class="am-preview" aria-hidden="true">
              <span class="am-rail"><i></i><i></i><i></i><i></i></span>
              <span class="am-sample"><i></i><i></i><span>${bars}</span></span>
            </span>
            <span class="am-name">${name}<span aria-hidden="true"><i class="ledger-icon ri-check-line" aria-hidden="true"></i></span></span>
          </button>`).join('')}</div>`;
    }
    function settings(){
        return `<section class="panel am-appearance"><h3>화면 테마</h3>${choices()}</section>`;
    }
    function open(){
        modal('화면 테마',choices());
        document.querySelector('#modal [aria-pressed="true"]')?.focus();
    }
    document.addEventListener('click',e=>{
        const b=e.target.closest('[data-appearance]');
        if(!b) return;
        apply(b.dataset.appearance);
        if(account) save(keyFor(account),active);
        save('theme',active);
    });
    apply(initial);
    return {load,settings,open};
})();
