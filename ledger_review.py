import json,hashlib,re
from decimal import Decimal
from flask import g,jsonify
from domain import decimal_value,dump,normalize,timestamp
from ledger_amount import usd_evidence
import ledger_categories as lc
import usd_fx

def version(row):
    return hashlib.sha256(dump(dict(row)).encode()).hexdigest()

def describe(row,n,names):
    r=dict(row)
    r['version']=version(row)
    data=r['data']=json.loads(r['data'])
    raw=r['raw']=(n['raw'] or '') if n else ''
    reasons=list(data.get('review_reasons') or []) if row['review'] else []
    if not all(isinstance(x,str) for x in reasons):reasons=[]
    if row['review'] and not reasons and n:
        try:
            replay,_=normalize(json.loads(n['response']),raw,timestamp(n['received']),names)
            if replay:reasons=[x for x in replay['data'].get('review_reasons',[]) if '적용했습니다' not in x]
        except (TypeError,ValueError,AttributeError,KeyError,OverflowError):pass
    if data.get('payment_method')=='카드':
        values=usd_evidence(raw)
        if len(values)==1 and (row['currency']!='USD' or Decimal(row['amount'])!=values[0]):
            r['usd_hint']=format(values[0],'.2f')
            reasons.append('원문 달러 금액과 등록 금액이 다릅니다. 원문과 대조해 주세요.')
    if row['review']:
        if row['flow']=='미확정':reasons.append('입출금 목적이 불분명합니다.')
        if row['category']=='미분류':reasons.append('카테고리를 특정하지 못했습니다.')
        if not reasons:reasons.append('기존 거래의 확인 사유가 남아 있지 않습니다. 금액과 분류를 확인하세요.')
    r['reasons']=list(dict.fromkeys(reasons))
    return r

def edit(conn,row,b,cat,flow,note):
    if b.get('version') is not None and b['version']!=version(row):
        raise ValueError('다른 화면에서 거래를 변경했습니다. 다시 열어 주세요.')
    amount=decimal_value(b.get('amount',row['amount']),True)
    unit=b.get('currency',row['currency'])
    if not isinstance(unit,str) or not re.fullmatch('[A-Z]{3}',unit):raise ValueError('통화 코드를 확인하세요.')
    changed=Decimal(amount)!=Decimal(row['amount']) or unit!=row['currency']
    if changed:
        if unit in ('KRW','JPY') and Decimal(amount)%1:raise ValueError('원화와 엔화는 정수로 입력하세요.')
        if unit=='USD':
            if Decimal(amount)*100%1:raise ValueError('USD는 소수 둘째 자리까지 입력하세요.')
            amount=format(Decimal(amount),'.2f')
    else:amount=row['amount']
    uid,tid=row['user_id'],row['id']
    linked=row['matched_id']
    if linked and (changed or flow!=row['flow']):
        peer=conn.execute('SELECT * FROM transactions WHERE id=? AND user_id=? AND matched_id=?',(linked,uid,tid)).fetchone()
        if peer:
            data=json.loads(peer['data'])
            data['review_reasons']=['연결된 거래의 금액·통화 또는 구분이 변경돼 승인·취소 연결을 해제했습니다.']
            conn.execute('UPDATE transactions SET matched_id=NULL,review=1,data=? WHERE id=? AND user_id=?',(dump(data),linked,uid))
            conn.execute("UPDATE notifications SET status='review' WHERE id=? AND user_id=?",(peer['notification_id'],uid))
        linked=None
    data=json.loads(row['data'])
    if changed:
        data.setdefault('before_manual_amount',{'amount':row['amount'],'currency':row['currency']})
        data.update(amount=amount,currency=unit)
    conn.execute("""UPDATE transactions SET amount=?,currency=?,data=?,category=?,flow=?,review=0,note=?,matched_id=?
                 WHERE id=? AND user_id=?""",(amount,unit,dump(data),cat,flow,note,linked,tid,uid))
    conn.execute("""UPDATE notifications SET status='saved',error=NULL WHERE id=? AND user_id=? AND status='review'""",
                 (row['notification_id'],uid))

def install(app,db,require,fail):
    @app.get('/api/ledger-review/<kind>/<int:key>')
    @require
    def detail(kind,key):
        uid=g.user['id']
        col={'tx':'id','notification':'notification_id'}.get(kind)
        if not col:return fail('거래를 찾지 못했습니다.',404)
        conn=db()
        row=conn.execute('SELECT * FROM transactions WHERE user_id=? AND '+col+'=?',(uid,key)).fetchone()
        if not row:return fail('거래를 찾지 못했습니다.',404)
        n=conn.execute('SELECT * FROM notifications WHERE user_id=? AND id=?',(uid,row['notification_id'])).fetchone()
        r=describe(row,n,lc.names(conn,uid))
        r['preview_available']=bool(row['review'] and r['raw'].strip() and len(r['raw'])<=4000)
        if kind=='notification':usd_fx.enrich(conn,[r])
        return jsonify(r)
