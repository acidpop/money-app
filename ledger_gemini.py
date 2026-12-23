"""Only protocol constants and local placeholder IDs cross the network boundary."""
import json,re
import requests
from domain import CATEGORIES, FLOWS

MODEL='gemini-3.1-flash-lite'
URL='https://generativelanguage.googleapis.com/v1beta/models/'+MODEL+':generateContent'
SCHEMA="""CREATE TABLE IF NOT EXISTS ledger_gemini_settings(
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  secret TEXT, active INTEGER NOT NULL DEFAULT 0, daily INTEGER NOT NULL DEFAULT 100,
  used INTEGER NOT NULL DEFAULT 0, day TEXT NOT NULL DEFAULT '')"""

class GeminiError(Exception):pass

def profile(conn,uid):
    return conn.execute('SELECT * FROM ledger_gemini_settings WHERE user_id=?',(uid,)).fetchone()

# Literal input never forms part of a transmitted label, even for malformed alerts.
HINTS=[
 ('커피전문점',r'커피|스타벅스|이디야|카페|coffee|starbucks'),('편의점',r'씨유|^CU|GS25|세븐일레븐|이마트24'),
 ('주유소',r'주유소|오일뱅크|주유충전'),('전기차충전',r'전기차.?충전|슈퍼차저|차지비|에버온|supercharger'),
 ('온라인몰',r'aliexp|쿠팡|G마켓|11번가|쇼핑몰|아마존|amazon'),('음식점',r'케이에프씨|KFC|팥죽|식당|버거|국밥|김밥|분식|치킨|피자|식품|한식'),
 ('디지털서비스',r'APPLE|넷플릭스|유튜브|spotify|netflix|구독'),('대중교통',r'택시|버스|지하철|철도'),
 ('주차장',r'주차장|주차료'),('종합마트',r'이마트|홈플러스|롯데마트|코스트코'),('배달앱',r'배달의민족|배민|요기요|쿠팡이츠'),
 ('숙박시설',r'호텔|리조트|숙박'),('결제대행',r'네이버페이|카카오페이|토스페이')]
NUMBER=r'(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]{1,6})?'
UNITS=r'(?:USD|JPY|EUR|CNY|KRW|GBP|HKD|AUD|CAD|THB|SGD|VND|US\$)'
TOKEN=re.compile('|'.join('(?P<'+k+'>'+v+')' for k,v in [
 ('url',r'(?:https?://|www\.)?\S+\.(?:com|kr)/\S+'),
 ('title',r'입출금내역\s*알림|결제\s*수단'),
 ('pay',r'네이버페이\s*포인트\s*[•·ㆍ・/]\s*머니'),
 ('label',r'현대\s*네이버'),
 ('card',r'(?:KB국민|국민|현대|하나|신한|삼성|롯데|우리|농협|NH농협|BC|비씨|카카오뱅크|기업)카드'),
 ('bank',r'(?:IBK기업|기업|하나|신한|우리|KB국민|국민|NH농협|농협|토스|카카오|케이)(?:은행|뱅크)'),
 ('kind',r'부분취소|승인거절|승인취소|결제\s*취소|승인|취소|거절|입금|출금|결제\s*되었습니다'),
 ('field',r'누적|잔액|한도|일시불|해외|할부|급여|월급|환불|이체|인증|예정|광고'),
 ('install',r'\d{1,2}\s*개월'),('date',r'\d{1,2}/\d{1,2}'),('time',r'\d{1,2}:\d\d'),
 ('money',r'(?<![\d.,])(?:'+NUMBER+r'\s*(?:원|\(?\s*'+UNITS+r'\s*\)?)|'+UNITS+r'\s*'+NUMBER+r')'),
 ('account',r'[0-9*]+(?:-[0-9*]+){1,}|\(\d{4}\)'),
 ('holder',r'[가-힣*]{2,5}\s*님'),('digits',r'\d{4}(?!\d)')
]),re.I)
TAGS={'card':'카드사','bank':'은행','title':'제목','label':'카드상품','kind':'종류','pay':'포인트결제','account':'계좌번호','digits':'번호','date':'날짜','time':'시각','money':'금액','holder':'회원','url':'링크','install':'할부기간','word':'텍스트'}
FIXED=set('누적 잔액 한도 일시불 해외 할부 급여 월급 환불 이체 인증 예정 광고 부분취소 승인거절 승인취소 결제취소 승인 취소 거절 입금 출금 결제되었습니다'.split())
def tokenize(raw,source):
    slots={}; tokens=[]
    def add(kind,val):
        val=val.strip(' ,\r\n\t[]:/=·→')
        if not val:return
        if kind=='word':
            val=re.sub(r'에서$|^A\s+','',val).strip()
            if not re.search(r'[가-힣a-zA-Z0-9]',val):return
        ident='t'+str(len(slots))
        label=TAGS.get(kind,'항목')
        if kind in ('kind','field'):
            term=re.sub(r'\s','',val)
            label=term if term in FIXED else '항목'
        if kind=='word':
            label=next((hint for hint,pat in HINTS if re.search(pat,val,re.I)),label)
        slots[ident]=(kind,val)
        tokens.append(ident+'='+label)
    data=(source+'\n' if source else '')+raw
    if re.search(r'포인트\s*[•·ㆍ・/]\s*머니',data) and '네이버페이' in data:
        data=re.sub(r'^네이버페이\s+','',data.strip())
    end=0
    for m in TOKEN.finditer(data):
        add('word',data[end:m.start()])
        add(m.lastgroup,m[0])
        end=m.end()
    add('word',data[end:])
    return slots,tokens

