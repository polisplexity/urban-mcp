"""Synthetic boundary regressions, separate from municipal/solver evidence."""
import csv
import datetime as dt
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import multiprocessing as mp
import os
import threading
import time
from types import SimpleNamespace
from . import data,engine


def dmi(start,value=1,valid=True):
    return {'id':start.isoformat(),'geometry':{'coordinates':[10.3304,55.4748]},'properties':{
        'stationId':'06120','parameterId':'acc_precip','timeResolution':'hour','from':start.isoformat(),
        'to':(start+dt.timedelta(hours=1)).isoformat(),'validity':valid,'value':value}}


def _watchdog_worker(connection,owner):
    from pyswmm_mcp.worker import _start_parent_watchdog
    _start_parent_watchdog(owner);connection.send(os.getpid());connection.close()
    # PyDLL retains the GIL during this native call; a Python thread watchdog
    # would be unable to run. The external pidfd watcher must still kill it.
    import ctypes
    ctypes.PyDLL(None).sleep(120)


def _watchdog_owner(connection):
    def creator():
        child=mp.get_context('spawn').Process(target=_watchdog_worker,args=(connection,os.getpid()),daemon=True)
        child.start()
    thread=threading.Thread(target=creator);thread.start();thread.join()
    time.sleep(120)


def _alive(pid):
    try:os.kill(pid,0);return True
    except ProcessLookupError:return False


