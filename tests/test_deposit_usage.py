from test_ai_new import env,setup,login,reply,sample
from unittest.mock import patch,Mock
import json
from ledger_deposit import receipt
from decimal import Decimal
from datetime import datetime,timedelta
from domain import KST
from ledger_usage import summary,record
RAW='입출금내역 알림\n[입금] 10원 홍길동 000-1234**-00-*** 12/22 20:00 / 잔액 50,010원'
def test_local(env):
    c,t,s,r=setup(env)
    assert s().status_code==200
    with patch('ledger_ai.requests.post') as ai:
        res=r(RAW,received_at='2026-12-22T20:00:10+09:00')
        assert res.json['status']=='saved',res.json
        assert r(RAW,received_at='2026-12-22T20:00:10+09:00').json['duplicate']
        ai.assert_not_called()
    tx=c.get('/api/transactions').json['items'][0]
    assert (tx['category'],tx['flow'],tx['merchant'],tx['review'])==('입금','입금','홍길동',0)
    assert tx['amount']=='10' and tx['data']['balance']=='50010'
    assert tx['data']['account_number']=='000-1234**-00-***' and tx['data']['bank_name']==None
    assert tx['occurred']=='2026-12-22T20:00:00+09:00'
    assert c.get('/api/summary').json['totals']['KRW']=={'income':'0','expense':'0'}
    assert c.get('/api/ledger-ai').json['used']==0
def test_rules_and_custom(env):
    c,t,s,r=setup(env);s()
    db=env[1]
    db.execute("INSERT INTO user_categories VALUES (1,4,?)",(json.dumps([dict(name='월급',icon='bank',color='#123456')]),))
    db.execute("INSERT INTO rules(user_id,merchant,category,flow) VALUES(1,'홍길동','월급','수입')")
    db.commit()
    assert r(RAW,source='기업은행').json['status']=='saved'
    tx=c.get('/api/transactions').json['items'][0]
    assert tx['flow']=='수입' and tx['category']=='월급' and tx['data']['bank_name']=='기업은행'
    assert [d['name'] for d in c.get('/api/categories').json['items']]==['월급','입금']
def test_usage(env):
    c,t,s,r=setup(env);s()
    a=reply(sample());a.json.return_value['usage']={'input_tokens':1000,'input_tokens_details':{'cached_tokens':200},'output_tokens':100}
    with patch('ledger_ai.requests.post',side_effect=[a,Mock(status_code=429)]):
        assert r().json['status']=='saved'
        assert r().json['duplicate']
        assert r(event='event-002').json['status']=='invalid'
    stats=c.get('/api/ledger-ai').json['usage']
    for p in ('today','month','week'):
        x=stats[p]
        assert x['calls']==2 and x['failed']==1 and x['measured']==1
        assert Decimal(x['usd'])==Decimal('0.0005')
        assert x['inputs']==1000 and x['cached']==200 and x['outputs']==100
    b,_=login(env[0],'bob')
    assert b.get('/api/ledger-ai').json['usage']['today']['calls']==0
def test_time_windows(env):
    db=env[1]
    for ago in (0,1,6,7,40):
        record(db,1,(datetime.now(KST).date()-timedelta(days=ago)).isoformat(),None,True,'gpt-4.1-mini')
    x=summary(db,1)
    assert x['today']['calls']==1 and x['week']['calls']==3
def test_not_deposit():
    for s in [RAW.replace('[입금]','[출금]'),RAW.replace('10원','1원'),RAW.replace('홍길동','급여'),RAW+'\n'+RAW,RAW.replace('12/22','13/23')]:
        assert receipt(s) is None
def test_existing(env):
    c,t,s,r=setup(env);s()
    db=env[1]
    n=db.execute("INSERT INTO notifications(user_id,event_id,raw,response,received,status,error,payload_digest) VALUES(1,'previous',?,'null','2026-12-22T20:00:12+09:00','invalid','429','original')",(RAW,)).lastrowid
    db.commit()
    with patch('ledger_ai.requests.post') as ai:
        assert c.post('/api/notifications/%d/reanalyze'%n,json={},headers={'X-CSRF-Token':c.get('/api/session').json['csrf']}).json['status']=='saved'
        ai.assert_not_called()
