import json
from unittest.mock import Mock,patch
from test_ai_new import env,setup,login,reply,sample,KEY
from test_retry_add import retry
from ledger_gemini import URL,analyze,GeminiError
import pytest
import secrets
K='test.'+secrets.token_hex(16)
raw='현대카드\n홍길동 님, 현대 네이버 승인 8,500원 일시불, 12/20 11:30 케이에프씨샘플점 누적3,000,000원'
def response(**kw):
    obj=dict(method='카드',kind='승인',party='t8',amount='t4',category='식비',balance='none',flow='지출')
    obj.update(kw)
    ret=Mock(status_code=200)
    ret.json.return_value=dict(candidates=[dict(finishReason='STOP',content=dict(parts=[dict(text=json.dumps(obj))]))],usageMetadata=dict(promptTokenCount=220,candidatesTokenCount=70,thoughtsTokenCount=9))
    return ret

def test_gem_lifecycle(env):
    c,t,s,r=setup(env)
    assert s().json['mode']=='openai'
    assert s(mode='gemini',key='').status_code==400
    assert s(mode='gemini',key=KEY).status_code==400
    assert s(mode='gemini',key=K,consent=False).status_code==400
    cfg=s(mode='gemini',key=K,daily=1)
    assert cfg.json['mode']=='gemini' and K not in cfg.text
    other,_=login(env[0],'bob')
    assert not other.get('/api/ledger-ai').json['configured']['gemini']
    assert env[2].decrypt(env[1].execute('select secret from ledger_gemini_settings').fetchone()[0].encode()).decode()==K
    with patch('ledger_gemini.requests.post',return_value=response()) as post:
        assert r(raw).json['status']=='saved'
        assert r(raw).json['duplicate']
        assert r(raw,event='event-222').json['status']=='invalid'
        assert post.call_count==1
        assert post.call_args.args[0]==URL
        assert post.call_args.kwargs['headers']=={'x-goog-api-key':K}
        data=json.dumps(post.call_args.kwargs['json'],ensure_ascii=False)
        for term in ['홍길동','현대카드','8,500','8500','3,000,000','샘플점','11:30',K,KEY]:assert term not in data
    tx=c.get('/api/transactions').json['items'][0]
    assert (tx['amount'],tx['merchant'],tx['category'])==('8500','케이에프씨샘플점','식비')
    stats=c.get('/api/ledger-ai').json['usage']['today']
    assert stats['calls']==1 and stats['outputs']==79 and stats['usd'] is None
    assert s(mode='openai',key='').json['used']==0
    with patch('ledger_ai.requests.post',return_value=reply(sample())) as p:
        assert r(event='openai-0001').json['status']=='saved'
        assert p.call_args.kwargs['headers']=={'Authorization':'Bearer '+KEY}
    assert s(mode='gemini',key='').json['used']==1
    assert all(s(mode='iphone').json['configured'].values())
    assert r(raw,event='event-555').status_code==409

def test_gem_reanalyze(env):
    c,t,s,r=setup(env);s(mode='gemini',key=K)
    with patch('ledger_gemini.requests.post',side_effect=[Mock(status_code=429),response()]) as p:
        res=r(raw).json
        assert res['status']=='invalid' and '한도' in res['message']
        assert p.call_count==1
        assert retry(c,res['id']).json['status']=='saved'
        assert p.call_count==2
    assert c.get('/api/ledger-ai').json['usage']['today']['failed']==1

def test_gem_anon():
    cases=[
        ('KB국민카드0001 해외승인 홍*동님 11.00(USD) 12/20 13:00 =A www aliexp e.kbcard.com/paydetail',
          dict(category='쇼핑',amount='t5'),['0001','홍*동','aliexp','11.00','kbcard'], '11.00'),
        ('하나은행 출금 100,000원 홍길동 잔액 1,000,007원 12/21 08:14 000-******-00003',
          dict(method='계좌',kind='출금',category='미분류',flow='미확정',amount='t2',balance='t5',party='t3'),['홍길동','00003','하나은행','100,000','1,000,007'],'100000'),
        ('네이버페이 이디야커피 예시지점에서 4,500원 결제 되었습니다. (결제 수단: 네이버페이 포인트•머니)',
          dict(method='간편결제',category='카페',amount='t1',party='t0'),['이디야커피','예시','4,500'],'4500')]
    for text,params,hidden,num in cases:
        with patch('ledger_gemini.requests.post',return_value=response(**params)) as post:
            d=analyze(K,text,'',['비공개이름','쇼핑','카페','미분류'],{})
            assert d['amount']==num
            data=json.dumps(post.call_args.kwargs['json'],ensure_ascii=False)
            for item in hidden+['비공개이름']:assert item not in data
            if num=='100000':assert d['balance']=='1000007'
    with patch('ledger_gemini.requests.post',return_value=response(amount='t10')):
        with pytest.raises(GeminiError):analyze(K,raw,'',['식비'],{})
