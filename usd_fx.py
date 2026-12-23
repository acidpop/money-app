"""USD payments only. Fetch published ECB observations in bounded windows."""
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import time
import requests
from domain import KST

SCHEMA = """CREATE TABLE IF NOT EXISTS usd_krw_cache(
 day TEXT PRIMARY KEY, asof TEXT, rate TEXT, refresh REAL NOT NULL)"""


def fetch_rates(start, end):
    response = requests.get('https://api.frankfurter.dev/v2/rates',
        params={'base':'USD','quotes':'KRW','providers':'ecb',
                'from':start.isoformat(),'to':end.isoformat()}, timeout=(8, 6))
    response.raise_for_status()
    result = {}
    for item in response.json():
        day = date.fromisoformat(item['date'])
        rate = Decimal(str(item['rate']))
        if (start <= day <= end and item['base']=='USD' and item['quote']=='KRW'
                and rate.is_finite() and 0 < rate < 1000000 and day.weekday()<5):
            result[day] = rate
    return result


def enrich(db, rows):
    wanted = [r for r in rows if r['currency']=='USD' and r['flow'] in ('지출','환불')]
    if not wanted:
        return
    targets = {r['id']:r['occurred'][:10] for r in wanted}
    # A full reversal cancels the original KRW estimate even across months.
    if any(r['matched_id'] for r in wanted):
        for r in wanted:
            if r['flow']=='환불' and r['matched_id']:
                original = db.execute("""SELECT occurred FROM transactions WHERE id=?
                    AND user_id=? AND currency='USD' AND flow='지출' AND matched_id=?""",
                    (r['matched_id'], r['user_id'],r['id'])).fetchone()
                if original:
                    targets[r['id']] = original['occurred'][:10]
    days = {date.fromisoformat(d) for d in targets.values()}
    today = datetime.now(KST).date()
    now = time.time()
    cached = {date.fromisoformat(r['day']):dict(r) for r in db.execute(
        'SELECT * FROM usd_krw_cache WHERE day BETWEEN ? AND ?',
        (min(days).isoformat(),max(days).isoformat()))}
    missing = {d for d in days if d<=today and (d not in cached or cached[d]['refresh']<=now)}
    deadline = time.monotonic()+6
    while missing and time.monotonic()<deadline:
        end = max(missing)
        group = {d for d in missing if (end-d).days<=350}
        missing -= group
        try:
            rates = fetch_rates(min(group)-timedelta(days=14),end)
        except (requests.RequestException, ValueError, TypeError, KeyError, InvalidOperation, OverflowError):
            rates = {}
        for day in group:
            prior = max((d for d in rates if 0 <= (day-d).days <= 14),default=None)
            old = cached.get(day,{})
            asof, rate = old.get('asof'),old.get('rate')
            if prior and (not asof or prior.isoformat()>=asof):
                asof,rate = prior.isoformat(),str(rates[prior])
            ttl = 300 if not prior else (3600 if (today-day).days<3 else 30*86400)
            db.execute("""INSERT INTO usd_krw_cache VALUES(?,?,?,?)
                ON CONFLICT(day) DO UPDATE SET asof=excluded.asof,rate=excluded.rate,
                refresh=excluded.refresh WHERE usd_krw_cache.asof IS NULL OR
                excluded.asof>=usd_krw_cache.asof""",
                (day.isoformat(),asof,rate,now+ttl))
        db.commit()
        if not rates:
            break
    cache = {r['day']:r for r in db.execute('SELECT * FROM usd_krw_cache WHERE day BETWEEN ? AND ?',
                (min(days).isoformat(),max(days).isoformat()))}
    for r in wanted:
        entry=cache.get(targets[r['id']])
        r['fx_pending']=True
        if entry and entry['rate']:
            krw=(Decimal(r['amount'])*Decimal(entry['rate'])).quantize(Decimal('1'),rounding=ROUND_HALF_UP)
            r.update(fx_pending=False,krw_estimate=str(krw),fx_rate=entry['rate'],
                     fx_date=entry['asof'],fx_target=targets[r['id']])
