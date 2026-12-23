import json
import uuid
from datetime import datetime
from unittest.mock import patch

import pyotp
import pytest
from cryptography.fernet import Fernet
from werkzeug.security import generate_password_hash
from app import create_app
from domain import normalize, timestamp

@pytest.fixture
def env(tmp_path,monkeypatch):
    monkeypatch.setenv('DATA_DIR',str(tmp_path))
    key=Fernet.generate_key()
    app=create_app({'TESTING':True,'DATABASE':str(tmp_path/'db.sqlite'),'SECRET_KEY':'test-key','ENCRYPTION_KEY':key,'SESSION_COOKIE_SECURE':False})
    import sqlite3
    db=sqlite3.connect(app.config['DATABASE']); db.row_factory=sqlite3.Row
    for name in ['alice','bob']:
        db.execute('INSERT INTO users(username,password,admin) VALUES(?,?,?)',(name,generate_password_hash('password123456'),name=='alice'))
    db.commit()
    yield app,db,Fernet(key)
    db.close()

def login(app,name='alice',otp=''):
    c=app.test_client();csrf=c.get('/api/session').json['csrf']
    r=c.post('/api/login',json={'username':name,'password':'password123456','otp':otp},headers={'X-CSRF-Token':csrf})
    assert r.status_code==200,r.json
    return c,c.get('/api/session').json['csrf']

def token(c,csrf):
    r=c.post('/api/tokens',json={'password':'password123456','label':'test'},headers={'X-CSRF-Token':csrf})
    assert r.status_code==200,r.json
    return r.json['token']

def sample(amount=50000,kind='승인',tm='16:00'):
    return {'payment_method':'카드','card_company':'KB국민카드','card_number':'0001','transaction_type':kind,'amount':amount,'currency':'KRW','merchant':'주유소','date':'12/20','time':tm,'year':None,'category':'주유충전','category_confidence':'높음'}

def ingest(c,t,d=None,event=None,raw=None):
    d=d or sample()
    b={'event_id':event or str(uuid.uuid4()),'raw_message':raw or f"KB국민카드0001 {d['transaction_type']} {d['amount']}원 12/20 {d.get('time') or '16:00'} 주유소",'received_at':'2026-12-21T10:00:00+09:00','ai_response':json.dumps(d,ensure_ascii=False)}
    return c.post('/api/v1/notifications',json=b,headers={'Authorization':'Bearer '+t})

def test_auth_isolation_csrf_and_token_scope(env):
    app,db,_=env;a,csrf=login(app);t=token(a,csrf)
    assert a.post('/api/password',json={}).status_code==403
    assert ingest(a,t).status_code==201
    b,bc=login(app,'bob')
    assert b.get('/api/transactions').json['total']==0
    assert b.patch('/api/transactions/1',json={'category':'카페'},headers={'X-CSRF-Token':bc}).status_code==404
    assert b.get('/api/notifications').json==[]
    guest=app.test_client()
    assert guest.get('/api/transactions',headers={'Authorization':'Bearer '+t}).status_code==401
    a.delete('/api/tokens/1',json={},headers={'X-CSRF-Token':csrf})
    assert ingest(a,t).status_code==401

def test_idempotency_and_different_balance(env):
    app,db,_=env;c,csrf=login(app);t=token(c,csrf);event=str(uuid.uuid4())
    assert ingest(c,t,event=event).status_code==201
    assert ingest(c,t,event=event).json['duplicate']
    assert ingest(c,t,sample(100),event=event).status_code==409
    for balance in [1000005,1000006]:
        d={'payment_method':'계좌','bank_name':'하나은행','account_number':'000-***','transaction_type':'출금','flow_type':'미확정','amount':1,'currency':'KRW','balance':balance,'balance_currency':'KRW','date':'12/21','time':'08:15','category':'미분류'}
        assert ingest(c,t,d,raw=f'하나은행 출금 1원 잔액 {balance}원 12/21 08:15').status_code==201
    assert c.get('/api/transactions').json['total']==3

def test_cancellation_fx_and_delayed_arrival(env):
    app,db,_=env;db.execute("INSERT INTO usd_krw_cache VALUES(?,?,?,?)",("2026-12-20",None,None,9999999999));db.commit()
    app,db,_=env;c,csrf=login(app);t=token(c,csrf)
    ingest(c,t,sample(150000,'취소'))
    ingest(c,t,sample(50000))
    ingest(c,t,sample(150000,'승인','15:59'))
    d=sample(12.51);d['currency']='USD'
    ingest(c,t,d)
    s=c.get('/api/summary').json
    assert s['totals']['KRW']['expense']=='50000'
    assert s['totals']['USD']['expense']=='12.51'
    rows=c.get('/api/transactions').json['items']
    assert sum(r['matched_id'] is not None for r in rows)==2