def restore(answer,slots,raw,names):
    def get(field,kind):
        k,val=slots.get(answer.get(field),('',None))
        return val if k==kind else None
    method=answer['method']
    kind=answer['kind']
    if kind in ('거절','기타'):return dict(payment_method=method,transaction_type=kind)
    val=get('amount','money')
    if not val:raise GeminiError('거래 금액을 찾지 못했습니다. 수신함에서 확인하세요.')
    i=int(answer['amount'][1:])
    if slots.get('t'+str(i-1),('',''))[1] in ('잔액','한도','누적'):
        raise GeminiError('누적 금액 또는 잔액을 거래 금액으로 선택했습니다.')
    def money(v):
        unit=re.search(UNITS,v,re.I)
        return re.search(NUMBER,v)[0].replace(',',''),(unit[0].upper().replace('US$','USD') if unit else 'KRW')
    amount,currency=money(val)
    def first(key):
        return next((v for k,v in slots.values() if k==key),None)
    who=get('party','word')
    date=first('date')
    clock=first('time')
    category=answer.get('category')
    if category not in names:category='미분류'
    if method in ('카드','간편결제') and (not who or not any(re.search(pat,who,re.I) for _,pat in HINTS) or '네이버페이'==who):
        category='미분류'
    if method=='계좌' and kind not in ('입금','출금'):raise GeminiError('입출금 방향이 불분명합니다.')
    if kind in ('입금','출금') and kind not in raw:raise GeminiError('원문과 입출금 방향이 다릅니다.')
    if kind in ('승인','취소','부분취소') and ('취소' in raw)!=('취소' in kind):
        raise GeminiError('원문의 승인·취소 구분을 확인하세요.')
    if method=='카드' and first('pay'):raise GeminiError('포인트 결제 수단을 확인하세요.')
    if category=='주유충전' and who and re.search('전기차|차지비|슈퍼차저',who):
        category=next((n for n in names if n.replace(' ','') in ('충전','전기차충전','EV충전')),category)
    result=dict(payment_method=method,transaction_type=kind,amount=amount,currency=currency,
        date=date,time=clock,year=None,category=category,category_confidence='보통' if category!='미분류' else '낮음',
        category_reason='Gemini가 알림 구조와 업종 단서로 분류했습니다.')
    if method=='계좌':
        result.update(counterparty=who,bank_name=first('bank'),account_number=first('account'),flow_type=answer.get('flow','미확정'))
        balance=get('balance','money')
        if balance and answer['balance']!=answer['amount'] and slots.get('t'+str(int(answer['balance'][1:])-1),('',''))[1]=='잔액':
            result['balance'],result['balance_currency']=money(balance)
    elif method=='카드':
        installment=first('install')
        result.update(merchant=who,card_company=first('card'),card_label=first('label'),card_number=first('digits'),
            installment=int(re.search(r'\d+',installment)[0]) if installment else 0 if '일시불' in raw else None,
            is_overseas='해외' in raw or currency!='KRW')
    else:
        result.update(merchant=who,payment_provider='네이버페이',funding_source='포인트·머니')
    return result

