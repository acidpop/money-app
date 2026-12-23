from test_app import env,login
from unittest.mock import patch,MagicMock
from ledger_shortcuts import checksum
import json, base64, plistlib, requests
def test_websign(env):
    app,db,_=env
    site='https://localhost'
    c,x=login(app)
    b,y=login(app,'bob')
    def get(action,client=c):return client.get('/api/iphone-shortcut/'+action,base_url=site,query_string={'origin':site})
    def post(act,data,c=c,k=x):return c.post('/api/iphone-shortcut/'+act,base_url=site,json=data,query_string={'origin':site},headers={'X-CSRF-Token':k})
    signed=b'AEA1'+bytes(512)
    def fake(url,files,**kwargs):
        assert url=='https://sign.shortcuty.app/api/v1/sign?response=json'
        raw=files['file'][1]
        src=plistlib.loads(raw)
        assert 'password123456' not in str(src) and x not in str(src)
        assert src['WFWorkflowActions'][0]['WFWorkflowActionParameters']['WFTextActionText']==''
        assert src['WFWorkflowActions'][-1]['WFWorkflowActionParameters']['WFURL']['Value']['string']==site+'/api/v1/notifications'
        m=MagicMock()
        m.__enter__.return_value=m
        m.status_code=200
        m.iter_content.return_value=[json.dumps(dict(success=True,file=dict(content_base64=base64.b64encode(signed).decode(),format='AEA1',signing_mode='anyone',input_sha256=checksum(raw),signed_sha256=checksum(signed)))).encode()]
        return m
    body={'service':'shortcuty'}
    with patch('requests.post',side_effect=fake) as remote:
        assert not get('status').json['ready']
        assert post('sign',body,b,y).status_code==403
        assert post('sign',body,c,'bad').status_code==403
        assert post('sign',{}).status_code==400
        remote.assert_not_called()
        r=post('sign',body)
        assert r.status_code==200,r.data
        d=r.json['draft']
        assert get('status',b).json['draft'] is None
        assert get('download',b).status_code==404
        url='/api/iphone-shortcut/download?origin='+site+'&draft='+d
        assert b.get(url,base_url=site).status_code==403
        assert c.get(url,base_url=site).data==signed
        assert post('publish',{'draft':d}).status_code==400
        assert post('publish',{'draft':'different'}).status_code==409
        assert post('publish',{'draft':d,'password':'password123456'}).json['ready']
        assert get('download',b).data==signed
        assert get('status').json=={'ready':True,'draft':None}
        remote.side_effect=requests.Timeout()
        assert post('sign',body).status_code==502
        assert get('download',b).data==signed
        assert c.get('/api/iphone-shortcut/status?origin=https://other',base_url=site).status_code==400
