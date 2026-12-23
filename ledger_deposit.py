"""Read explicit completed deposit receipts with an unambiguous amount and balance."""
import re
from decimal import Decimal
from datetime import datetime
WON=r'(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)'
BANK=re.compile(
    r'(?:(?P<bank>[A-Za-z가-힣]{1,18}(?:은행|뱅크))\s+)?(?:입출금내역\s*알림\s*)?'
    r'\[입금\]\s*(?P<amount>'+WON+r')\s*원\s+(?P<who>[가-힣*]{2,6})\s+'
    r'(?P<account>[0-9*-]{6,28})\s+(?P<date>\d{1,2}/\d{1,2})\s+(?P<time>\d{1,2}:\d{2})'
    r'\s*/?\s*잔액\s*(?P<balance>'+WON+r')\s*원')
PURPOSE=re.compile(r'급여|월급|상여|환불|환급|취소|이자|배당|인증|대출|캐시백|카드|이체|예정|수수료|정산|적금')

def receipt(raw,source=''):
    match=BANK.fullmatch(raw.strip())
    if not match:return None
    m=match.groupdict()
    if '*' not in m['account'] or PURPOSE.search(m['who']):return None
    amount=int(m['amount'].replace(',',''))
    if not 1<amount<=10**15:return None
    try:
        stamp=datetime.strptime('2000/'+m['date']+' '+m['time'],'%Y/%m/%d %H:%M')
    except ValueError:return None
    bank=m['bank'] or (source if re.fullmatch(r'[A-Za-z가-힣]{1,18}(?:은행|뱅크)',source) else None)
    return dict(payment_method='계좌',bank_name=bank,account_number=m['account'],
                transaction_type='입금',amount=amount,currency='KRW',counterparty=m['who'],
                balance=int(m['balance'].replace(',','')),balance_currency='KRW',
                date=stamp.strftime('%m/%d'),time=stamp.strftime('%H:%M'),year=None,
                category='입금',flow_type='입금',category_confidence='높음',
                category_reason='입금 표시와 거래 금액을 원문에서 확인했습니다. 수입 합계에는 포함하지 않습니다.')

def generic(d,raw,amount,flow):
    if d.get('transaction_type')!='입금' or flow not in (None,'미확정','입금'):return False
    if d.get('category') not in (None,'입금','미분류','기타'):return False
    if d.get('currency')!='KRW' or Decimal(amount)<=1 or PURPOSE.search(str(d.get('counterparty') or '')):return False
    if not raw:return True
    m=re.search(r'(?:\[입금\]|(?<![가-힣])입금)\s*('+WON+r')\s*원',raw)
    return bool(m and not PURPOSE.search(raw) and Decimal(m[1].replace(',',''))==Decimal(amount)
                and not re.search(r'출금\]?\s*[0-9]',raw))
