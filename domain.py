"""Notification normalization, with no remote model dependency."""
import calendar
import json
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

KST = ZoneInfo('Asia/Seoul')
CATEGORIES = '식비 카페 배달 편의점 마트 쇼핑 생활용품 교통 자동차 주유충전 주거 통신 공과금 의료 건강 교육 문화 여행 숙박 구독 디지털 의류 미용 반려동물 경조사 금융 기타 급여 상여 사업수입 이자 배당 기타수입 입금 계좌이체 카드대금 환불 제외 미분류'.split()
FLOWS = '수입 입금 지출 이체 카드대금정산 환불 제외 미확정'.split()
KEYS = 'payment_method card_company card_number card_label bank_name account_number transaction_type flow_type amount currency balance balance_currency merchant counterparty year date time installment is_overseas category subcategory category_reason category_confidence payment_provider funding_source'.split()
ALIASES = {k.replace('_',''): k for k in KEYS}

def decimal_value(v, positive=False):
    if isinstance(v, bool) or v is None:
        raise ValueError('금액이 없습니다.')
    try:
        d = Decimal(str(v))
    except InvalidOperation:
        raise ValueError('금액 형식이 올바르지 않습니다.')
    if not d.is_finite() or abs(d) > Decimal('1000000000000000') or (positive and d <= 0):
        raise ValueError('금액 범위를 확인하세요.')
    if d.as_tuple().exponent < -6:
        raise ValueError('금액 소수점은 최대 6자리입니다.')
    return str(d)

def timestamp(value):
    dt = datetime.fromisoformat(str(value).replace('Z','+00:00'))
    if dt.tzinfo is None:
        raise ValueError('received_at에는 시간대가 필요합니다.')
    return dt.astimezone(KST)

def parse_response(value):
    if isinstance(value, str):
        value = value.strip()
        if value.startswith('```'):
            value = re.sub(r'^```(?:json)?\s*|\s*```$', '', value)
        def pairs(items):
            out = {}
            for k,v in items:
                if k in out: raise ValueError('중복된 JSON 키가 있습니다.')
                out[k]=v
            return out
        value = json.loads(value, parse_float=Decimal, object_pairs_hook=pairs)
    if isinstance(value, list):
        if len(value) != 1:
            raise ValueError('한 요청에는 알림 한 건만 전송하세요.')
        value = value[0]
    if not isinstance(value, dict): raise ValueError('JSON 객체가 필요합니다.')
    result = {}
    for k,v in value.items():
        nk = ALIASES.get(k, k)
        if nk in result and result[nk] != v: raise ValueError('필드 값이 충돌합니다.')
        result[nk]=v
    return result

