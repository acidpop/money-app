(() => {
    'use strict';
    function koreanWon(amount) {
        const groups = [];
        const digits = '영일이삼사오육칠팔구';
        const small = ['', '십', '백', '천'];
        const large = ['', '만', '억', '조'];
        for (let i = 0; amount > 0; i++, amount = Math.floor(amount / 10000)) {
            let block = amount % 10000;
            if (!block) continue;
            let text = '';
            for (let j = 0; block; j++, block = Math.floor(block / 10)) {
                const n = block % 10;
                if (n) text = (n === 1 && j > 0 ? '' : digits[n]) + small[j] + text;
            }
            if (i === 1 && text === '일') text = '';
            groups.unshift(text + large[i]);
        }
        return groups.join(' ') + '원';
    }

    function update(input) {
        if (!input.matches('#budgetForm input[name="amount"]')) return;
        const output = input.form.querySelector('#budgetKorean');
        if (!output) return;
        const amount = input.valueAsNumber;
        output.textContent = input.value === '' ? '' :
            !Number.isSafeInteger(amount) || amount < 1 || amount > 1e15
                ? '1원 이상 1,000조원 이하의 정수를 입력하세요.'
                : koreanWon(amount);
    }
    document.addEventListener('input', event => update(event.target));
    document.addEventListener('change', event => update(event.target));
})();
