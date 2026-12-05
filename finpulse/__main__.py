import argparse
import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo
from .core import State, Telegram, key
from . import subscriptions, filings, expenses


def main():
    p=argparse.ArgumentParser(); p.add_argument('--mode',choices=['all','test','filings','subscriptions','expenses'],default='all'); args=p.parse_args()
    try:
        tg=Telegram()
        if args.mode=='test':
            tg.send('FinPulse v2.0 connection test successful.'); return 0
        settings=json.loads(os.environ.get('FINPULSE_CONFIG') or '{}')
        state=State(); now=datetime.now(ZoneInfo('Asia/Kolkata'))
        today = now.date()
        tasks = {
            "filings": lambda: filings.run(settings.get("watchlist", []), state, tg, now),
            "subscriptions": lambda: subscriptions.run(settings.get("subscriptions", []), state, tg, today),
            "expenses": lambda: expenses.run(settings, state, tg, today),
        }
        selected = [
            name for name in tasks
            if args.mode in ("all", name) and settings.get("enabled", {}).get(name) is True
        ]
        if not selected:
            print("No selected feature enabled. Check FINPULSE_CONFIG.")
            return 1
        failed=False
        for name in selected:
            # Expenses/subscriptions run once per day, retry if the preceding run failed.
            k='daily:'+name+':'+now.date().isoformat()
            if name == "subscriptions":
                k += ":" + key(settings.get("subscriptions", []))
            try:
                if name != "filings" and state.get(k):
                    print(name + ": already completed today")
                    continue
                if name == "filings" and not settings.get("watchlist"):
                    raise ValueError("Empty watchlist")
                if name == "subscriptions" and not settings.get("subscriptions"):
                    raise ValueError("Empty subscriptions")
                tasks[name]()
                if name!='filings': state.set(k,True,3*86400)
                print(name+': completed')
            except Exception as e:
                failed=True; print(name+': failed ('+type(e).__name__+'); check source availability and configuration')
        return int(failed)
    except Exception as e:
        print('Startup failed ('+type(e).__name__+'); verify secrets/configuration'); return 1

if __name__=='__main__': raise SystemExit(main())
