import json,pytest
from decimal import Decimal
from test_app import env,sample,ingest,login,normalize,timestamp
from test_ai_new import setup,reply
from unittest.mock import patch
from ledger_amount import usd_evidence
def headers(c):return {'X-CSRF-Token':c.get('/api/session').json['csrf']}
def usd(n):return dict(sample(n),currency='USD',merchant='SHOP',category='쇼핑')
RAW='KB국민카드0001 해외승인\n11.00(USD) 12/20 16:00 SHOP 누적 1,100원'
@pytest.mark.parametrize('text,n',[('11.00(USD)','11.00'),('12.50 (USD)','12.50'),('USD 1,100.50','1100.50'),('11.09 USD','11.09'),('US$0.01','0.01'),('1,100.00(USD)','1100.00'),('99.99 usd 잔액 5.00 USD','99.99')])
def test_decimal(text,n):
    assert usd_evidence(text)==[Decimal(n)]
    t,_=normalize(usd(110000),text,timestamp('2026-12-21T09:00:00+09:00'))
    assert t['amount']==n and t['review']==1
def test_ambiguous():
    with pytest.raises(ValueError):normalize(usd(1100),'11.00(USD) 15.00(USD)',timestamp('2026-12-21T09:00:00+09:00'))
    assert usd_evidence('잔액 12.45 USD')==[]
    assert usd_evidence('2026/12/20 16:00 11.003 USD')==[]
def test_money(env):
    c,t,s,r=setup(env);db=env[1]
    nid=ingest(c,t,usd(1100),raw=RAW).json['id']
    row=db.execute('select * from transactions').fetchone()
    assert row['amount']=='11.00' and row['review']==1
    old=usd(1100)
    db.execute("update transactions set amount='1100',data=?,occurred='2025-12-20T16:00:00+09:00' where id=1",(json.dumps(old),))
    db.execute("insert into usd_krw_cache values('2025-12-20','2025-12-19','1400',9999999999)")
    db.commit()
    other,_=login(env[0],'bob')
    path='/api/ledger-review/notification/'+str(nid)
    assert other.get(path).status_code==404
    d=c.get(path).json
    assert d['usd_hint']=='11.00' and d['reasons'] and d['krw_estimate']=='1540000'
    h=headers(c)
    for v in (-1,'NaN',0,11.001):
        assert c.patch('/api/transactions/1',json={'amount':v},headers=h).status_code==400
    assert c.patch('/api/transactions/1',json={'amount':'11','version':d['version']},headers=h).status_code==200
    assert c.patch('/api/transactions/1',json={'amount':'1200','version':d['version']},headers=h).status_code==400
    row=c.get('/api/transactions').json['items'][0]
    assert row['krw_estimate']=='15400' and row['amount']==row['data']['amount']=='11.00'
    assert c.get('/api/summary?currency=KRW').json['totals']['KRW']['expense']=='15400'
    assert c.get('/api/calendar?currency=KRW&start=2025-12-01&end=2025-12-31').json['totals']['KRW']=='15400'
    n=c.get('/api/notifications').json[0]
    assert n['status']=='saved' and n['raw']==RAW and row['review']==0
def test_preview(env):
    c,t,s,r=setup(env);s();db=env[1]
    with patch('ledger_ai.requests.post',return_value=reply(usd(1100))):
        nid=r(RAW).json['id']
    path='/api/notifications/%d/review-preview'%nid
    before=tuple(db.execute('select * from transactions').fetchone())
    h=headers(c)
    def mock(*a,**kw):
        assert c.post(path,json={},headers=h).status_code==409
        return reply(usd(11))
    with patch('ledger_ai.requests.post',side_effect=mock) as model:
        assert c.post(path,json={}).status_code==403
        assert c.post(path,json={},headers=h).json['amount']=='11.00'
        assert model.call_count==1
    assert tuple(db.execute('select * from transactions').fetchone())==before
    assert c.patch('/api/transactions/1',json={},headers=h).status_code==200
    assert c.post(path,json={},headers=h).status_code==409
    assert c.get('/api/notifications').json[0]['status']=='saved'
    assert db.execute('select count(*) from transactions').fetchone()[0]==1
def test_link(env):
    c,t,s,r=setup(env)
    ingest(c,t,sample(150000,'승인','15:59'));ingest(c,t,sample(150000,'취소'))
    assert c.patch('/api/transactions/1',json={'amount':'11.00','currency':'USD'},headers=headers(c)).status_code==200
    row=c.get('/api/ledger-review/tx/2').json
    assert row['matched_id']==None and row['review'] and row['reasons']
    assert c.get('/api/notifications').json[0]['status']=='review'
