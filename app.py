import usd_fx
import csv
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import sqlite3
import time
from datetime import datetime, timedelta
from decimal import Decimal
from functools import wraps
from pathlib import Path

import click
import pyotp
import qrcode
import qrcode.image.svg
import requests
from cryptography.fernet import Fernet
from flask import Flask, g, jsonify, render_template, request, session, Response
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.middleware.proxy_fix import ProxyFix
import ledger_categories as lc
from domain import normalize, dump, timestamp, decimal_value, CATEGORIES, FLOWS, KST


import money_passkeys

def create_app(config=None):
    app=Flask(__name__)
    app.config['SITE_NAME'] = os.getenv('SITE_NAME', '').strip() or '씀씀이'

    @app.get('/static/manifest.webmanifest')
    @app.get('/manifest.webmanifest')
    def site_manifest():
        title = app.config['SITE_NAME']
        response = jsonify(name=title, short_name=title, start_url='/',
            display='standalone', background_color='#f4f6f3', theme_color='#163b32',
            icons=[dict(src='/static/ledger-mark.svg', sizes='any', type='image/svg+xml', purpose='any'),
                   dict(src='/static/ledger-touch.png', sizes='180x180', type='image/png', purpose='any')])
        response.mimetype = 'application/manifest+json'
        return response

    data=Path(os.getenv('DATA_DIR','data')); data.mkdir(mode=0o700,parents=True,exist_ok=True)
    def secret_file(name,make):
        p=data/name
        try:
            fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            with os.fdopen(fd,'w') as f: f.write(make())
        except FileExistsError: pass
        return p.read_text().strip()
    app.config.update(SECRET_KEY=secret_file('session.key',lambda:secrets.token_hex(32)),
        DATABASE=str(data/'money.db'), ENCRYPTION_KEY=secret_file('encryption.key',lambda:Fernet.generate_key().decode()),
        SESSION_COOKIE_SECURE=os.getenv('COOKIE_SECURE','1')=='1', SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_NAME=os.environ.get('SESSION_COOKIE_NAME') or 'ledger_session',
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12), MAX_CONTENT_LENGTH=131072)
    if config: app.config.update(config)
    if os.getenv('TRUST_PROXY','0')=='1': app.wsgi_app=ProxyFix(app.wsgi_app,x_for=1,x_proto=1,x_host=1)
    cipher=Fernet(app.config['ENCRYPTION_KEY'])
    def enc(s): return cipher.encrypt(s.encode()).decode() if s else None
    def dec(s): return cipher.decrypt(s.encode()).decode() if s else None
    def db():
        if 'db' not in g:
            g.db=sqlite3.connect(app.config['DATABASE'],timeout=15)
            g.db.row_factory=sqlite3.Row
            g.db.execute('PRAGMA foreign_keys=ON')
            g.db.execute('PRAGMA busy_timeout=15000')
        return g.db
    def now(): return datetime.now(KST).isoformat()
    def digest(s): return hashlib.sha256(s.encode()).hexdigest()
    def code_digest(s): return hmac.new(app.secret_key.encode(),s.encode(),hashlib.sha256).hexdigest()
    def one(sql,args=()): return db().execute(sql,args).fetchone()
    def fail(message,status=400): return jsonify(error=message),status
    def body():
        b=request.get_json(silent=True)
        if not isinstance(b,dict): raise ValueError('JSON 객체를 보내세요.')
        return b
    def password_valid(p):
        if not isinstance(p,str) or not 12<=len(p)<=128: raise ValueError('비밀번호는 12~128자여야 합니다.')
    def limit(key,count=10,seconds=300):
        key=digest(key); t=int(time.time())
        db().execute('INSERT INTO limits VALUES(?,1,?) ON CONFLICT(key) DO UPDATE SET count=CASE WHEN expires<=? THEN 1 ELSE count+1 END, expires=CASE WHEN expires<=? THEN ? ELSE expires END',(key,t+seconds,t,t,t+seconds))
        row=one('SELECT count FROM limits WHERE key=?',(key,)); db().commit()
        if row['count']>count:
            from werkzeug.exceptions import TooManyRequests
            raise TooManyRequests('시도 횟수를 초과했습니다. 잠시 후 다시 시도하세요.')
    def require(fn):
        @wraps(fn)
        def wrap(*a,**kw):
            if not g.user: return fail('로그인이 필요합니다.',401)
            return fn(*a,**kw)
        return wrap
    def otp_check(user,code):
        if not user['otp']: return True
        totp=pyotp.TOTP(dec(user['otp'])); step=int(time.time())//30
        for s in [step-1,step,step+1]:
            if s>user['otp_last'] and hmac.compare_digest(totp.at(s*30),str(code)):
                cur=db().execute('UPDATE users SET otp_last=? WHERE id=? AND otp_last<?',(s,user['id'],s)); db().commit()
                return cur.rowcount==1
        return False
    def reauth(b):
        limit('reauth:'+str(g.user['id']))
        if not check_password_hash(g.user['password'],str(b.get('password',''))) or not otp_check(g.user,b.get('otp','')):
            raise ValueError('현재 비밀번호 또는 OTP를 확인하세요.')
    def push(user,message):
        result=requests.post('https://api.pushover.net/1/messages.json',data={'token':dec(user['push_token']),'user':dec(user['push_user']),'message':message,'title':app.config['SITE_NAME']},timeout=12)
        result.raise_for_status()
        if result.json().get('status')!=1: raise ValueError('Pushover 전송 실패')
    def challenge(user,kind):
        cid=secrets.token_urlsafe(24); code=f'{secrets.randbelow(1000000):06}'
        db().execute('UPDATE challenges SET used=1 WHERE user_id=? AND kind=?',(user['id'],kind))
        db().execute('INSERT INTO challenges(id,user_id,kind,code,expires) VALUES(?,?,?,?,?)',(cid,user['id'],kind,code_digest(cid+code),int(time.time())+300)); db().commit()
        try: push(user,f'인증번호 {code}\n5분 이내에 입력하세요. 요청하지 않았다면 무시하세요.')
        except Exception:
            db().execute('UPDATE challenges SET used=1 WHERE id=?',(cid,)); db().commit(); raise
        return cid
    def verify_challenge(cid,code,kind,uid=None):
        db().execute('BEGIN IMMEDIATE')
        row=one('SELECT * FROM challenges WHERE id=? AND kind=?',(cid,kind))
        if not row or row['used'] or row['expires']<time.time() or row['attempts']>=5 or (uid is not None and row['user_id']!=uid):
            db().rollback(); return None
        db().execute('UPDATE challenges SET attempts=attempts+1 WHERE id=?',(cid,))
        ok=hmac.compare_digest(row['code'],code_digest(cid+str(code)))
        if ok: db().execute('UPDATE challenges SET used=1 WHERE id=?',(cid,))
        db().commit()
        return row['user_id'] if ok else None

    @app.teardown_appcontext
    def close(exc):
        if 'db' in g: g.db.close()
    @app.before_request
    def before():
        g.user=None
        if session.get('uid'):
            u=one('SELECT * FROM users WHERE id=?',(session['uid'],))
            if u and u['epoch']==session.get('epoch'): g.user=u
            else: session.clear()
        if request.method in ['POST','PATCH','DELETE','PUT'] and request.path!='/api/v1/notifications':
            if not session.get('csrf') or not hmac.compare_digest(session['csrf'],request.headers.get('X-CSRF-Token','')):
                return fail('화면을 새로고침한 뒤 다시 시도하세요.',403)
    @app.after_request
    def headers(r):
        r.headers['X-Content-Type-Options']='nosniff'
        r.headers['Referrer-Policy']='same-origin'
        r.headers['X-Frame-Options']='DENY'
        r.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
        r.headers['Cache-Control']='no-store' if not request.path.startswith('/static/') else 'public, max-age=3600'
        return r
    @app.errorhandler(ValueError)
    def bad(e): return fail(str(e))
    @app.errorhandler(429)
    def throttled(e): return fail('시도 횟수를 초과했습니다. 잠시 후 다시 시도하세요.',429)
    @app.errorhandler(413)
    def too_big(e): return fail('요청 크기가 너무 큽니다.',413)
    @app.get('/')
    def home(): return render_template('index.html')
    @app.get('/healthz')
    def health(): one('SELECT 1'); return jsonify(status='ok')
    lc.install(app,db,require,body,fail)
    @app.get('/api/session')
    def me():
        session.setdefault('csrf',secrets.token_urlsafe(32))
        u=g.user
        cat_items=lc.load(db(),u['id'])[1] if u else []
        return jsonify(passkey_origin=app.config['PASSKEY_ORIGIN'],csrf=session['csrf'],user={'username':u['username'],'admin':bool(u['admin']),'otp_enabled':bool(u['otp']),'push_verified':bool(u['push_verified'])} if u else None,categories=[x['name'] for x in cat_items] if u else CATEGORIES,category_styles=cat_items,flows=FLOWS)
    @app.post('/api/login')
    def login():
        b=body(); name=str(b.get('username','')).strip()
        limit('login-ip:'+str(request.remote_addr),30); limit('login-user:'+name,10)
        u=one('SELECT * FROM users WHERE username=?',(name,))
        if not check_password_hash(u['password'] if u else app.config['DUMMY_HASH'],str(b.get('password',''))): return fail('ID 또는 비밀번호를 확인하세요.',401)
        if not otp_check(u,b.get('otp','')): return fail('OTP 인증번호를 확인하세요.',401)
        return sign_in(u)

    def sign_in(u):
        session.clear(); session.update(uid=u['id'],epoch=u['epoch'],csrf=secrets.token_urlsafe(32)); session.permanent=True
        return jsonify(ok=True)
    money_passkeys.install(app, db, one, require, reauth, body, limit, fail, now, digest, sign_in)

    @app.post('/api/logout')
    def logout(): session.clear(); return jsonify(ok=True)
    @app.post('/api/password')
    @require
    def password():
        b=body(); reauth(b); password_valid(b.get('new_password'))
        db().execute('UPDATE users SET password=?,epoch=epoch+1 WHERE id=?',(generate_password_hash(b['new_password']),g.user['id'])); db().commit()
        session.clear(); return jsonify(ok=True)
    @app.post('/api/recovery/request')
    def recovery_request():
        b=body(); name=str(b.get('username','')); limit('reset-ip:'+str(request.remote_addr),5,900); limit('reset-user:'+name,3,900)
        u=one('SELECT * FROM users WHERE username=?',(name,)); cid=secrets.token_urlsafe(24)
        if u and u['push_verified']:
            try: cid=challenge(u,'reset')
            except Exception: app.logger.warning('Password recovery delivery failed')
        return jsonify(challenge_id=cid,message='등록된 Pushover가 있으면 인증번호가 발송됩니다.')
    @app.post('/api/recovery/confirm')
    def recovery_confirm():
        b=body(); password_valid(b.get('new_password')); limit('reset-verify:'+str(request.remote_addr),15,900)
        uid=verify_challenge(str(b.get('challenge_id','')),b.get('code',''),'reset')
        if not uid: return fail('인증번호가 틀렸거나 만료되었습니다.')
        db().execute('UPDATE users SET password=?,epoch=epoch+1 WHERE id=?',(generate_password_hash(b['new_password']),uid))
        db().execute('DELETE FROM passkeys WHERE user_id=?',(uid,))
        db().execute('UPDATE tokens SET revoked=1 WHERE user_id=?',(uid,)); db().commit(); session.clear()
        return jsonify(ok=True,message='비밀번호를 변경했습니다. 패스키와 자동화 토큰을 다시 등록하세요.')
    @app.post('/api/pushover')
    @require
    def pushover():
        b=body(); reauth(b)
        for k in ['user_key','app_token']:
            if not re.fullmatch('[A-Za-z0-9]{30}',str(b.get(k,''))): raise ValueError('Pushover 키 형식을 확인하세요.')
        db().execute('UPDATE users SET push_user=?,push_token=?,push_verified=0 WHERE id=?',(enc(b['user_key']),enc(b['app_token']),g.user['id'])); db().commit()
        try: cid=challenge(one('SELECT * FROM users WHERE id=?',(g.user['id'],)),'push')
        except Exception: return fail('Pushover 전송에 실패했습니다. 키와 서버 연결을 확인하세요.',502)
        return jsonify(challenge_id=cid)
    @app.post('/api/pushover/verify')
    @require
    def pushover_verify():
        b=body(); limit('push-verify:'+str(g.user['id']))
        if not verify_challenge(str(b.get('challenge_id','')),b.get('code',''),'push',g.user['id']): return fail('인증번호가 틀렸거나 만료되었습니다.')
        db().execute('UPDATE users SET push_verified=1 WHERE id=?',(g.user['id'],)); db().commit(); return jsonify(ok=True)
    @app.post('/api/otp/setup')
    @require
    def otp_setup():
        b=body(); reauth(b)
        if g.user['otp']: raise ValueError('OTP가 이미 활성화되어 있습니다.')
        secret=pyotp.random_base32(); db().execute('UPDATE users SET otp_pending=? WHERE id=?',(enc(secret),g.user['id'])); db().commit()
        uri=pyotp.TOTP(secret).provisioning_uri(name=g.user['username'],issuer_name=app.config['SITE_NAME'])
        img=qrcode.make(uri,image_factory=qrcode.image.svg.SvgPathImage); out=io.BytesIO(); img.save(out)
        import base64
        return jsonify(secret=secret,uri=uri,qr='data:image/svg+xml;base64,'+base64.b64encode(out.getvalue()).decode())
    @app.post('/api/otp/enable')
    @require
    def otp_enable():
        b=body(); limit('otp:'+str(g.user['id']))
        if not g.user['otp_pending'] or not pyotp.TOTP(dec(g.user['otp_pending'])).verify(str(b.get('code','')),valid_window=0): raise ValueError('OTP 인증번호를 확인하세요.')
        db().execute('UPDATE users SET otp=otp_pending,otp_pending=NULL,otp_last=?,epoch=epoch+1 WHERE id=?',(int(time.time())//30,g.user['id'])); db().commit(); session.clear()
        return jsonify(ok=True)
    @app.post('/api/otp/disable')
    @require
    def otp_disable():
        reauth(body()); db().execute('UPDATE users SET otp=NULL,otp_pending=NULL,otp_last=-1,epoch=epoch+1 WHERE id=?',(g.user['id'],)); db().commit(); session.clear(); return jsonify(ok=True)
    @app.route('/api/tokens',methods=['GET','POST'])
    @require
    def tokens():
        if request.method=='GET': return jsonify([dict(r) for r in db().execute('SELECT id,label,created,last_used,revoked FROM tokens WHERE user_id=? ORDER BY id DESC',(g.user['id'],))])
        b=body(); reauth(b); label=str(b.get('label','아이폰'))[:80]; token='am_'+secrets.token_urlsafe(32)
        db().execute('INSERT INTO tokens(user_id,label,digest,created) VALUES(?,?,?,?)',(g.user['id'],label,digest(token),now())); db().commit(); return jsonify(token=token)
    @app.delete('/api/tokens/<int:tid>')
    @require
    def revoke(tid):
        db().execute('UPDATE tokens SET revoked=1 WHERE id=? AND user_id=?',(tid,g.user['id'])); db().commit(); return jsonify(ok=True)

    def insert_tx(uid,nid,t):
        rule=one('SELECT * FROM rules WHERE user_id=? AND merchant=?',(uid,t['merchant']))
        if rule:
            t['category']=rule['category']
            if t['data'].get('payment_method') == '계좌' and t['flow'] in ('미확정','입금'):
                requested=rule['flow']
                kind=t['data'].get('transaction_type')
                if requested in ['이체','미확정'] or (kind=='입금' and requested in ['수입','입금','환불']) or (kind=='출금' and requested in ['지출','카드대금정산']): t['flow']=requested
        cur=db().execute('INSERT INTO transactions(user_id,notification_id,data,occurred,time_basis,amount,currency,flow,category,merchant,review,created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(uid,nid,dump(t['data']),t['occurred'],t['time_basis'],t['amount'],t['currency'],t['flow'],t['category'],t['merchant'],t['review'],now()))
        tid=cur.lastrowid
        # Propose matches for full cancellations only. Partial refunds stay reviewable.
        rows=db().execute('SELECT * FROM transactions WHERE user_id=? AND matched_id IS NULL AND currency=? AND merchant=? AND flow IN (?,?)',(uid,t['currency'],t['merchant'],'지출','환불')).fetchall()
        for refund in rows:
            rd=json.loads(refund['data'])
            if refund['flow']!='환불' or rd.get('transaction_type')!='취소' or rd.get('payment_method')!='카드': continue
            if not rd.get('card_number'): continue
            candidates=[]
            for charge in rows:
                cd=json.loads(charge['data'])
                age=(timestamp(refund['occurred'])-timestamp(charge['occurred'])).total_seconds()
                if one('SELECT matched_id FROM transactions WHERE id=?',(charge['id'],))['matched_id'] is None and charge['flow']=='지출' and cd.get('payment_method')=='카드' and cd.get('card_number')==rd.get('card_number') and cd.get('card_company')==rd.get('card_company') and Decimal(charge['amount'])==Decimal(refund['amount']) and 0<=age<=86400*90:
                    candidates.append(charge)
            if len(candidates)==1:
                c=candidates[0]
                db().execute('UPDATE transactions SET matched_id=? WHERE id=? AND matched_id IS NULL',(c['id'],refund['id']))
                db().execute('UPDATE transactions SET matched_id=? WHERE id=? AND matched_id IS NULL',(refund['id'],c['id']))
        return tid
    import ledger_review
    ledger_review.install(app,db,require,fail)
    import ledger_ai
    ingest_raw,expire_ai=ledger_ai.install(app,db,require,body,reauth,enc,dec,digest,fail,insert_tx)

    import ledger_shortcuts
    ledger_shortcuts.install(app,require,data,reauth,limit)

    @app.post('/api/v1/notifications')
    def ingest():
        auth=request.headers.get('Authorization','')
        token=one('SELECT * FROM tokens WHERE digest=? AND revoked=0',(digest(auth[7:]),)) if auth.startswith('Bearer ') else None
        if not token: return fail('유효한 수집 토큰이 필요합니다.',401)
        uid=token['user_id']; limit('ingest:'+str(uid),120,60)
        payload=request.get_json(silent=True)
        if isinstance(payload,dict) and 'raw_message' in payload and 'ai_response' not in payload:
            return ingest_raw(uid,token,payload)
        legacy=isinstance(payload,dict) and 'ai_response' in payload
        if legacy:
            b=payload
            event=str(b.get('event_id',''))
            received=timestamp(b.get('received_at'))
            raw=b.get('raw_message'); value=b.get('ai_response')
            if not isinstance(raw,str) or not raw.strip() or len(raw)>16000: raise ValueError('알림 원문이 필요합니다.')
            pd=digest(dump({'raw':raw,'received':received.isoformat(),'response':value}))
        else:
            b={}
            event=request.headers.get('Idempotency-Key','')
            received=datetime.now(KST)
            raw=''
            # Keep the model response unchanged, including invalid output, for review.
            value=payload if payload is not None else request.get_data(as_text=True)
            canonical=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))
            pd=digest('direct-v1:'+canonical)
        if not re.fullmatch('[A-Za-z0-9_-]{8,128}',event):
            raise ValueError('Idempotency-Key 헤더에 UUID를 넣으세요. 기존 방식은 event_id를 사용합니다.')
        db().execute('BEGIN IMMEDIATE')
        old=one('SELECT * FROM notifications WHERE user_id=? AND event_id=?',(uid,event))
        if old:
            db().rollback()
            if old['payload_digest']!=pd: return fail('같은 event_id에 다른 내용이 전송되었습니다.',409)
            return jsonify(id=old['id'],status=old['status'],duplicate=True)
        status='saved'; error=None; t=None
        if '카드 간편결제' in raw and ('네이버페이' in raw or b.get('source')=='네이버페이'):
            status='ignored'; error='카드사 알림으로 등록하는 거래입니다.'
        else:
            try:
                t,error=normalize(value,raw,received,lc.names(db(),uid))
                status='ignored' if t is None else ('review' if t['review'] else 'saved')
            except (ValueError,TypeError,KeyError,OverflowError):
                status='invalid'; error='AI 응답의 필드·금액·날짜를 확인하세요.'
        cur=db().execute('INSERT INTO notifications(user_id,event_id,raw,response,received,status,error,payload_digest) VALUES(?,?,?,?,?,?,?,?)',(uid,event,raw,dump(value),received.isoformat(),status,error,pd))
        nid=cur.lastrowid
        if t: insert_tx(uid,nid,t)
        db().execute('UPDATE tokens SET last_used=? WHERE id=?',(now(),token['id'])); db().commit()
        return jsonify(id=nid,status=status,message=error),201

    def tx_rows(convert=True):
        uid=g.user['id']; start=request.args.get('start',''); end=request.args.get('end','')
        sql='SELECT * FROM transactions WHERE user_id=?'; args=[uid]
        for field,val in [('>=',start),('<=',end)]:
            if val:
                datetime.strptime(val,'%Y-%m-%d')
                sql+=f' AND substr(occurred,1,10){field}?'; args.append(val)
        q=request.args.get('q','')[:100]
        if q: sql+=' AND (merchant LIKE ? OR note LIKE ?)'; args += ['%'+q+'%']*2
        category=request.args.get('category','')
        if category: sql+=' AND category=?'; args.append(category)
        if request.args.get('review')=='1': sql+=' AND review=1'
        rows = [dict(r) for r in db().execute(sql+' ORDER BY occurred DESC,id DESC',args)]
        if convert: usd_fx.enrich(db(),rows)
        return rows
    @app.get('/api/transactions')
    @require
    def transactions():
        rows=tx_rows(); page=max(1,int(request.args.get('page',1)))
        for r in rows: r['data']=json.loads(r['data'])
        return jsonify(total=len(rows),page=page,items=rows[(page-1)*50:page*50])
    @app.patch('/api/transactions/<int:tid>')
    @require
    def edit(tid):
        db().execute('BEGIN IMMEDIATE')
        b=body(); row=one('SELECT * FROM transactions WHERE id=? AND user_id=?',(tid,g.user['id']))
        if not row: return fail('거래를 찾을 수 없습니다.',404)
        cat=b.get('category',row['category']); flow=b.get('flow',row['flow'])
        if cat not in lc.names(db(),g.user['id']) or flow not in FLOWS: raise ValueError('분류를 확인하세요.')
        note=str(b.get('note',row['note']))[:1000]
        ledger_review.edit(db(),row,b,cat,flow,note)
        if b.get('save_rule'):
            db().execute('INSERT INTO rules(user_id,merchant,category,flow) VALUES(?,?,?,?) ON CONFLICT(user_id,merchant) DO UPDATE SET category=excluded.category,flow=excluded.flow',(g.user['id'],row['merchant'],cat,flow))
        db().commit(); return jsonify(ok=True)
    @app.delete('/api/transactions/<int:tid>')
    @require
    def delete_transaction(tid):
        db().execute('BEGIN IMMEDIATE')
        row=one('SELECT * FROM transactions WHERE id=? AND user_id=?',(tid,g.user['id']))
        if not row:
            db().rollback()
            return fail('거래를 찾을 수 없습니다.',404)
        # Keep other financial events, but unlink their references atomically.
        db().execute('UPDATE transactions SET matched_id=NULL,review=1 WHERE matched_id=? AND user_id=?',(tid,g.user['id']))
        db().execute('DELETE FROM transactions WHERE id=? AND user_id=?',(tid,g.user['id']))
        if row['notification_id'] is not None:
            db().execute("UPDATE notifications SET status='deleted',error=? WHERE id=? AND user_id=?",('사용자가 거래를 삭제했습니다. 동일 UUID 재전송은 재등록하지 않습니다.',row['notification_id'],g.user['id']))
        db().commit()
        return jsonify(ok=True,deleted_id=tid)

    @app.post('/api/transactions')
    @require
    def manual():
        db().execute('BEGIN IMMEDIATE')
        b=body(); amount=decimal_value(b.get('amount'),True); cat=b.get('category'); flow=b.get('flow')
        if cat not in lc.names(db(),g.user['id']) or flow not in FLOWS: raise ValueError('분류를 확인하세요.')
        occurred=timestamp(b.get('occurred')).isoformat(); currency=b.get('currency','KRW')
        if not re.fullmatch('[A-Z]{3}',str(currency)): raise ValueError('통화를 확인하세요.')
        merchant=str(b.get('merchant','수동 입력'))[:500]
        t=dict(data={'payment_method':'수동','amount':amount,'currency':currency,'category':cat},occurred=occurred,time_basis='직접 입력',amount=amount,currency=currency,category=cat,flow=flow,merchant=merchant,review=0)
        tid=insert_tx(g.user['id'],None,t); db().commit(); return jsonify(id=tid),201
    @app.get('/api/notifications')
    @require
    def inbox():
        expire_ai(g.user["id"])
        rows=db().execute('SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 100',(g.user['id'],)).fetchall()
        result=[dict(r) for r in rows]
        if result:
            flags={r['notification_id']:r['review'] for r in db().execute(
                'SELECT notification_id,review FROM transactions WHERE user_id=? AND notification_id IN ('+','.join('?' for _ in result)+')',
                [g.user['id']]+[n['id'] for n in result])}
            for n in result:
                if n['id'] in flags and n['status'] in ('review','saved'):
                    n['status']='review' if flags[n['id']] else 'saved'
        return jsonify(result)
    @app.post('/api/notifications/<int:nid>/retry')
    @require
    def retry(nid):
        b=body(); db().execute('BEGIN IMMEDIATE'); n=one('SELECT * FROM notifications WHERE id=? AND user_id=?',(nid,g.user['id']))
        if not n or n['status']!='invalid': db().rollback(); return fail('실패한 알림만 재처리할 수 있습니다.')
        t,error=normalize(b.get('ai_response'),n['raw'],timestamp(n['received']),lc.names(db(),g.user['id']))
        status='ignored' if t is None else ('review' if t['review'] else 'saved')
        if t: insert_tx(g.user['id'],nid,t)
        db().execute('UPDATE notifications SET status=?,error=?,response=? WHERE id=?',(status,error,dump(b['ai_response']),nid)); db().commit(); return jsonify(ok=True)
    @app.get('/api/calendar')
    @require
    def spending_calendar():
        start = datetime.strptime(request.args.get('start',''),'%Y-%m-%d')
        end = datetime.strptime(request.args.get('end',''),'%Y-%m-%d')
        if not 0 <= (end-start).days <= 30:
            return fail('한 달 이내의 기간을 선택하세요.')
        selected=request.args.get('currency','ALL')
        groups,totals={},{}
        pending=converted=0
        for row in tx_rows(convert=selected=='KRW'):
            if row['flow'] not in ('지출','환불'):
                continue
            code=row['currency']
            value=row['amount']
            if selected=='KRW' and code=='USD':
                if not row.get('krw_estimate'):
                    pending+=1
                    continue
                code,value='KRW',row['krw_estimate']
                converted+=1
            elif selected not in ('ALL',code):
                continue
            amount=Decimal(value)*(-1 if row['flow']=='환불' else 1)
            day=groups.setdefault(row['occurred'][:10],{'items':[],'totals':{}})
            for bucket in [totals,day['totals']]:
                bucket[code]=bucket.get(code,Decimal(0))+amount
            day['items'].append(dict(merchant=row['merchant'],time=row['occurred'][11:16],
                currency=code,amount=str(amount),original=row['amount'],unit=row['currency']))
        return jsonify(days=groups,totals=totals,fx_pending=pending,fx_count=converted,currency=selected)

    @app.get('/api/summary')
    @require
    def summary():
        if request.args.get('currency') == 'ALL':
            daily, monthly = {}, {}
            for row in tx_rows(convert=False):
                if row['flow'] not in ('지출','환불'):
                    continue
                unit = row['currency']
                value = Decimal(row['amount']) * (-1 if row['flow']=='환불' else 1)
                bucket = daily.setdefault(row['occurred'][:10], {})
                bucket[unit] = bucket.get(unit,Decimal(0)) + value
                monthly[unit] = monthly.get(unit,Decimal(0)) + value
            def strings(amounts):
                return {k:str(v) for k,v in amounts.items()}
            return jsonify(currency='ALL',currency_totals=strings(monthly),
                           currency_days={d:strings(v) for d,v in daily.items()})
        rows=tx_rows(); currency=request.args.get('currency','KRW'); totals={}; cats={}; days={}; merchants={}; weekdays={}; cards={}; months={}; review=0
        for r in rows:
            if r['review']: review+=1
            amount=Decimal(r['amount']); c=r['currency']; flow=r['flow']; date=r['occurred'][:10]
            total=totals.setdefault(c,{'income':Decimal(0),'expense':Decimal(0)})
            if flow=='수입': total['income']+=amount
            net=amount if flow=='지출' else -amount if flow=='환불' else Decimal(0)
            total['expense']+=net
            if r.get('krw_estimate') is not None:
                converted = Decimal(r['krw_estimate']) * (-1 if flow=='환불' else 1)
                totals.setdefault('KRW',{'income':Decimal(0),'expense':Decimal(0)})['expense'] += converted
                if currency=='KRW':
                    c,net='KRW',converted
            if c==currency:
                for bucket,key in [(cats,r['category']),(days,date),(merchants,r['merchant']),(months,date[:7]),(weekdays,str(datetime.fromisoformat(date).weekday()))]: bucket[key]=bucket.get(key,Decimal(0))+net
                d=json.loads(r['data']); key=' '.join(str(d.get(k) or '') for k in ['card_company','card_number','card_label']).strip() or d.get('payment_method','기타')
                cards[key]=cards.get(key,Decimal(0))+net
        def values(d): return {k:str(v) for k,v in d.items()}
        return jsonify(fx_pending=sum(bool(r.get('fx_pending')) for r in rows),
                       fx_count=sum('krw_estimate' in r for r in rows), totals={k:values(v) for k,v in totals.items()},categories=values(cats),days=values(days),merchants=values(merchants),weekdays=values(weekdays),cards=values(cards),months=values(months),review=review,count=len(rows),currency=currency)
    @app.route('/api/budget',methods=['GET','POST'])
    @require
    def budget():
        b=body() if request.method=='POST' else request.args; month=b.get('month','')
        datetime.strptime(month,'%Y-%m')
        if request.method=='POST':
            amount=decimal_value(b.get('amount'),True)
            db().execute('INSERT INTO budgets VALUES(?,?,?) ON CONFLICT(user_id,month) DO UPDATE SET amount=excluded.amount',(g.user['id'],month,amount)); db().commit()
        r=one('SELECT amount FROM budgets WHERE user_id=? AND month=?',(g.user['id'],month)); return jsonify(amount=r['amount'] if r else None)
    @app.route('/api/rules',methods=['GET','DELETE'])
    @require
    def rules():
        if request.method=='DELETE': db().execute('DELETE FROM rules WHERE id=? AND user_id=?',(int(body()['id']),g.user['id'])); db().commit()
        return jsonify([dict(r) for r in db().execute('SELECT * FROM rules WHERE user_id=?',(g.user['id'],))])
    @app.get('/api/export')
    @require
    def export():
        out=io.StringIO(); out.write('\ufeff'); w=csv.writer(out); w.writerow(['일시','거래처','금액','통화','구분','카테고리','메모','예상 원화(USD)','적용 환율','환율 기준일'])
        for r in tx_rows():
            cells=[r[k] for k in ['occurred','merchant','amount','currency','flow','category','note']]+[r.get(k,'') for k in ('krw_estimate','fx_rate','fx_date')]
            w.writerow(["'"+str(v) if str(v).startswith(('=','+','-','@','\t','\r')) else v for v in cells])
        return Response(out.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=transactions.csv'})
    @app.post('/api/users')
    @require
    def add_user():
        if not g.user['admin']: return fail('관리자만 사용할 수 있습니다.',403)
        b=body(); reauth(b); create_user(b.get('username',''),b.get('new_password',''),False); return jsonify(ok=True),201
    def create_user(username,password,admin=False):
        if not re.fullmatch('[A-Za-z0-9_.-]{3,40}',username): raise ValueError('ID는 영문·숫자·_.- 3~40자입니다.')
        password_valid(password)
        try: db().execute('INSERT INTO users(username,password,admin) VALUES(?,?,?)',(username,generate_password_hash(password),int(admin))); db().commit()
        except sqlite3.IntegrityError: raise ValueError('이미 사용 중인 ID입니다.')
    @app.cli.command('create-user')
    @click.argument('username')
    @click.option('--admin',is_flag=True)
    @click.password_option(confirmation_prompt=True)
    def create_user_command(username,admin,password): create_user(username,password,admin); click.echo('사용자를 생성했습니다.')
    @app.cli.command('reset-user')
    @click.argument('username')
    @click.password_option(confirmation_prompt=True)
    def reset_user_command(username,password):
        password_valid(password); u=one('SELECT id FROM users WHERE username=?',(username,))
        if not u: raise click.ClickException('사용자가 없습니다.')
        db().execute('UPDATE users SET password=?,otp=NULL,otp_pending=NULL,epoch=epoch+1 WHERE id=?',(generate_password_hash(password),u['id']))
        db().execute('DELETE FROM passkeys WHERE user_id=?',(u['id'],))
        db().execute('UPDATE tokens SET revoked=1 WHERE user_id=?',(u['id'],)); db().commit(); click.echo('비밀번호 초기화 및 OTP·패스키·토큰 해제를 완료했습니다.')
    @app.cli.command('backup')
    @click.argument('destination')
    def backup(destination):
        target=sqlite3.connect(destination); db().backup(target); target.close(); os.chmod(destination,0o600); click.echo('DB 백업 완료. data의 키 파일도 별도로 보관하세요.')
    with app.app_context():
        db().execute(usd_fx.SCHEMA)
        db().executescript(Path(__file__).with_name('schema.sql').read_text()); db().commit()
    app.config['DUMMY_HASH']=generate_password_hash(secrets.token_urlsafe(32))
    return app

if __name__=='__main__':
    create_app().run(host='127.0.0.1',port=8096)
