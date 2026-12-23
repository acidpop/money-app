from test_app import env,login,token,ingest,sample

def test_category_lifecycle(env):
    app,db,_=env
    a,csrf=login(app)
    b,_=login(app,'bob')
    url='/api/categories'
    def read():return a.get(url).json
    def post(action,code=200,**kw):
        payload=dict(revision=read()['revision'],action=action,icon='car',color='#228899')
        payload.update(kw)
        r=a.post(url,json=payload,headers={'X-CSRF-Token':csrf})
        assert r.status_code==code,r.json
        return r.json
    assert a.post(url,json={}).status_code==403
    assert app.test_client().get(url).status_code==401
    post('add',name='차량 충전')
    post('add',400,name='차량 충전')
    post('add',400,name='<x>')
    post('add',409,name='출장',revision=0)
    assert '차량 충전' not in b.get('/api/session').json['categories']
    order=[x['name'] for x in read()['items']][::-1]
    post('order',order=order)
    assert a.get('/api/session').json['categories']==order
    d=sample()
    d['category']='차량 충전'
    assert ingest(a,token(a,csrf),d).json['status']=='saved'
    db.execute("INSERT INTO rules(user_id,merchant,category,flow) VALUES(1,'주유소','차량 충전','지출')")
    db.execute("INSERT INTO rules(user_id,merchant,category,flow) VALUES(2,'주유소','식비','지출')")
    db.commit()
    post('edit',409,name='충전',source='차량 충전',count=0,rules=1)
    post('edit',name='충전',source='차량 충전',count=1,rules=1)
    assert read()['counts']['충전']==read()['rules']['충전']==1
    post('move',source='충전',target='식비',count=1,rules=1)
    assert read()['counts']['식비']==read()['rules']['충전']==1
    post('move',source='식비',target='충전',count=1,rules=0,includeRules=True)
    post('delete',source='충전',target='주유충전',count=1,rules=1)
    assert read()['counts']['주유충전']==read()['rules']['주유충전']==1
    assert b.get(url).json['rules']=={'식비':1}
    assert db.execute('select amount from transactions').fetchone()[0]=='50000'
    assert '충전' not in a.get('/api/session').json['categories']
    post('delete',400,source='미분류',target='식비',count=0,rules=0)
