from test_ai_new import setup,env,reply,login,sample
from unittest.mock import Mock,patch
import requests, json

def retry(c,nid):
    csrf=c.get('/api/session').json['csrf']
    return c.post('/api/notifications/%s/reanalyze'%nid,json={'raw_message':'변조'},headers={'X-CSRF-Token':csrf})

def test_old_notification(env):
    app,db,_=env
    c,t,s,r=setup(env);s()
    raw='네이버페이 이디야 4,500원 결제 수단: 네이버페이 포인트•머니'
    date='2025-12-21T09:45:13+09:00'
    nid=db.execute("INSERT INTO notifications(user_id,event_id,raw,response,received,status,error,payload_digest) VALUES(1,'old-id-123',?,'null',?,'invalid','429','original')",(raw,date)).lastrowid
    db.commit()
    other,_=login(app,'bob')
    pay=dict(payment_method='간편결제',transaction_type='승인',amount=4500,currency='KRW',category='카페',merchant='이디야')
    with patch('ledger_ai.requests.post',return_value=reply(pay)) as post:
        assert retry(other,nid).status_code==404
        assert c.post('/api/notifications/%d/reanalyze'%nid,json={}).status_code==403
        assert retry(c,nid).json['status']=='saved'
        assert retry(c,nid).status_code==409
        assert post.call_count==1
        assert json.loads(post.call_args.kwargs['json']['input'])['notification']==raw
    assert tuple(db.execute('select raw,received,event_id,payload_digest from notifications').fetchone())==(raw,date,'old-id-123','original')
    assert db.execute('select occurred from transactions').fetchone()[0]==date
    assert db.execute('select count(*) from notifications').fetchone()[0]==1

def test_retry_failure_and_lock(env):
    c,t,s,r=setup(env);s()
    def on_call(*a,**kw):
        assert retry(c,nid).status_code==409
        return reply(sample())
    with patch('ledger_ai.requests.post',side_effect=[Mock(status_code=429),requests.Timeout()]):
        nid=r(source='KB Pay').json['id']
        assert retry(c,nid).json['status']=='invalid'
    with patch('ledger_ai.requests.post',side_effect=on_call) as post:
        assert retry(c,nid).json['status']=='saved'
        assert json.loads(post.call_args.kwargs['json']['input'])['app']=='KB Pay'
        assert post.call_count==1
        assert r(source='KB Pay').json['duplicate']
        assert c.get('/api/ledger-ai').json['used']==3
def test_limits(env):
    c,t,s,r=setup(env);s(daily=1)
    with patch('ledger_ai.requests.post',side_effect=requests.Timeout()) as post:
        nid=r().json['id']
        assert retry(c,nid).status_code==429
        s(mode='iphone')
        assert retry(c,nid).status_code==409
        assert post.call_count==1
        assert c.get('/api/notifications').json[0]['status']=='invalid'
