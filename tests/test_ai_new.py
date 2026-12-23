from test_app import env,login,token,sample,ingest
import pytest,json
from unittest.mock import patch,Mock
import requests
import secrets
KEY='sk-'+secrets.token_hex(16)
def setup(env):
    app,db,cipher=env
    c,csrf=login(app)
    t=token(c,csrf)
    def setting(**kw):
        return c.post('/api/ledger-ai',json=dict({'password':'password123456','mode':'openai','key':KEY,'consent':True,'daily':4},**kw),headers={'X-CSRF-Token':csrf})
    def raw(text='KB국민카드0001승인 50,000원 12/20 16:00 주유소',event='event-1234',**kw):
        return c.post('/api/v1/notifications',headers={'Authorization':'Bearer '+t,'Idempotency-Key':event},json=dict(raw_message=text,**kw))
    return c,t,setting,raw
def reply(d):
    r=Mock(status_code=200)
    r.json.return_value={'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':json.dumps(d)}]}]}
    return r
def test_opt(env):
    app,db,cipher=env
    c,t,s,r=setup(env)
    with patch('ledger_ai.requests.post') as post:
        assert r().status_code==409
        assert s(consent=False).status_code==400
        assert s(password='bad').status_code==400
        assert c.post('/api/ledger-ai',json={}).status_code==403
        assert s().json['mode']=='openai'
        assert KEY not in c.get('/api/ledger-ai').text
        assert cipher.decrypt(db.execute('SELECT secret FROM ledger_ai_settings').fetchone()[0].encode()).decode()==KEY
        b,_,_,_=setup(env)
        other,csrf=login(app,'bob')
        assert other.get('/api/ledger-ai').json['mode']=='iphone'
        assert ingest(c,t).status_code==201
        assert c.post('/api/v1/notifications',json=sample(),headers={'Authorization':'Bearer '+t,'Idempotency-Key':'ai-iphone1'}).status_code==201
        assert r('네이버페이 카드 간편결제 990원').json['status']=='ignored'
        assert r('인증번호 123456','event-2345').status_code==400
        assert s(mode='iphone').json['mode']=='iphone'
        assert db.execute('SELECT secret FROM ledger_ai_settings').fetchone()[0] is not None
        assert r(event='event-3345').status_code==409
        post.assert_not_called()
def test_raw(env):
    app,db,cipher=env
    c,t,s,r=setup(env);assert s(daily=1).status_code==200
    with patch('ledger_ai.requests.post',return_value=reply(sample())) as post:
        assert r().json['status']=='saved'
        assert r().json['duplicate']
        assert r('different').status_code==409
        assert r(event='event-2234').json['status']=='invalid'
        assert post.call_count==1
        assert post.call_args.kwargs['json']['store']==False
        assert post.call_args.kwargs['headers']['Authorization']=='Bearer '+KEY
        assert c.get('/api/ledger-ai').json['used']==1
        assert db.execute('select count(*) from transactions').fetchone()[0]==1
def test_fail(env):
    c,t,s,r=setup(env);s()
    with patch('ledger_ai.requests.post',side_effect=[requests.Timeout(KEY),Mock(status_code=401),reply({'bad':True})]):
        for i in range(3):
            obj=r(event='event-999'+str(i))
            assert obj.json['status']=='invalid'
        assert KEY not in c.get('/api/notifications').text
        assert env[1].execute('select count(*) from transactions').fetchone()[0]==0
def test_bank_naver(env):
    c,t,s,r=setup(env);s()
    bank=dict(payment_method='계좌',transaction_type='입금',amount=1,currency='KRW',flow_type='미확정',category='미분류')
    pay=dict(payment_method='간편결제',transaction_type='승인',amount=4500,currency='KRW',category='카페',merchant='이디야')
    with patch('ledger_ai.requests.post',side_effect=[reply(bank),reply(pay)]):
        assert r('하나은행 입금 1원').json['status']=='review'
        assert r('네이버페이 이디야 4,500원 결제 수단: 네이버페이 포인트•머니','naver-001').json['status']=='saved'
def test_concurrent(env):
    c,t,s,r=setup(env);s()
    def mock_api(*args,**kwargs):
        assert r().json['status']=='processing'
        env[1].execute("BEGIN IMMEDIATE")
        env[1].rollback()
        return reply(sample())
    with patch('ledger_ai.requests.post',side_effect=mock_api) as remote:
        assert r().json['status']=='saved'
        assert remote.call_count==1
def test_user_categories_and_confirmation(env):
    app,db,cipher=env
    c,t,s,r=setup(env)
    s()
    import ledger_categories as lc
    items=lc.load(db,1)[1]+[dict(name="충전",icon="evcharge",color="#123456")]
    db.execute('insert into user_categories values(?,?,?)',(1,1,json.dumps(items)))
    db.commit()
    d=sample()
    d.update(category='충전',merchant='전기차 충전소')
    with patch('ledger_ai.requests.post',return_value=reply(d)) as post:
        assert r('KB국민카드0001승인 50,000원 12/20 16:00 전기차 충전소').json['status']=='saved'
        schema=post.call_args.kwargs['json']['text']['format']['schema']
        assert '충전' in schema['properties']['category']['enum']
        assert db.execute('select category from transactions').fetchone()[0]=='충전'
def test_expired(env):
    c,t,s,r=setup(env);s()
    with patch('ledger_ai.requests.post',return_value=reply(sample())):
        r()
    db=env[1]
    db.execute("update notifications set status='processing',response=?", (json.dumps("2020-01-01T00:00:00+09:00"),))
    db.commit()
    assert c.get('/api/notifications').json[0]['status']=='invalid'
