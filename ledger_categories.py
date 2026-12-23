import json
import re
import unicodedata
from flask import g, jsonify, request
from domain import CATEGORIES

SYSTEM = ('입금', '미분류', '계좌이체', '카드대금')
PALETTE = ['#4D9A84','#518AD1','#9D78CA','#D98B47','#DA6881','#359AA8','#899F4F','#76889E']
ICONS = 'tag restaurant cup bike store cart bus car gas home phone health book plane film gift bank wallet game music pet tools clothes heart evcharge parking carwash taxi lodging pastry drinks pharmacy beauty sport family computer'.split()
DEFAULTS = dict(zip('식비 카페 배달 편의점 마트 쇼핑 교통 자동차 주유충전 주거 통신 의료 교육 여행 문화 경조사 금융 급여 구독 의류 건강 반려동물'.split(),
                    'restaurant cup bike store cart cart bus car gas home phone health book plane film gift bank wallet film clothes heart pet'.split()))
DEFAULTS["입금"]="bank"
SCHEMA = """CREATE TABLE IF NOT EXISTS user_categories(
 user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
 revision INTEGER NOT NULL, items TEXT NOT NULL)"""

def load(conn, uid):
    row = conn.execute('SELECT revision,items FROM user_categories WHERE user_id=?',(uid,)).fetchone()
    if row:
        items=json.loads(row[1])
        if not any(item['name']=='입금' for item in items):
            items.append(dict(name='입금',icon='bank',color='#259b82'))
        return row[0],items
    names = list(dict.fromkeys([*CATEGORIES, *SYSTEM]))
    return 0, [dict(name=n,color=PALETTE[i%len(PALETTE)],icon=DEFAULTS.get(n,'tag')) for i,n in enumerate(names)]

def names(conn, uid):
    return [x['name'] for x in load(conn,uid)[1]]

def counts(conn, uid, table):
    return dict(conn.execute('SELECT category,count(*) FROM '+table+' WHERE user_id=? GROUP BY category',(uid,)))

def install(app, db, require, body, fail):
    with app.app_context():
        db().execute(SCHEMA)
        db().commit()

    @app.route('/api/categories',methods=['GET','POST'])
    @require
    def manage_categories():
        conn,uid=db(),g.user['id']
        write=request.method=='POST'
        conn.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        revision,items=load(conn,uid)
        transactions=counts(conn,uid,'transactions')
        rules=counts(conn,uid,'rules')
        if not write:
            conn.commit()
            return jsonify(items=items,revision=revision,counts=transactions,rules=rules,
                           icons=ICONS,palette=PALETTE,locked=SYSTEM)
        b=body()
        if b.get('revision')!=revision:
            return fail('다른 창에서 목록을 변경했습니다. 관리 화면을 다시 열어 주세요.',409)
        op=b.get('action')
        source=b.get('source')
        keys=[i['name'] for i in items]
        if op not in ('add','order') and source not in keys:
            return fail('카테고리를 확인하세요.')
        target=b.get('target')
        if op in ('add','edit'):
            name=unicodedata.normalize('NFC',str(b.get('name') or '').strip())
            if not re.fullmatch(r'[가-힣A-Za-z0-9][가-힣A-Za-z0-9 ·&()+/._-]{0,23}',name):
                return fail('한글, 영문 또는 숫자로 시작하는 이름을 24자 이내로 입력하세요.')
            if any(n.casefold()==name.casefold() for n in keys if op=='add' or n!=source):
                return fail('이미 사용 중인 이름입니다.')
            if b.get('icon') not in ICONS or not re.fullmatch('#[0-9a-fA-F]{6}',str(b.get('color'))):
                return fail('아이콘과 색상을 선택해 주세요.')
            entry=dict(name=name,color=b['color'],icon=b['icon'])
            if op=='add':
                items.append(entry)
            else:
                if source in SYSTEM and name!=source:
                    return fail('자동 분류용 이름은 변경할 수 없습니다.')
                items[keys.index(source)]=entry
                target=name
        elif op=='order':
            order=b.get('order')
            if not isinstance(order,list) or not all(isinstance(x,str) for x in order) or sorted(order)!=sorted(keys):
                return fail('순서를 확인하세요.')
            lookup={x['name']:x for x in items}
            items=[lookup[n] for n in order]
        elif op in ('delete','move'):
            if op=='delete' and source in SYSTEM:
                return fail('자동 분류용 카테고리는 삭제할 수 없습니다.')
            if target not in keys or target==source:
                return fail('다른 대상 카테고리를 선택하세요.')
            if op=='delete':
                items.pop(keys.index(source))
        else:
            return fail('지원하지 않는 요청입니다.')
        changed=0
        if op in ('move','delete','edit') and source!=target:
            if transactions.get(source,0)!=b.get('count') or rules.get(source,0)!=b.get('rules'):
                return fail('거래 또는 규칙 수가 변경됐습니다. 관리 화면을 다시 열어 주세요.',409)
            changed=conn.execute('UPDATE transactions SET category=? WHERE user_id=? AND category=?',
                                 (target,uid,source)).rowcount
            if op!='move' or b.get('includeRules') is True:
                conn.execute('UPDATE rules SET category=? WHERE user_id=? AND category=?',(target,uid,source))
        if op!='move':
            conn.execute("""INSERT INTO user_categories VALUES(?,?,?)
                ON CONFLICT(user_id) DO UPDATE SET revision=excluded.revision,items=excluded.items""",
                (uid,revision+1,json.dumps(items,ensure_ascii=False)))
        conn.commit()
        return jsonify(ok=True,changed=changed)