def test_invalid_retained_and_reprocess(env):
    app,db,_=env;c,csrf=login(app);t=token(c,csrf)
    d=sample();d['amount']='invalid'
    r=ingest(c,t,d);assert r.json['status']=='invalid'
    assert c.get('/api/transactions').json['total']==0
    d=sample(100)
    r=c.post('/api/notifications/1/retry',json={'ai_response':d},headers={'X-CSRF-Token':csrf})
    assert r.status_code==200
    assert c.get('/api/transactions').json['total']==1
    assert c.post('/api/notifications/1/retry',json={'ai_response':d},headers={'X-CSRF-Token':csrf}).status_code==400

def test_naver_and_dates():
    received=timestamp('2026-12-21T10:00:00+09:00')
    d={'payment_method':'간편결제','transaction_type':'승인','amount':4500,'currency':'KRW','merchant':'이디야','category':'카페'}
    t,_=normalize(d,'네이버페이 이디야에서 4,500원 결제 (결제 수단: 네이버페이 포인트•머니)',received)
    assert t['occurred']==received.isoformat() and t['time_basis']=='알림 수신 시각'
    assert normalize(d,'네이버페이 카드 간편결제',received)[0] is None
    d={'payment_method':'계좌','transaction_type':'입금','amount':1,'currency':'KRW','year':2026,'date':'12/21','category':'미분류','flow_type':'제외'}
    t,_=normalize(d,'카카오뱅크 입금 1원 잔액 200,000원',received)
    assert t['flow']=='미확정' and t['time_basis']=='알림 수신 시각'
    d=sample();d['date']='12/31'
    t,_=normalize(d,'승인 50000원 12/31 16:00',timestamp('2027-01-01T01:00:00+09:00'))
    assert t['occurred'].startswith('2026-12-31')

def test_otp_replay_and_disable(env):
    app,db,cipher=env;secret=pyotp.random_base32()
    db.execute('UPDATE users SET otp=? WHERE username=?',(cipher.encrypt(secret.encode()).decode(),'alice'));db.commit()
    code=pyotp.TOTP(secret).now()
    c,csrf=login(app,otp=code)
    guest=app.test_client();gc=guest.get('/api/session').json['csrf']
    assert guest.post('/api/login',json={'username':'alice','password':'password123456','otp':code},headers={'X-CSRF-Token':gc}).status_code==401
    assert c.post('/api/otp/disable',json={'password':'password123456','otp':'000000'},headers={'X-CSRF-Token':csrf}).status_code==400

def test_recovery_one_use_and_tokens_revoked(env):
    app,db,cipher=env;c,csrf=login(app);t=token(c,csrf)
    db.execute('UPDATE users SET push_verified=1,push_user=?,push_token=? WHERE username=?',(cipher.encrypt(b'u'*30).decode(),cipher.encrypt(b't'*30).decode(),'alice'));db.commit()
    guest=app.test_client();gc=guest.get('/api/session').json['csrf'];headers={'X-CSRF-Token':gc}
    with patch('app.requests.post') as post:
        post.return_value.json.return_value={'status':1}
        r=guest.post('/api/recovery/request',json={'username':'alice'},headers=headers)
        import re
        code=re.search(r'\d{6}',post.call_args.kwargs['data']['message']).group()
    payload={'challenge_id':r.json['challenge_id'],'code':code,'new_password':'changedPassword123'}
    assert guest.post('/api/recovery/confirm',json=payload,headers=headers).status_code==200
    gc=guest.get('/api/session').json['csrf']
    assert guest.post('/api/recovery/confirm',json=payload,headers={'X-CSRF-Token':gc}).status_code==400
    assert c.get('/api/transactions').status_code==401
    assert ingest(c,t).status_code==401

def test_reset_wrong_code_limit(env):
    app,db,cipher=env;c,csrf=login(app)
    db.execute('UPDATE users SET push_verified=1,push_user=?,push_token=? WHERE id=1',(cipher.encrypt(b'u'*30).decode(),cipher.encrypt(b't'*30).decode()));db.commit()
    with patch('app.requests.post') as post:
        post.return_value.json.return_value={'status':1}
        r=c.post('/api/recovery/request',json={'username':'alice'},headers={'X-CSRF-Token':csrf})
        import re
        code=re.search(r'\d{6}',post.call_args.kwargs['data']['message']).group()
    b={'challenge_id':r.json['challenge_id'],'code':'xxxxxx','new_password':'otherpassword123'}
    for _ in range(5): assert c.post('/api/recovery/confirm',json=b,headers={'X-CSRF-Token':csrf}).status_code==400
    b['code']=code
    assert c.post('/api/recovery/confirm',json=b,headers={'X-CSRF-Token':csrf}).status_code==400

