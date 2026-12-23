"""KST ledger-only API statistics. No message content or credentials."""
from datetime import datetime,timedelta
from decimal import Decimal
from domain import KST

SCHEMA="""CREATE TABLE IF NOT EXISTS ledger_ai_usage(
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 day TEXT NOT NULL, calls INTEGER NOT NULL, failed INTEGER NOT NULL, measured INTEGER NOT NULL,
 inputs INTEGER NOT NULL, cached INTEGER NOT NULL, outputs INTEGER NOT NULL, tenths_micro_usd INTEGER NOT NULL,
 PRIMARY KEY(user_id,day))"""

def record(conn,uid,day,usage,failed,model,gem=False):
    data=usage if isinstance(usage,dict) else {}
    details=data.get('input_tokens_details') or {}
    a,b=data.get('input_tokens'),data.get('output_tokens')
    c=details.get('cached_tokens',0) if isinstance(details,dict) else 0
    known=all(type(n) is int and 0<=n<10**9 for n in (a,b,c)) and c<=a and (gem or model=='gpt-4.1-mini')
    if not known:a=b=c=0
    # Standard USD per million tokens: $0.40 uncached, $0.10 cached, $1.60 output.
    cost=0 if gem else (a-c)*4+c+b*16
    table='ledger_gemini_usage' if gem else 'ledger_ai_usage'
    conn.execute(f"""INSERT INTO {table} VALUES(?,?,1,?,?,?,?,?,?)
        ON CONFLICT(user_id,day) DO UPDATE SET calls=calls+1, failed=failed+excluded.failed,
        measured=measured+excluded.measured, inputs=inputs+excluded.inputs, cached=cached+excluded.cached,
        outputs=outputs+excluded.outputs,tenths_micro_usd=tenths_micro_usd+excluded.tenths_micro_usd""",
        (uid,day,int(failed),int(known),a,c,b,cost))

def summary(conn,uid,gem=False):
    today=datetime.now(KST).date()
    periods={'today':today,'week':today-timedelta(days=6),'month':today.replace(day=1)}
    table='ledger_gemini_usage' if gem else 'ledger_ai_usage'
    rows=conn.execute(f'SELECT * FROM {table} WHERE user_id=? AND day BETWEEN ? AND ?',
                      (uid,min(periods.values()).isoformat(),today.isoformat())).fetchall()
    result={}
    for name,start in periods.items():
        part=[r for r in rows if r['day']>=start.isoformat()]
        counts={key:sum(r[key] for r in part) for key in ('calls','failed','measured','inputs','cached','outputs')}
        counts['usd']=None if gem else format(Decimal(sum(r['tenths_micro_usd'] for r in part))/10000000,'.7f')
        result[name]=counts
    return result
