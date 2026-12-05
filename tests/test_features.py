import unittest
from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import patch
from finpulse import subscriptions as s, expenses as e, filings as f
from finpulse.core import notify

class Memory:
    def __init__(self): self.data={}
    def get(self,k): return self.data.get(k)
    def set(self,k,v,ttl=None): self.data[k]=v
class Bot:
    def __init__(self): self.messages=[]
    def send(self,*args): self.messages.append(args)

class Tests(unittest.TestCase):
    def test_live_dispatch_dates(self):
        import json
        from finpulse import __main__ as cli
        settings = {
            "enabled": dict(subscriptions=True, expenses=True, filings=True),
            "subscriptions": [dict(id="sample", name="Sample", amount=5,
                                   due="2026-12-06", cycle="monthly")],
            "watchlist": [{"name": "Sample"}],
        }
        rows = [["Date", "Item", "Expenses", "Income", "Category"],
                ["2026-12-05", "Sample", 1, 0, "Food"]]
        with (
            patch("sys.argv", ["finpulse"]),
            patch.dict("os.environ", FINPULSE_CONFIG=json.dumps(settings)),
            patch.object(cli, "Telegram", Bot),
            patch.object(cli, "State", Memory),
            patch.object(e, "read_sheet", return_value=rows),
            patch.object(f, "run") as filings,
        ):
            self.assertEqual(cli.main(), 0)
            self.assertIsInstance(filings.call_args.args[-1], datetime)

    def test_nse_india_archive(self):
        self.assertTrue(f.valid("https://nsearchives.nseindia.in/corporate/sample.pdf"))
        self.assertFalse(f.valid("https://nsearchives.nseindia.in.evil.example/sample.pdf"))

    def test_month_end_anchor(self):
        d=date(2026,1,31)
        self.assertEqual(s.next_due(d,'monthly',date(2026,2,1)),date(2026,2,28))
        self.assertEqual(s.next_due(d,'monthly',date(2026,3,1)),date(2026,3,31))
    def test_leap_year(self):
        self.assertEqual(s.next_due(date(2024,2,29),'yearly',date(2025,1,1)),date(2025,2,28))
    def test_trial(self): self.assertIsNone(s.next_due(date(2026,12,1),'once',date(2026,12,2)))
    def test_dedup(self):
        st=Memory(); bot=Bot(); self.assertTrue(notify(st,bot,'id','message')); self.assertFalse(notify(st,bot,'id','message')); self.assertEqual(len(bot.messages),1)
    def test_retry_failed_send(self):
        st=Memory(); bot=Bot()
        with patch.object(bot,'send',side_effect=RuntimeError):
            with self.assertRaises(RuntimeError): notify(st,bot,'id','message')
        self.assertIsNone(st.get('id')); self.assertTrue(notify(st,bot,'id','message'))
    def test_renewals_and_price(self):
        st=Memory(); bot=Bot(); config=[dict(id='x',name='Test',amount=100,cycle='monthly',due='2026-12-07')]
        s.run(config,st,bot,date(2026,12,5)); s.run(config,st,bot,date(2026,12,5)); self.assertEqual(len(bot.messages),2)
        config[0]['amount']=120; s.run(config,st,bot,date(2026,12,6)); self.assertTrue(any('price changed' in x[0] for x in bot.messages))
    def test_sheet_layout_and_decimal(self):
        rows=[['Date','Item','Expenses','Income','Remaining','Description','Category'],['05/12/2026','Lunch','₹120.10','','','','Food'],['05/12/2026','Pay','','500','','','Salary'],['05/12/2026','Opening balance','','999','','','Other'],['bad','Bad',30,'','','','']]
        rec,bad=e.parse_rows(rows); spent,income,cats=e.summary(rec,date(2026,12,1),date(2027,1,1)); self.assertEqual((spent,income,bad),(Decimal('120.10'),Decimal('500'),1)); self.assertEqual(cats['Food'],spent)
    def test_serial_dates(self): self.assertEqual(e.parse_date(2),date(1900,1,1))
    def test_rss_attachment(self):
        raw=b'<rss><channel><item><title>TCS - Financial Results</title><description><![CDATA[<a href="https://nsearchives.nseindia.com/test.pdf">Quarterly results</a>]]></description><pubDate>Sat, 05 Dec 2026 12:00:00 +0530</pubDate></item></channel></rss>'
        item=f.parse_feed(raw,'NSE','https://nsearchives.nseindia.com/rss')[0]; self.assertEqual(item['pdfs'],['https://nsearchives.nseindia.com/test.pdf']); self.assertEqual(f.classify(item),'Financial results'); self.assertTrue(f.matches(item,[{'name':'Tata Consultancy Services','symbol':'TCS'}])); self.assertFalse(f.matches(item,[{'name':'Another','symbol':'TC'}]))
    def test_untrusted_pdf(self): self.assertFalse(f.valid('https://nsearchives.nseindia.com.evil.example/a.pdf'))
    def test_board_meeting(self): self.assertEqual(f.classify({'title':'Board meeting to consider financial results','desc':''}),'Upcoming results / meeting')
    def test_invalid_rss(self):
        with self.assertRaises(ValueError): f.parse_feed(b'<html/>','NSE','https://nsearchives.nseindia.com/rss')
    def test_amount_validation(self):
        with self.assertRaises(ValueError): e.amount('NaN')

if __name__=='__main__': unittest.main()