def test_alias_conflicts_and_array():
    d=sample();d['paymentmethod']=d.pop('payment_method')
    assert normalize([d],'승인 50000원 12/20 16:00',timestamp('2026-12-21T00:00:00+09:00'))[0]
    d['payment_method']='계좌'
    with pytest.raises(ValueError): normalize(d,'',timestamp('2026-12-21T00:00:00+09:00'))
    with pytest.raises(ValueError): normalize([sample(),sample()],'',timestamp('2026-12-21T00:00:00+09:00'))

def test_rules_do_not_turn_refund_into_expense(env):
    app,db,_=env;c,csrf=login(app);t=token(c,csrf)
    ingest(c,t,sample(150000,'승인','15:59'))
    c.patch('/api/transactions/1',json={'category':'자동차','flow':'지출','save_rule':True},headers={'X-CSRF-Token':csrf})
    ingest(c,t,sample(150000,'취소'))
    s=c.get('/api/summary').json
    assert s['totals']['KRW']['expense']=='0'
    assert c.get('/api/transactions').json['items'][0]['flow']=='환불'

def test_one_charge_cannot_match_two_cancellations(env):
    app,db,_=env;c,csrf=login(app);t=token(c,csrf)
    ingest(c,t,sample(150000,'취소'))
    ingest(c,t,sample(150000,'취소'))
    ingest(c,t,sample(150000,'승인','15:59'))
    rows=c.get('/api/transactions').json['items']
    assert sum(r['matched_id'] is not None for r in rows)==2

def test_manual_and_export_and_budget(env):
    app,db,_=env;c,csrf=login(app);h={'X-CSRF-Token':csrf}
    b={'amount':'10000','currency':'KRW','merchant':'=SUM(1,1)','category':'식비','flow':'지출','occurred':'2026-12-21T10:00:00+09:00'}
    assert c.post('/api/transactions',json=b,headers=h).status_code==201
    assert "'=SUM(1,1)" in c.get('/api/export').text
    assert c.post('/api/budget',json={'month':'2026-12','amount':'500000'},headers=h).status_code==200
    assert c.get('/api/budget?month=2026-12').json['amount']=='500000'
    other,oc=login(app,'bob')
    assert other.get('/api/budget?month=2026-12').json['amount'] is None

def test_otp_enrollment(env):
    app,db,_=env;c,csrf=login(app);h={'X-CSRF-Token':csrf}
    r=c.post('/api/otp/setup',json={'password':'password123456'},headers=h)
    assert r.status_code==200 and r.json['qr'].startswith('data:image/svg+xml;base64,')
    code=pyotp.TOTP(r.json['secret']).now()
    assert c.post('/api/otp/enable',json={'code':code},headers=h).status_code==200
    assert c.get('/api/session').json['user'] is None

def test_direct_json_uuid_replay_and_conflict(env):
    app,db,_=env;c,csrf=login(app);t=token(c,csrf)
    headers={'Authorization':'Bearer '+t,'Idempotency-Key':str(uuid.uuid4())}
    d=sample();r=c.post('/api/v1/notifications',json=d,headers=headers)
    assert r.status_code==201 and r.json['status']=='saved'
    old=dict(db.execute('SELECT * FROM notifications').fetchone())
    assert old['raw']==''
    r=c.post('/api/v1/notifications',json=d,headers=headers)
    assert r.json['duplicate'] is True
    assert db.execute('SELECT received FROM notifications').fetchone()['received']==old['received']
    d['amount']=99
    assert c.post('/api/v1/notifications',json=d,headers=headers).status_code==409
    assert c.get('/api/transactions').json['total']==1
    assert c.post('/api/v1/notifications',json=d,headers={'Authorization':'Bearer '+t}).status_code==400