def normalize(value,raw,received,allowed_categories=CATEGORIES):
    has_raw = bool(raw)
    d = parse_response(value)
    from ledger_deposit import generic,receipt
    if raw and d.get('flow_type') not in ('수입','이체','환불'):
        plain=receipt(raw)
        if plain:
            plain['bank_name']=plain['bank_name'] or d.get('bank_name')
            d=plain
    method = d.get('payment_method')
    if method not in ['카드','계좌','간편결제']: raise ValueError('거래 수단을 확인하세요.')
    kind = d.get('transaction_type')
    allowed = ['입금','출금','기타'] if method == '계좌' else ['승인','취소','부분취소','거절','기타']
    if kind not in allowed: raise ValueError('거래 종류를 확인하세요.')
    for k in ['merchant','counterparty','category_reason','subcategory','card_company','bank_name','card_label','payment_provider','funding_source']:
        if d.get(k) is not None and (not isinstance(d[k],str) or len(d[k])>500):
            raise ValueError('문자열 필드를 확인하세요.')
    for k in ['card_number','account_number']:
        if d.get(k) is not None and (not isinstance(d[k],str) or len(d[k])>80): raise ValueError('번호는 문자열이어야 합니다.')
    if method == '간편결제':
        if '카드 간편결제' in raw or (not has_raw and d.get('funding_source')=='카드 간편결제'): return None, '네이버페이 카드 간편결제는 카드사 알림으로 등록합니다.'
        funding=raw if has_raw else str(d.get('funding_source') or '')
        if not re.search(r'포인트\s*[•·ㆍ・/]\s*머니',funding) or (not has_raw and d.get('payment_provider')!='네이버페이'):
            raise ValueError('네이버페이 포인트·머니 결제인지 확인이 필요합니다.')
        d['payment_provider']='네이버페이'
        d['funding_source']='포인트·머니'
    if kind in ['기타','거절']: return None, '실제 완료 거래가 아닙니다.'
    amount = decimal_value(d.get('amount'), True)
    currency = d.get('currency')
    if not isinstance(currency,str) or not re.fullmatch('[A-Z]{3}',currency): raise ValueError('통화를 확인하세요.')
    if currency in ['KRW','JPY'] and Decimal(amount) != Decimal(amount).to_integral(): raise ValueError('통화의 소수 금액을 확인하세요.')
    reasons=[]
    from ledger_amount import verify
    amount,currency=verify(d,raw,amount,currency,reasons)
    # Evidence check is bank-independent; ambiguous mismatches remain in the inbox.
    numbers = [Decimal(x.replace(',','')) for x in re.findall(r'(?<![\d])\d[\d,]*(?:\.\d+)?',raw)]
    if has_raw and Decimal(amount) not in numbers: reasons.append('등록 금액을 알림 원문에서 찾지 못했습니다.')
    if method == '카드':
        d['balance']=d['balance_currency']=None
        flow = '지출' if kind=='승인' else '환불'
    elif method == '간편결제':
        flow = '지출' if kind=='승인' else '환불'
    else:
        flow=d.get('flow_type','미확정')
        if generic(d,raw,amount,flow) and '입금' in allowed_categories:
            flow='입금'
            d.update(category='입금',category_reason='계좌 입금으로 확인했습니다. 수입 합계에는 포함하지 않습니다.',category_confidence='높음')
        elif flow=='입금':
            flow='미확정'
        if flow not in FLOWS: raise ValueError('수입·지출 구분을 확인하세요.')
        if flow=='제외': flow='미확정'; reasons.append('분석 결과에서 제외한 계좌 거래입니다.')
        if flow=='수입' and kind!='입금' or flow=='지출' and kind!='출금' or flow=='환불' and kind!='입금' or flow=='카드대금정산' and kind!='출금':
            flow='미확정'; reasons.append('입출금 방향과 수입·지출 구분이 맞지 않습니다.')
        if d.get('balance') is not None:
            if has_raw and '잔액' not in raw: d['balance']=None; d['balance_currency']=None; reasons.append('원문에 잔액 표시가 없습니다.')
            else: d['balance']=decimal_value(d['balance'])
    cat=d.get('category')
    if cat not in allowed_categories: cat='미분류'; reasons.append('사용자 목록에 없는 카테고리입니다.')
    if flow=='미확정':
        cat='미분류'
        reasons.append('입출금 목적이 불분명합니다.')
    if cat=='미분류': d['category_confidence']='낮음'; reasons.append('카테고리를 특정하지 못했습니다.')
    if flow=='이체': cat='계좌이체'
    if flow=='카드대금정산': cat='카드대금'
    # Never infer the notification's missing date from another event.
    basis='알림 원문' if has_raw else 'AI 추출 일시'
    date=d.get('date'); time=d.get('time')
    if method=='간편결제': date=time=None
    if has_raw and date and date not in raw:
        # Accept MM/DD zero padding only when month/day evidence exists.
        m,day = map(int,date.split('/'))
        if not re.search(rf'(?<!\d)0?{m}/0?{day}(?!\d)',raw): date=None; reasons.append('분석한 날짜가 원문과 다릅니다.')
    if not date:
        occurred=received
        basis='알림 수신 시각' if has_raw else '서버 수신 시각'
    else:
        m,day=map(int,date.split('/'))
        yr=d.get('year')
        if not isinstance(yr,int) or (has_raw and not re.search(rf'(?<!\d){yr}(?!\d)',raw)):
            candidates=[]
            for y in [received.year-1,received.year,received.year+1]:
                try: candidates.append(datetime(y,m,day,tzinfo=KST))
                except ValueError: pass
            if not candidates: raise ValueError('유효하지 않은 날짜입니다.')
            yr=min(candidates,key=lambda x:abs((x.date()-received.date()).days)).year
            basis='연도 추정'
        if has_raw and time:
            hh,mm=map(int,time.split(':'))
            if not re.search(rf'(?<!\d)0?{hh}:{mm:02}(?!\d)',raw):
                time=None; reasons.append('분석한 시각이 원문과 다릅니다.')
        h,minute=map(int,(time or '00:00').split(':'))
        occurred=datetime(yr,m,day,h,minute,tzinfo=KST)
        if not time: basis='시각 미상'
    review=bool(reasons)
    d.pop('review_reasons',None)
    if review:d['review_reasons']=reasons
    d.update(amount=amount, currency=currency, category=cat, flow_type=flow)
    return {'data':d,'occurred':occurred.isoformat(),'time_basis':basis,'amount':amount,'currency':currency,'flow':flow,'category':cat,'merchant':d.get('merchant') or d.get('counterparty') or '거래처 미상','review':int(review)}, None

def dump(value):
    return json.dumps(value,ensure_ascii=False,default=str,separators=(',',':'))
