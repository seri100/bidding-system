import importlib.util
from pathlib import Path
import sqlite3
import tempfile
import unittest

spec=importlib.util.spec_from_file_location('enrich',Path(__file__).resolve().parents[1]/'scripts/pi-history-enrich.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class BackfillTests(unittest.TestCase):
    def test_exact_revision_only(self):
        rows=[{'bidNtceNo':'N','bidNtceOrd':'0'},{'bidNtceNo':'N','bidNtceOrd':'1'},{'bidNtceNo':'X','bidNtceOrd':'0'}]
        self.assertEqual(m.exact(rows,'N','000'),rows[:1])
    def test_missing_or_conflicting_first_price_stays_unknown(self):
        self.assertEqual(m.first_prices([{'opengRank':'1','bidprcAmt':None}])[0],'')
        self.assertEqual(m.first_prices([{'opengRank':'1','bidprcAmt':'100'},{'opengRank':'1','bidprcAmt':'101'}])[0],'')
    def test_tied_first_prices_are_preserved(self):
        self.assertEqual(m.first_prices([{'opengRank':'1','bidprcAmt':'100'},{'opengRank':'1','bidprcAmt':'100'},{'opengRank':'2','bidprcAmt':'101'}])[:2],('100',2))
    def test_money_does_not_reconstruct_rounded_rates(self):
        self.assertEqual(m.money('90.201'),'')
        self.assertEqual(m.money(None),'')
        self.assertEqual(m.money('1,234.0'),'1234')
    def test_seed_is_idempotent_and_excludes_unconfirmed_scope(self):
        import json
        db=sqlite3.connect(':memory:');m.schema(db)
        base={'number':'R26BK00000001-000','kind':'공사','industry':'소방','openedAt':'2026-01-01','labelConflict':False}
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'seed.jsonl';f.write_text('\n'.join(json.dumps(r) for r in [base,{**base,'number':'R26BK00000002-000','industry':'전기'}]))
            self.assertEqual(m.seed(db,f),1);self.assertEqual(m.seed(db,f),0)
    def test_cached_evidence_makes_no_network_call(self):
        import hashlib,json
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as d:
            db=sqlite3.connect(':memory:');m.schema(db);state=Path(d);file=state/'proof.json'
            m.atomic(file,{'rows':[{'official':True}]})
            params={'bidNtceNo':'N'};key=hashlib.sha256(json.dumps([None,'op',params],sort_keys=True).encode()).hexdigest()
            db.execute('INSERT INTO endpoints VALUES(?,?,?)',(key,m.stamp(),str(file)))
            client=m.Fetch(SimpleNamespace(limit=250),None,db,state,8,40,100)
            rows,proof=client.get('op',params)
            self.assertEqual(rows,[{'official':True}]);self.assertEqual(client.used,0)

if __name__=='__main__':unittest.main()