def test_direct_bank_and_naver_and_invalid(env):
    app,db,_=env;c,csrf=login(app);t=token(c,csrf)
    def send(d,as_text=False):
        headers={'Authorization':'Bearer '+t,'Idempotency-Key':str(uuid.uuid4()),'Content-Type':'application/json'}
        return c.post('/api/v1/notifications',data=d if as_text else json.dumps(d),headers=headers)
    bank={'payment_method':'계좌','transaction_type':'출금','flow_type':'미확정','amount':1,'currency':'KRW','balance':1000005,'balance_currency':'KRW','date':None,'time':None,'category':'미분류'}
    assert send(bank).json['status']=='review'
    row=c.get('/api/transactions').json['items'][0]
    assert row['data']['balance']=='1000005' and row['time_basis']=='서버 수신 시각'
    n={'payment_method':'간편결제','payment_provider':'네이버페이','funding_source':'포인트·머니','transaction_type':'승인','amount':4500,'currency':'KRW','merchant':'이디야','category':'카페'}
    assert send([n]).json['status']=='saved'
    n['funding_source']='카드 간편결제'
    assert send(n).json['status']=='ignored'
    assert send('not json',True).json['status']=='invalid'
    assert c.get('/api/transactions').json['total']==2

def test_delete_owner_csrf_summary_and_replay(env):
    app,db,_=env;a,ac=login(app);t=token(a,ac);event=str(uuid.uuid4())
    ingest(a,t,event=event)
    b,bc=login(app,'bob')
    assert b.delete('/api/transactions/1',json={},headers={'X-CSRF-Token':bc}).status_code==404
    assert a.delete('/api/transactions/1',json={}).status_code==403
    assert a.delete('/api/transactions/1',json={},headers={'X-CSRF-Token':ac}).status_code==200
    assert a.get('/api/transactions').json['total']==0
    assert a.get('/api/summary').json['totals']=={}
    assert a.get('/api/notifications').json[0]['status']=='deleted'
    r=ingest(a,t,event=event)
    assert r.json['duplicate'] and r.json['status']=='deleted'
    assert a.get('/api/transactions').json['total']==0
    assert a.delete('/api/transactions/1',json={},headers={'X-CSRF-Token':ac}).status_code==404

def test_delete_linked_transaction_and_manual(env):
    app,db,_=env;c,csrf=login(app);t=token(c,csrf);h={'X-CSRF-Token':csrf}
    ingest(c,t,sample(150000,'승인','15:59'))
    ingest(c,t,sample(150000,'취소'))
    assert c.delete('/api/transactions/2',json={},headers=h).status_code==200
    row=c.get('/api/transactions').json['items'][0]
    assert row['matched_id'] is None and row['review']==1
    assert c.get('/api/summary').json['totals']['KRW']['expense']=='150000'
    r=c.post('/api/transactions',json={'merchant':'수동','amount':100,'currency':'KRW','category':'식비','flow':'지출','occurred':'2026-12-21T10:00:00+09:00'},headers=h)
    assert c.delete('/api/transactions/'+str(r.json['id']),json={},headers=h).status_code==200
    assert c.get('/api/transactions').json['total']==1

def test_fx(env):
    app,db,_=env;c,csrf=login(app);t=token(c,csrf)
    ingest(c,t,sample(1000))
    d=sample(12.51);d.update(currency='USD',category='쇼핑')
    ingest(c,t,d)
    from datetime import date
    from decimal import Decimal
    with patch('usd_fx.fetch_rates',return_value={date(2026,12,18):Decimal('1400.5')}) as f:
        s=c.get('/api/summary').json
        assert s['totals']['KRW']['expense']=='18520' and s['categories']['쇼핑']=='17520'
        assert s['days']['2026-12-20']=='18520'
        assert c.get('/api/summary?currency=USD').json['categories']['쇼핑']=='12.51'
        r=c.get('/api/transactions').json['items'][0]
        assert r['fx_date']=='2026-12-18' and r['krw_estimate']=='17520'
        assert '17520' in c.get('/api/export').text
        assert f.call_count==1
        d.update(transaction_type='취소',date='12/21')
        ingest(c,t,d,raw='12.51 USD 취소 12/21 16:00')
        s=c.get('/api/summary?start=2026-12-21').json
        assert s['totals']['KRW']['expense']=='-17520'
        assert c.get('/api/summary').json['totals']['KRW']['expense']=='1000'

def test_fx_pending(env):
    app,db,_=env;c,csrf=login(app);t=token(c,csrf)
    d=sample(26.93);d.update(currency='USD')
    ingest(c,t,d)
    import requests
    with patch('usd_fx.fetch_rates',side_effect=requests.Timeout()):
        s=c.get('/api/summary').json
        assert s['fx_pending']==1 and s['totals']['USD']['expense']=='26.93'
        assert c.get('/api/transactions').json['items'][0]['fx_pending']
