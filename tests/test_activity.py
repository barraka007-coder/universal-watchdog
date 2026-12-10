import tempfile
from pathlib import Path
import pytest
from universal_watchdog.core import trade_activity_state
from universal_watchdog.store import Store


@pytest.mark.parametrize(('previous','current','expected'),[
    (100,151,'ZELENÁ'),(100,150,'ŽLUTÁ'),(100,100,'ŽLUTÁ'),
    (100,50,'ŽLUTÁ'),(100,49,'ORANŽOVÁ'),(100,20,'ORANŽOVÁ'),
    (100,19,'ČERVENÁ'),(100,0,'ČERVENÁ'),(0,0,'ŽLUTÁ'),
    (0,1,'ZELENÁ'),(None,1,'ŠEDÁ'),(100,None,'ŠEDÁ')
])
def test_exact_thresholds(previous,current,expected):
    assert trade_activity_state(previous,current)[0]==expected


def test_closed_four_hour_counts_ignore_forming_candle_and_require_coverage():
    span=4*3_600_000; end=1800000000000//span*span; now=end+60_000
    with tempfile.TemporaryDirectory() as folder:
        store=Store(Path(folder)/'activity.sqlite')
        try:
            with store.lock:
                store.db.execute('INSERT INTO trade_coverage VALUES(?,?,?,?)',('X',end-2*span,now,1))
                for ts,count in ((end-2*span,100),(end-span,19),(end,10000)):
                    store.db.execute('INSERT INTO trade_hourly VALUES(?,?,?,?,?,?,?,?)',('X',ts,count,count,0,0,0,0))
                store.db.commit()
            value=store.four_hour_activity('X',now)
            assert value['previous']==100 and value['current']==19
            assert value['state']=='ČERVENÁ' and value['change_pct']==-81
            assert store.four_hour_activity('X',end+120_000)['state']=='ČERVENÁ'
            assert store.four_hour_activity('X',now+300_001)['state']=='ŠEDÁ'
            with store.lock:
                store.db.execute('UPDATE trade_coverage SET complete=0');store.db.commit()
            assert store.four_hour_activity('X',now)['state']=='ŠEDÁ'
            with store.lock:
                store.db.execute('UPDATE trade_coverage SET complete=1,coverage_start=?',(end-span,));store.db.commit()
            assert store.four_hour_activity('X',now)['state']=='ŠEDÁ'
        finally:store.close()