def analyze(key,raw,source,names,meter):
    slots,tokens=tokenize(raw,source)
    def choices(seq):return {'type':'STRING','enum':list(dict.fromkeys(seq))}
    amounts=['none']+[k for k,(typ,v) in slots.items() if typ=='money']
    parties=['none']+[k for k,(typ,v) in slots.items() if typ=='word']
    props={'method':choices(['카드','계좌','간편결제']),'kind':choices(['입금','출금','승인','취소','부분취소','거절','기타']),
           'amount':choices(amounts),'balance':choices(amounts),'party':choices(parties),'category':choices(CATEGORIES),'flow':choices(FLOWS)}
    prompt=('한국어 알림의 가상 필드 순서를 분석한다. 숫자나 이름 대신 주어진 t번호를 선택한다. '
            'amount는 이번 거래 금액, balance는 계좌 잔액만, party는 가맹점 또는 입출금 상대 텍스트의 ID. 없으면 none. '
            '누적, 잔액, 한도 다음 금액은 amount로 선택하지 않는다. 포인트결제는 간편결제, 카드상품은 카드다. '
            '승인취소는 취소, 결제되었습니다는 승인. 계좌 입출금 목적 불명이면 미확정, 미분류. '
            '커피전문점은 카페, 음식점은 식비, 온라인몰은 쇼핑, 결제대행 또는 단서가 없으면 미분류. '
            '광고나 예정은 기타. 가상 필드: '+' '.join(tokens))
    body={'contents':[{'role':'user','parts':[{'text':prompt}]}],
          'generationConfig':{'responseMimeType':'application/json','maxOutputTokens':2048,
            'responseSchema':{'type':'OBJECT','properties':props,'required':list(props)}}}
    try:
        r=requests.post(URL,headers={'x-goog-api-key':key},json=body,timeout=(3,15),allow_redirects=False)
        if r.status_code==429:raise GeminiError('Gemini 요청 한도를 초과했습니다. AI Studio에서 할당량을 확인하세요.')
        if r.status_code in (400,401,403,404):raise GeminiError('Gemini API 키, 프로젝트 권한 및 모델 사용 가능 여부를 확인하세요. HTTP '+str(r.status_code))
        if r.status_code!=200:raise GeminiError('Gemini 요청 실패 HTTP '+str(r.status_code))
        data=r.json()
        meta=data.get('usageMetadata') or {}
        if 'promptTokenCount' in meta and 'candidatesTokenCount' in meta:
            meter['usage']={'input_tokens':meta['promptTokenCount'],'output_tokens':meta['candidatesTokenCount']+meta.get('thoughtsTokenCount',0),
                            'input_tokens_details':{'cached_tokens':meta.get('cachedContentTokenCount',0)}}
        candidate=data['candidates'][0]
        if candidate.get('finishReason')!='STOP':raise GeminiError('Gemini 분석이 중단되었습니다.')
        answer=json.loads(''.join(p.get('text','') for p in candidate['content']['parts'] if not p.get('thought')))
        if not all(answer[k] in spec['enum'] for k,spec in props.items()):raise ValueError
        return restore(answer,slots,raw,names)
    except requests.RequestException:
        raise GeminiError('Gemini 연결 실패 또는 시간 초과') from None
    except (KeyError,ValueError,TypeError,AttributeError,IndexError):
        raise GeminiError('Gemini 응답을 확인할 수 없습니다.') from None
