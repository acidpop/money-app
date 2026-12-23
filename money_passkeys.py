from webauthn.helpers import bytes_to_base64url
import json
import os
import re
import secrets
import sqlite3
import time
from flask import g, jsonify, request, session
import webauthn as wa
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor,
    ResidentKeyRequirement, UserVerificationRequirement,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS passkey_users(
 user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
 handle BLOB NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS passkeys(
 id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 label TEXT NOT NULL, credential BLOB NOT NULL UNIQUE, public_key BLOB NOT NULL,
 counter INTEGER NOT NULL, created TEXT NOT NULL, last_used TEXT);
CREATE TABLE IF NOT EXISTS passkey_requests(
 sid TEXT PRIMARY KEY, kind TEXT NOT NULL, challenge BLOB NOT NULL,
 uid INTEGER, epoch INTEGER, label TEXT, expires INTEGER NOT NULL);
"""

def install(app, db, one, require, reauth, body, limit, fail, now, digest, sign_in):
    host = os.getenv('PASSKEY_HOST', 'money.youdomain.com').lower().strip()
    if not re.fullmatch(r'[a-z0-9.-]+', host):
        raise RuntimeError('PASSKEY_HOST에는 도메인만 입력하세요.')
    origin = 'https://' + host
    app.config['PASSKEY_ORIGIN'] = origin
    uv = UserVerificationRequirement.REQUIRED
    with app.app_context():
        db().executescript(SCHEMA)

    def check():
        if request.headers.get('Origin') != origin:
            raise ValueError('패스키 접속 주소를 확인하세요. ' + origin)
        limit('pk:'+str(request.remote_addr), 60)
        return digest(session['csrf'])

    def start(sid, kind, options, label=None):
        u = g.user
        db().execute('DELETE FROM passkey_requests WHERE expires<=?', (time.time(),))
        db().execute('INSERT OR REPLACE INTO passkey_requests VALUES(?,?,?,?,?,?,?)',
                     (sid, kind, options.challenge, u['id'] if u else None,
                      u['epoch'] if u else None, label, int(time.time())+150))
        db().commit()
        return jsonify(json.loads(wa.options_to_json(options)))

    def finish(kind):
        sid = check()
        db().execute('BEGIN IMMEDIATE')
        row = one('SELECT * FROM passkey_requests WHERE sid=? AND kind=?', (sid,kind))
        db().execute('DELETE FROM passkey_requests WHERE sid=?', (sid,))
        db().commit()
        if not row or row['expires'] <= time.time() or row['uid'] != (g.user['id'] if g.user else None):
            raise ValueError('인증 요청이 만료되었습니다. 다시 시도하세요.')
        return row

    def verify(fn, row, data, **kwargs):
        try:
            return fn(credential=data, expected_challenge=row['challenge'],
                      expected_rp_id=host, expected_origin=origin,
                      require_user_verification=True, **kwargs)
        except Exception:
            raise ValueError('패스키를 확인하지 못했습니다. 다시 시도하세요.') from None

    @app.get('/api/passkeys')
    @require
    def list_keys():
        rows = db().execute('SELECT id,label,created,last_used FROM passkeys WHERE user_id=? ORDER BY id DESC', (g.user['id'],))
        return jsonify([dict(r) for r in rows])

    @app.post('/api/passkeys/register/options')
    @require
    def begin_registration():
        sid = check()
        b = body()
        label = str(b.get('label') or '').strip()
        if not 1 <= len(label) <= 40:
            return fail('패스키 이름을 1~40자로 입력하세요.')
        reauth(b)
        uid = g.user['id']
        db().execute('INSERT OR IGNORE INTO passkey_users VALUES(?,?)',(uid,secrets.token_bytes(32)))
        handle = one('SELECT handle FROM passkey_users WHERE user_id=?',(uid,))['handle']
        existing = db().execute('SELECT credential FROM passkeys WHERE user_id=?',(uid,))
        options = wa.generate_registration_options(
            rp_id=host, rp_name=app.config['SITE_NAME'], user_name=g.user['username'], user_id=handle,
            timeout=120000, exclude_credentials=[PublicKeyCredentialDescriptor(id=r[0]) for r in existing],
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.REQUIRED, require_resident_key=True, user_verification=uv))
        return start(sid,'register',options,label)

    @app.post('/api/passkeys/register/verify')
    @require
    def end_registration():
        row = finish('register')
        reg = verify(wa.verify_registration_response,row,body())
        try:
            cur = db().execute("""INSERT INTO passkeys(user_id,label,credential,public_key,counter,created)
                SELECT id,?,?,?,?,? FROM users WHERE id=? AND epoch=?""",
                (row['label'],reg.credential_id,reg.credential_public_key,reg.sign_count,now(),row['uid'],row['epoch']))
            if not cur.rowcount:
                return fail('다시 로그인하세요.',403)
            db().commit()
        except sqlite3.IntegrityError:
            return fail('이미 등록된 패스키입니다.',409)
        return jsonify(ok=True)

    @app.post('/api/passkeys/login/options')
    def begin_login():
        sid = check()
        if g.user:
            return fail('이미 로그인했습니다.')
        return start(sid,'login',wa.generate_authentication_options(rp_id=host,timeout=120000,user_verification=uv))

    @app.post('/api/passkeys/login/verify')
    def end_login():
        row = finish('login')
        data = body()
        if g.user or not isinstance(data.get('response'),dict):
            return fail('로그인 요청을 확인하세요.')
        db().execute('BEGIN IMMEDIATE')
        key = one("""SELECT p.*,h.handle FROM passkeys p JOIN passkey_users h USING(user_id)
                     WHERE p.credential=?""",(wa.base64url_to_bytes(str(data.get('rawId',''))),))
        if not key or data['response'].get('userHandle') != bytes_to_base64url(key['handle']):
            return fail('등록된 패스키를 확인하세요.',401)
        result = verify(wa.verify_authentication_response,row,data,
                        credential_public_key=key['public_key'],credential_current_sign_count=key['counter'])
        if result.credential_id != key['credential']:
            return fail('패스키 인증 실패',401)
        u = one('SELECT * FROM users WHERE id=?',(key['user_id'],))
        db().execute('UPDATE passkeys SET counter=?,last_used=? WHERE id=?',(result.new_sign_count,now(),key['id']))
        db().commit()
        return sign_in(u)

    @app.delete('/api/passkeys/<int:kid>')
    @require
    def revoke_passkey(kid):
        reauth(body())
        uid = g.user['id']
        if not db().execute('DELETE FROM passkeys WHERE id=? AND user_id=?',(kid,uid)).rowcount:
            return fail('등록 내역이 없습니다.',404)
        if not db().execute('UPDATE users SET epoch=epoch+1 WHERE id=? AND epoch=?',(uid,g.user['epoch'])).rowcount:
            return fail('다시 로그인하세요.',403)
        db().commit()
        session['epoch'] = g.user['epoch']+1
        return jsonify(ok=True)
