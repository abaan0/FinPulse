import argparse
import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo
from .core import State, Telegram
from . import subscriptions, filings, expenses


def main():
    p=argparse.ArgumentParser(); p.add_argument('--mode',choices=['all','test','filings','subscriptions','expenses'],default='all'); args=p.parse_args()
    try:
        tg=Telegram()
        if args.mode=='test':
            tg.send('FinPulse v2.0 connection test successful.'); return 0
        settings=json.loads(os.environ.get('FINPULSE_CONFIG') or '{}')
        state=State(); now=datetime.now(ZoneInfo('Asia/Kolkata'))
        tasks=[('filings',lambda:filings.run(settings.get('watchlist',[]),state,tg,now)),('subscriptions',lambda:subscriptions.run(settings.get('subscriptions',[]),state,tg,now)),('expenses',lambda:expenses.run(settings,state,tg,now))]
        failed=False
        for name,fn in tasks:
            if args.mode not in ('all',name) or not settings.get('enabled',{}).get(name,False): continue
            # Expenses/subscriptions run once per day, retry if the preceding run failed.
            k='daily:'+name+':'+now.date().isoformat()
            try:
                if name!='filings' and state.get(k): continue
                fn()
                if name!='filings': state.set(k,True,3*86400)
                print(name+': completed')
            except Exception as e:
                failed=True; print(name+': failed ('+type(e).__name__+'); check source availability and configuration')
        return int(failed)
    except Exception as e:
        print('Startup failed ('+type(e).__name__+'); verify secrets/configuration'); return 1

if __name__=='__main__': raise SystemExit(main())
