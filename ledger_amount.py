"""Keep the decimal point in foreign card alerts. Do not guess from unlabeled numbers."""
import re
from decimal import Decimal

class AmbiguousUSD(ValueError):pass

NUM=r'(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]{1,2})?'
UNIT=r'(?:\(\s*USD\s*\)|USD|US\$)'
PATTERN=re.compile(r'(?<![0-9.,:/])(?P<post>'+NUM+r')\s*'+UNIT+r'(?![A-Za-z])|(?<![A-Za-z])(?:USD|US\$)\s*(?P<pre>'+NUM+r')(?![0-9.,:/])',re.I)
SKIP=re.compile(r'(?:잔액|누적|한도|수수료|잔여|잔고|balance|fee)\s*[:：]?\s*$',re.I)
def usd_evidence(raw):
    candidates=[]
    for m in PATTERN.finditer(raw or ''):
        if SKIP.search(raw[max(0,m.start()-16):m.start()]):continue
        if re.match(r'\s*(?:원|KRW|EUR|JPY|CNY)',raw[m.end():],re.I):continue
        amount=Decimal((m['post'] or m['pre']).replace(',',''))
        if 0<amount<=10**15:candidates.append(amount)
    return sorted(set(candidates))

def verify(d,raw,amount,currency,reasons):
    if not raw or d.get('payment_method')!='카드':return amount,currency
    candidates=usd_evidence(raw)
    if not candidates:return amount,currency
    if len(candidates)>1:
        if currency!='USD' or Decimal(amount) not in candidates:
            raise AmbiguousUSD('원문에 달러 금액이 여러 개 있어 결제 금액을 확인해야 합니다.')
        reasons.append('원문에 달러 금액이 여러 개 있습니다.')
        return amount,currency
    original=candidates[0]
    if currency!='USD' and re.search(r'[0-9]\s*(?:원|EUR|JPY|CNY|KRW)',raw,re.I):
        reasons.append('원문에 여러 통화가 있어 실제 결제 통화를 확인해야 합니다.')
        return amount,currency
    if currency!='USD' or Decimal(amount)!=original:
        reasons.append(f'AI 금액 {amount} {currency}와 달라 원문의 {original:.2f} USD를 적용했습니다.')
        d['ai_amount_before_correction']={'amount':amount,'currency':currency}
    return format(original,'.2f'),'USD'
