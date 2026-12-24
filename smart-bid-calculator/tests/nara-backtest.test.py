import importlib.util
from datetime import datetime,timedelta
from pathlib import Path
import unittest

path=Path(__file__).resolve().parents[1]/'scripts/backtest-nara.py'
spec=importlib.util.spec_from_file_location('backtest',path);backtest=importlib.util.module_from_spec(spec);spec.loader.exec_module(backtest)

def fixture():
    rows=[]
    for i in range(180):
        day=datetime(2026,1,1)+timedelta(days=i)
        rows.append(dict(number='FIX'+str(i)+'-000',title='시험용 소방공사',openedAt=day.strftime('%Y-%m-%dT10:00:00+09:00'),availableAt=(day+timedelta(days=1)).strftime('%Y-%m-%dT07:00:00+09:00'),baseAmount='1000000',plannedAmount=str(999000+(i%5)*500),family='지자체',industry='소방',region='충청북도',kind='공사',labelConflict=False,sourceFile='fixture.xlsx',sourceRow=i+2,sourceHash='0'*64))
    return dict(target=rows,availability={k:0 for k in ['firstBidAmount','aValue','netCost','lowerPercent','deadline']})

class BacktestTests(unittest.TestCase):
    def test_target_or_future_label_cannot_change_its_own_prediction(self):
        data=fixture();original=backtest.run(data,'0'*64)
        data['target'][-1]['plannedAmount']='1030000';changed=backtest.run(data,'1'*64)
        self.assertEqual([r['number'] for r in original['cases']],[r['number'] for r in changed['cases']])
        self.assertEqual([r['prediction'] for r in original['cases']],[r['prediction'] for r in changed['cases']])
        self.assertEqual(original['cases'][-1]['trainingN'],178)
        self.assertTrue(all(r['stage']=='test' for r in original['cases']))
        self.assertFalse(original['promotion'])
        self.assertFalse(original['rankReady'])

if __name__=='__main__':unittest.main()
