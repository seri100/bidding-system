import importlib.util
from pathlib import Path
import unittest

path=Path(__file__).resolve().parents[1]/'scripts/scan-nara-history.py'
spec=importlib.util.spec_from_file_location('scan',path);scan=importlib.util.module_from_spec(spec);spec.loader.exec_module(scan)

class HistoryTests(unittest.TestCase):
    def test_excel_serial_rounds_to_the_recorded_second(self):
        self.assertEqual(scan.date('46180.60384259259'),'2026-06-07T14:29:32+09:00')
    def test_a_fire_station_building_is_not_automatically_a_fire_contract(self):
        self.assertEqual(scan.classify('소방서 청사 건축공사','')[0],'복합·검토')
        self.assertEqual(scan.classify('청사 소방공사','')[0],'소방')
    def test_cooling_electrical_work_is_not_a_mechanical_contract(self):
        self.assertEqual(scan.classify('냉난방기 교체 전기공사','')[0],'전기')
        self.assertEqual(scan.classify('환기설비 개선 전기 공사','')[0],'전기')
        self.assertEqual(scan.classify('스프링클러 설치 기계설비공사','')[0],'기계설비')
        self.assertEqual(scan.classify('환경개선 공사(건축,기계)','')[0],'복합·검토')
    def test_a_missing_price_is_not_zero(self):
        self.assertEqual(scan.amount(None),'')
        self.assertEqual(scan.amount('0'),'0')
    def test_snapshot_availability_uses_the_generation_time(self):
        self.assertEqual(scan.snapshot_time(Path('co_일일_입찰요약_20251125_20251202_112127.xlsx')),'2025-12-02T11:21:27+09:00')

if __name__=='__main__':unittest.main()