class Contracts(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.folder=Path(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()
    def write_dmi(self,records):data.dump(self.folder/'rainfall.json',{'features':records,'timeStamp':'envelope'})

    def test_dmi_start_is_not_shifted_again(self):
        start=dt.datetime(2018,8,1,22,tzinfo=dt.timezone.utc);self.write_dmi([dmi(start,2)])
        self.assertEqual(engine.observations('odense',self.folder),[(start,2.0,False)])

    def test_dmi_invalid_missing_negative_and_nonfinite_rejected(self):
        start=dt.datetime(2018,8,1,tzinfo=dt.timezone.utc)
        for value,valid in [(None,True),(-1,True),(1,False),(True,True)]:
            with self.subTest(value=value,valid=valid):
                self.write_dmi([dmi(start,value,valid)])
                with self.assertRaises(ValueError):engine.observations('odense',self.folder)
        for value in (float('inf'),float('nan')):
            with self.subTest(value=value):
                (self.folder/'rainfall.json').write_text(json.dumps({'features':[dmi(start,value)]}))
                with self.assertRaisesRegex(ValueError,'invalid DMI'):engine.observations('odense',self.folder)

    def synthetic_run(self,scenario,rows):
        rid=('a' if scenario=='baseline' else 'b')*32
        path=self.folder/'municipal'/rid
        path.mkdir(parents=True,exist_ok=True)
        with (path/'nodes.csv').open('w',newline='') as stream:
            writer=csv.writer(stream)
            writer.writerow(['node_id','listed_flooding','flood_volume_m3'])
            writer.writerows(rows)
        (path/'outfalls.csv').write_text('outfall_id,maximum_flow_m3_s,total_volume_m3\n')
        native=dict(run_id=rid,system_units='SI',flow_units='CMS',counts={'nodes':len(rows)},
                    flow_routing_error=.32294,runoff_error=-.00267)
        data.dump(path/'binding.json',dict(city='odense',scenario=scenario,run_id=rid,original_result=native))
        quality=dict(city='odense',target={'conduit_id':'synthetic'},flow_units='CMS',
                     node_volume_threshold_m3=10,flood_volume_report_resolution_m3=1,
                     forecast_admitted=False,calibration_revalidated=False,product_qualified=False)
        receipts={f:{'bytes':(path/f).stat().st_size,'sha256':data.sha(path/f)} for f in ['nodes.csv','outfalls.csv']}
        summary=dict(city='odense',scenario=scenario,nodes=len(rows),quality=quality,artifacts=receipts,
                     listed_flooding_nodes=sum(flag is True for _,flag,_ in rows),
                     nodes_at_or_above_10m3=sum(v>=10 for _,_,v in rows),
                     sum_reported_node_flood_volume_m3=sum(v for _,_,v in rows),system_flooding_loss_m3=37,
                     routing_continuity_error_percent=.323,runoff_continuity_error_percent=-.003,forecast_admitted=False)
        data.dump(path/'summary.json',summary)
        return rid,path

    def test_inclusive_threshold_and_listed_zero_survive_comparison(self):
        base,_=self.synthetic_run('baseline',[('a',True,9),('b',True,10),('c',True,0)])
        changed,path=self.synthetic_run('capacity75',[('a',True,10),('b',True,9),('c',False,0)])
        with patch.object(data,'root',return_value=self.folder):
            result=engine.compare('odense',base,changed)
        self.assertEqual(result['newly_at_or_above_10m3'],1)
        self.assertEqual(result['baseline_sum_reported_node_flood_volume_m3'],19)
        self.assertEqual(result['scenario_sum_reported_node_flood_volume_m3'],19)
        with (path/'comparison.csv').open(newline='') as stream:
            a,b,c=csv.DictReader(stream)
        self.assertEqual(a['newly_at_or_above_10m3'],'True')
        self.assertEqual(b['baseline_at_or_above_10m3'],'True')
        self.assertEqual((c['baseline_listed_flooding'],c['scenario_listed_flooding']),('True','False'))

    def test_duplicate_node_and_invalid_reported_values_are_rejected(self):
        for rows in [[('x',True,10),('x',True,10)],[('x',True,-1)],[('x',False,5)],[('x','unknown',0)]]:
            rid,_=self.synthetic_run('baseline',rows)
            with self.subTest(rows=rows),patch.object(data,'root',return_value=self.folder):
                with self.assertRaisesRegex(ValueError,'duplicate node|Invalid reported'):
                    engine._comparison_rows('odense',rid,'baseline')

    def test_contradictory_receipts_fail_before_comparison_is_written(self):
        base,_=self.synthetic_run('baseline',[('x',True,9)])
        for name,field,value in [('binding','flow_routing_error',0),('binding','run_id',base),
                                 ('summary','nodes_at_or_above_10m3',0),('summary','sum_reported_node_flood_volume_m3',0),
                                 ('summary','listed_flooding_nodes',0),('summary','forecast_admitted',True)]:
            changed,path=self.synthetic_run('capacity75',[('x',True,10)])
            file=path/(name+'.json')
            doc=json.loads(file.read_text())
            doc.get('original_result',doc)[field]=value
            data.dump(file,doc)
            with self.subTest(field=field),patch.object(data,'root',return_value=self.folder):
                with self.assertRaises(ValueError):engine.compare('odense',base,changed)
                self.assertFalse((path/'comparison.csv').exists())

    def test_duplicate_observations_rejected(self):
        row=dmi(dt.datetime(2018,8,1,tzinfo=dt.timezone.utc));self.write_dmi([row,row])
        with self.assertRaises(ValueError):engine.observations('odense',self.folder)

    def test_knmi_24_is_next_day_end_and_trace_has_explicit_midpoint(self):
        with zipfile.ZipFile(self.folder/'rainfall.zip','w') as z:
            z.writestr('uurgeg_260_2011-2020.txt','# STN,YYYYMMDD,HH,RH\n260,20180801,24,-1\n')
        self.assertEqual(engine.observations('utrecht',self.folder),[(dt.datetime(2018,8,1,23,tzinfo=dt.timezone.utc),.025,True)])

    def test_knmi_blank_is_not_zero(self):
        with zipfile.ZipFile(self.folder/'rainfall.zip','w') as z:z.writestr('uurgeg_260_2011-2020.txt','# STN,YYYYMMDD,HH,RH\n260,20180801,24,\n')
        with self.assertRaises(ValueError):engine.observations('utrecht',self.folder)

    def test_incomplete_warmup_cannot_be_selected(self):
        start=dt.datetime(2018,7,31,22,tzinfo=dt.timezone.utc)
        self.write_dmi([dmi(start+dt.timedelta(hours=i)) for i in range(71)])
        with self.assertRaises(ValueError):engine.event('odense',self.folder)

    def test_local_timezone_and_complete_three_day_window(self):
        start=dt.datetime(2018,7,31,22,tzinfo=dt.timezone.utc)
        self.write_dmi([dmi(start+dt.timedelta(hours=i),1 if 24<=i<48 else 0) for i in range(72)])
        rain,event=engine.event('odense',self.folder)
        self.assertEqual(event['wet_day'],'2018-08-02');self.assertEqual(event['forcing_total_mm'],24)
        self.assertEqual(rain[0][0],dt.datetime(2018,8,1));self.assertEqual(event['hourly_intervals'],72)

    def test_dmi_content_fingerprint_excludes_only_envelope_and_preserves_raw_hash(self):
        f=self.folder/'rainfall.json';self.write_dmi([dmi(dt.datetime(2018,8,1,tzinfo=dt.timezone.utc))])
        a=data.weather_fingerprint('odense',f);raw=data.sha(f)
        obj=json.loads(f.read_text());obj['timeStamp']='new';data.dump(f,obj)
        self.assertEqual(a,data.weather_fingerprint('odense',f));self.assertNotEqual(raw,data.sha(f))
        obj['features'][0]['properties']['value']=2;data.dump(f,obj)
        self.assertNotEqual(a,data.weather_fingerprint('odense',f))

    def test_report_paging_preserves_raw_crlf_identity_and_bounds(self):
        f=self.folder/'rows.csv';f.write_bytes(b'id,value\r\na,1\r\n')
        p=data.page(f,0,4);self.assertEqual(p['sha256'],hashlib.sha256(f.read_bytes()).hexdigest())
        self.assertEqual(p['text'],'id,v');self.assertEqual(p['next_offset'],4)
        for offset,limit in [(-1,1),(True,1),(0,12001),(100,1)]:
            with self.assertRaises(ValueError):data.page(f,offset,limit)

    def test_source_target_uses_area_and_id_not_model_results(self):
        src={'SUBCATCHMENTS':[['s','r','n','2']], 'CONDUITS':[['b','n','m','10'],['a','n','m','10'],['huge','m','n','10']],
            'XSECTIONS':[['b','CIRCULAR','1'],['a','CIRCULAR','1'],['huge','CIRCULAR','5']]}
        target=engine.select_target(src)
        self.assertEqual(target['conduit_id'],'a');self.assertEqual(target['scenario_diameter_m'],.75)

    def test_linux_worker_survives_creator_thread_exit_then_dies_with_owner_process(self):
        context=mp.get_context('spawn');parent,child=context.Pipe(duplex=False)
        owner=context.Process(target=_watchdog_owner,args=(child,));owner.start();child.close();pid=None
        try:
            self.assertTrue(parent.poll(10),'Watchdog worker did not report readiness')
            pid=parent.recv();time.sleep(.5)
            self.assertTrue(_alive(pid),'Creator-thread exit killed worker while owner process lived')
            owner.kill();owner.join(5)
            deadline=time.monotonic()+5
            while _alive(pid) and time.monotonic()<deadline:time.sleep(.05)
            self.assertFalse(_alive(pid),'Owner process death left native worker alive')
        finally:
            if owner.is_alive():owner.kill();owner.join(5)
            if pid is not None and _alive(pid):os.kill(pid,9)
            parent.close()

    def test_internal_state_observation_waits_for_teardown_lock(self):
        from pyswmm_mcp.sessions import SessionManager,SessionState
        manager=SessionManager.__new__(SessionManager)
        record=SimpleNamespace(lock=threading.RLock(),state=SessionState.OPEN)
        manager._get=lambda _:record
        closing=threading.Event();release=threading.Event();observed=threading.Event();values=[]
        def teardown():
            with record.lock:
                record.state=SessionState.CLOSED;closing.set();release.wait(2)
        def observer():
            values.append(manager.state('synthetic'));observed.set()
        owner=threading.Thread(target=teardown);owner.start();self.assertTrue(closing.wait(2))
        reader=threading.Thread(target=observer);reader.start()
        try:self.assertFalse(observed.wait(.05),'CLOSED leaked while teardown/accounting lock was held')
        finally:release.set();owner.join(2);reader.join(2)
        self.assertEqual(values,[SessionState.CLOSED])


if __name__=='__main__':unittest.main()
