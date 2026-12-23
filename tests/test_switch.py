from test_ai_new import setup,env,login,KEY,reply,sample
from test_gem import K,response,raw
from unittest.mock import patch
import pyotp

def post(c,**b):
    return c.post('/api/ledger-ai',json=b,headers={'X-CSRF-Token':c.get('/api/session').json['csrf']})

def test_switch(env):
    app,db,cipher=env
    c,t,s,r=setup(env)
    assert post(c,mode='gemini').status_code==400
    assert s(daily=77).status_code==200
    assert s(mode='gemini',key=K,daily=27).status_code==200
    with patch('ledger_ai.requests.post',return_value=response()) as external:
        assert r(raw).json['status']=='saved'
        assert external.call_count==1
        assert c.post('/api/ledger-ai',json={'mode':'iphone'}).status_code==403
        for i in range(12):
            state=post(c,mode='iphone').json
            assert state['mode']=='iphone' and all(state['configured'].values())
            assert state['limits']=={'gemini':27,'openai':77}
            assert r(event='test-iphone').status_code==409
            assert post(c,mode='openai').json['mode']=='openai'
            assert post(c,mode='gemini').json['used']==1
        assert external.call_count==1
        assert post(c,mode='openai',daily=55).json['daily']==55
        external.return_value=reply(sample())
        assert r(event='test-switched').json['status']=='saved'
        assert external.call_args.kwargs['headers']=={'Authorization':'Bearer '+KEY}
    assert post(c,mode='iphone').status_code==200
    c2,_=login(app)
    assert c2.get('/api/ledger-ai').json['mode']=='iphone'
    other,_=login(app,'bob')
    assert post(other,mode='gemini').status_code==400
    assert all(c2.get('/api/ledger-ai').json['configured'].values())
    assert cipher.decrypt(db.execute('SELECT secret FROM ledger_gemini_settings').fetchone()[0].encode()).decode()==K
def test_otp_switch(env):
    app,db,cipher=env
    c,t,s,r=setup(env)
    assert s().status_code==200
    k=pyotp.random_base32()
    db.execute('update users set otp=? where id=1',(cipher.encrypt(k.encode()).decode(),))
    db.commit()
    assert s(mode='gemini',key=K).status_code==400
    assert post(c,mode='iphone').status_code==200
    assert post(c,mode='openai').status_code==200
    assert s(mode='gemini',key=K,otp=pyotp.TOTP(k).now()).status_code==200
    assert post(c,mode='openai').status_code==200
    assert post(c,mode='gemini').status_code==200
    assert post(c,mode='gemini',key=K+'x',consent=True).status_code==400
    assert c.get('/api/ledger-ai').json['mode']=='gemini'
def test_existing(env):
    app,db,cipher=env
    c,t,s,r=setup(env)
    db.execute("INSERT INTO ledger_ai_settings(user_id,secret,daily) VALUES(1,?,60)",(cipher.encrypt(KEY.encode()).decode(),))
    db.commit()
    assert c.get('/api/ledger-ai').json['mode']=='openai'
    db.execute("INSERT INTO ledger_gemini_settings(user_id,secret,daily,active) VALUES(1,?,80,1)",(cipher.encrypt(K.encode()).decode(),))
    db.commit()
    assert c.get('/api/ledger-ai').json['mode']=='gemini'
    assert post(c,mode='iphone').json['mode']=='iphone'
    assert post(c,mode='gemini').json['daily']==80
