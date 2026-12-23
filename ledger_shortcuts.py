import hashlib, re
from pathlib import Path
from urllib.parse import urlsplit

def origin(value):
    u=urlsplit(value)
    if u.scheme!='https' or u.path not in ('','/') or u.query or u.fragment or not re.fullmatch(r'[a-zA-Z0-9.-]+(?::[0-9]+)?|\[[a-fA-F0-9:]+\](?::[0-9]+)?',u.netloc) or u.port==0:
        raise ValueError('HTTPS 접속 주소를 입력하세요. 예) https://money.youdomain.com')
    return 'https://'+re.sub(':443$','',u.netloc.lower())

def filename(site):
    return 'iphone-ai-'+hashlib.sha256(origin(site).encode()).hexdigest()[:32]+'.shortcut'

import base64, os, tempfile, plistlib
import requests

def checksum(buf):
    return hashlib.sha256(buf).hexdigest()

def sign(site):
    from ledger_iphone_template import build
    raw=plistlib.dumps(build(site),fmt=plistlib.FMT_BINARY)
    with requests.post('https://sign.shortcuty.app/api/v1/sign?response=json',
            files={'file':('Ledger.shortcut',raw,'application/octet-stream')},
            allow_redirects=False,stream=True,timeout=(4,18)) as r:
        if r.status_code!=200:
            raise ValueError('서명 서비스 응답 오류 (%s). 잠시 후 다시 시도해 주세요.'%r.status_code)
        import json
        buf=bytearray()
        for part in r.iter_content(32768):
            buf.extend(part)
            if len(buf)>3000000: raise ValueError('서명 응답이 너무 큽니다.')
        try:
            resp=json.loads(buf)
            meta=resp['file']
            result=base64.b64decode(meta['content_base64'],validate=True)
            if (resp['success'] is True and meta['format']=='AEA1' and meta['signing_mode']=='anyone'
                and meta['input_sha256']==checksum(raw) and meta['signed_sha256']==checksum(result)
                and 128<len(result)<2000000 and result.startswith(b'AEA1')):
                return result
        except (ValueError,KeyError,TypeError):
            pass
        raise ValueError('서명 파일 형식 또는 체크섬이 올바르지 않습니다.')

def install(app,require,data,reauth,limit):
    from flask import request,send_file,jsonify,abort,g
    folder=Path(data)/'shortcuts'
    def site():
        actual=origin(request.host_url)
        if request.args.get('origin')!=actual: abort(400)
        return actual
    def admin():
        if not g.user['admin']: abort(403)
    def path(draft=False):
        name=filename(site())
        if draft:
            admin()
            name='preview-%s-'%g.user['id']+name
        return folder/name
    def read(p):
        if p.is_symlink() or not p.is_file() or not 128<p.stat().st_size<2000000: return None
        b=p.read_bytes()
        return b if b.startswith(b'AEA1') else None
    def save(p,b):
        folder.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=folder,delete=False) as f:
            f.write(b)
        os.replace(f.name,p)
    @app.get('/api/iphone-shortcut/status')
    @require
    def shortcut_status():
        draft=read(path(True)) if g.user['admin'] else None
        return jsonify(ready=bool(read(path())),draft=checksum(draft) if draft else None)
    @app.post('/api/iphone-shortcut/sign')
    @require
    def shortcut_sign():
        admin()
        p=path(True)
        if (request.get_json(silent=True) or {}).get('service')!='shortcuty':
            abort(400)
        limit('shortcut-sign:'+str(g.user['id']),5,300)
        try: result=sign(site())
        except requests.RequestException:
            return jsonify(error='Shortcuty 연결 실패. 서버 인터넷 연결을 확인한 뒤 다시 시도하세요.'),502
        save(p,result)
        return jsonify(draft=checksum(result))
    @app.post('/api/iphone-shortcut/publish')
    @require
    def shortcut_publish():
        admin()
        p=path(True)
        b=request.get_json(silent=True) or {}
        draft=read(p)
        if not draft or b.get('draft')!=checksum(draft):
            return jsonify(error='확인한 파일이 변경됐습니다. 다시 확인하세요.'),409
        reauth(b)
        save(path(),draft)
        if read(p)==draft: p.unlink(missing_ok=True)
        return jsonify(ready=True)
    @app.get('/api/iphone-shortcut/download')
    @require
    def shortcut_download():
        from io import BytesIO
        preview='draft' in request.args
        b=read(path(preview))
        if not b or (preview and request.args['draft']!=checksum(b)): abort(404)
        return send_file(BytesIO(b),as_attachment=True,download_name='가계부 알림 등록.shortcut',
                         mimetype='application/octet-stream',conditional=False,etag=False)
