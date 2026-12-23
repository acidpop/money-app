import os, json, hashlib, sqlite3
import cbor2
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import hashes
from werkzeug.security import generate_password_hash
from webauthn.helpers import bytes_to_base64url as enc
from app import create_app

def test_passkey(tmp_path,monkeypatch):
    monkeypatch.setenv('DATA_DIR',str(tmp_path))
    monkeypatch.setenv('PASSKEY_HOST','money.example.com')
    app=create_app({'TESTING':True})
    db=sqlite3.connect(app.config['DATABASE'])
    password='local-test-only'
    for name in ('alice','bob'):
        db.execute('INSERT INTO users(username,password) VALUES(?,?)',(name,generate_password_hash(password)))
    db.commit()
    c=app.test_client()
    host='money.example.com'
    origin='https://'+host
    def post(path,data=None,method='POST',site=origin):
        csrf=c.get('/api/session').json['csrf']
        return c.open('/api/'+path,method=method,json=data or {},headers={'Origin':site,'X-CSRF-Token':csrf})
    def pk(path,*a,**kw): return post('passkeys/'+path,*a,**kw)
    assert post('login',dict(username='alice',password=password)).status_code==200
    assert pk('register/options',dict(label='test',password='wrong')).status_code==400
    opts=pk('register/options',dict(label='test',password=password)).json
    handle=opts['user']['id']
    assert opts['authenticatorSelection']['residentKey']=='required'
    private=ec.generate_private_key(ec.SECP256R1())
    pub=private.public_key().public_numbers()
    cose=cbor2.dumps({1:2,3:-7,-1:1,-2:pub.x.to_bytes(32,'big'),-3:pub.y.to_bytes(32,'big')})
    cid=os.urandom(32)
    def sha(data): return hashlib.sha256(data).digest()
    def response(options,reg=False,flags=5,site=origin):
        client=json.dumps(dict(type='webauthn.create' if reg else 'webauthn.get',origin=site,challenge=options['challenge'])).encode()
        auth=sha(host.encode())+bytes([flags|(64 if reg else 0)])+bytes(4)
        r=dict(clientDataJSON=enc(client))
        if reg:
            auth+=bytes(16)+len(cid).to_bytes(2,'big')+cid+cose
            r['attestationObject']=enc(cbor2.dumps(dict(fmt='none',attStmt={},authData=auth)))
        else:
            sig=private.sign(auth+sha(client),ec.ECDSA(hashes.SHA256()))
            r.update(authenticatorData=enc(auth),signature=enc(sig),userHandle=handle)
        return dict(id=enc(cid),rawId=enc(cid),type='public-key',response=r)
    reg=response(opts,True)
    assert pk('register/verify',reg).status_code==200
    assert pk('register/verify',reg).status_code==400
    kid=str(c.get('/api/passkeys').json[0]['id'])
    post('logout')
    assert post('login',dict(username='bob',password=password)).status_code==200
    assert c.get('/api/passkeys').json==[]
    assert pk(kid,dict(password=password),'DELETE').status_code==404
    post('logout')
    def login(**kw): return response(pk('login/options').json,**kw)
    for kw in (dict(flags=1),dict(site='https://other.example.com')):
        assert pk('login/verify',login(**kw)).status_code==400
    bad=login()
    bad['response']['userHandle']=enc(os.urandom(32))
    assert pk('login/verify',bad).status_code==401
    good=login()
    assert pk('login/verify',good).status_code==200
    assert c.get('/api/session').json['user']['username']=='alice'
    assert pk(kid,dict(password=password),'DELETE').status_code==200
    post('logout')
    assert pk('login/verify',login()).status_code==401
    db.close()
