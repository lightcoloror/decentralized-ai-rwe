"""Final frozen-build acceptance. Fail fast; never substitutes missing/stale proofs."""
import argparse,json,subprocess,sys,threading,time,uuid,shutil,xml.etree.ElementTree as ET
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import psutil
from rwe.build_lock import verify_build
from rwe.dependencies import project_code_digest,sha256
from rwe.ptds_node import now,digest

def main(resume=False):
    build=verify_build(ROOT);directory=ROOT/'artifacts'/'final';directory.mkdir(exist_ok=True)
    path=directory/'progress.json';previous=json.loads(path.read_text(encoding='utf-8')) if resume and path.exists() else {}
    progress=previous if previous.get('build_digest')==build else {'build_digest':build,'started_at':now(),'steps':[]}
    stop=threading.Event();measure={'sample_interval_seconds':1,'peak_descendant_sum_rss_MiB':0,'peak_descendant_cpu_core_percent':0,
        'volume_free_GiB_start':round(shutil.disk_usage(ROOT).free/2**30,3),'volume_free_GiB_min':round(shutil.disk_usage(ROOT).free/2**30,3),'gpu':'NOT_USED','maintenance_owner':'local operator; production maintainer not appointed'}
    def monitor():
        prior={};last=time.monotonic()
        while not stop.wait(1):
            rss=0;delta=0;current=time.monotonic();live={}
            for p in psutil.Process().children(recursive=True):
                try:
                    identity=(p.pid,p.create_time());cpu=p.cpu_times().user+p.cpu_times().system;rss+=p.memory_info().rss
                    if identity in prior:delta+=max(0,cpu-prior[identity])
                    live[identity]=cpu
                except (psutil.NoSuchProcess,psutil.AccessDenied):pass
            measure['peak_descendant_sum_rss_MiB']=max(measure['peak_descendant_sum_rss_MiB'],round(rss/2**20,2))
            measure['peak_descendant_cpu_core_percent']=max(measure['peak_descendant_cpu_core_percent'],round(delta/(current-last)*100,1))
            measure['volume_free_GiB_min']=min(measure['volume_free_GiB_min'],round(shutil.disk_usage(ROOT).free/2**30,3))
            prior=live;last=current
    monitor_thread=threading.Thread(target=monitor,daemon=True);monitor_thread.start()
    def command(name,args):
        existing=next((r for r in progress['steps'] if r['id']==name and r['status']=='PASS'),None)
        if resume and existing:
            print('RESUME '+name+' (same frozen build)',flush=True);return
        print('RUN '+name,flush=True);started=now();log=directory/(name+'.log')
        with log.open('w',encoding='utf-8') as out:
            result=subprocess.run(args,cwd=ROOT,stdout=out,stderr=subprocess.STDOUT,timeout=900)
        row={'id':name,'status':'PASS' if result.returncode==0 else 'FAIL','exit_code':result.returncode,'started_at':started,'completed_at':now(),'log':str(log.relative_to(ROOT)),'log_sha256':sha256(log)}
        progress['steps']=[r for r in progress['steps'] if r['id']!=name]+[row];path.write_text(json.dumps(progress,indent=2),encoding='utf-8')
        print(row['status']+' '+name,flush=True)
        if result.returncode:raise RuntimeError('STAGE_FAILED:'+name)
    py=[sys.executable,'-I','-B'];receipt={'G2':'FAIL','build_digest':build,'generated_at':now(),'scope':'Windows local synthetic multi-party workflow with fixed AI fixture','production_ready':False,'clinical_validation':False}
    try:
        command('unit',py+['-m','pytest','tests','-q','-p','no:cacheprovider','--junitxml','artifacts/final/unit.xml'])
        command('opa',[str(ROOT/'.tools'/'opa.exe'),'test','policies','-v'])
        command('dependencies',py+['scripts/verify_dependencies.py'])
        command('p0-services',py+['scripts/smoke_p0.py','--config','config.synthetic.json'])
        command('p0',py+['scripts/verify_p0.py'])
        command('p1',py+['scripts/verify_p1.py'])
        command('p2',py+['scripts/verify_p2.py'])
        command('p3-before',py+['scripts/verify_p3_core.py','--scenario','before'])
        command('p3-after',py+['scripts/verify_p3_core.py','--scenario','after'])
        command('p3-gate',py+['scripts/verify_p3_gate.py'])
        command('p4',py+['scripts/verify_p4_ui.py'])
        cases=ET.parse(directory/'unit.xml').getroot().findall('.//testcase')
        if not cases or any(c.find('failure') is not None or c.find('error') is not None or c.find('skipped') is not None for c in cases):raise RuntimeError('UNIT_PROOF_INCOMPLETE')
        proofs={name:json.loads((ROOT/'artifacts'/filename).read_text(encoding='utf-8')) for name,filename in
            [('P0','p0-receipt.json'),('P1','p1-receipt.json'),('P2','p2-receipt.json'),('before','p3-before-receipt.json'),('after','p3-after-receipt.json'),('P3','p3-receipt.json'),('P4','p4-receipt.json')]}
        for name,proof in proofs.items():
            if proof.get('code_digest')!=build:raise RuntimeError('STALE_PROOF:'+name)
            field={'P1':'G1','before':'core_flow','after':'core_flow'}.get(name,name)
            if proof.get(field)!='PASS':raise RuntimeError('FAILED_PROOF:'+name)
        for name in ['before','after','P4']:
            proof=proofs[name]
            if not all(v=='STOPPED' for v in proof['stop'].values()):raise RuntimeError('PROCESS_NOT_CONFIRMED_STOPPED')
            file=proof.get('received_file',proof.get('ui_received_file'))
            received=json.loads((ROOT/file).read_text(encoding='utf-8'))
            if digest(received['artifact'])!=received['result_hash'] or digest(received['materials'])!=received['materials_hash']:raise RuntimeError('ACTUAL_RECEIPT_MISMATCH')
        if proofs['before']['isolated_audience_subject']==proofs['after']['isolated_audience_subject']:raise RuntimeError('AUDIENCES_NOT_ISOLATED')
        verify_build(ROOT)
        from rwe.traceability import build_traceability
        trace=build_traceability(cases,proofs)
        if any(t['status']!='PASS' for t in trace['T'] if t['id']!='T-38'):raise RuntimeError('TRACE_NOT_COMPLETE')
        receipt.update(G2='PASS',P5='PASS',P0='PASS',P1='PASS',P2='PASS',P3='PASS',P4='PASS',unit_test_cases=len(cases),
            traceability=trace,proofs={k:{'run_id':v.get('run_id'),'code_digest':v['code_digest']} for k,v in proofs.items()},
            claim='Windows 本机、纯合成数据、AI 替身的多人授权研究闭环通过验收。',
            G3='NOT_RUN',real_ai='NOT_RUN',OCR='NOT_RUN',real_data='NOT_USED',test_mode_note='Fault cases include deterministic component tests; not a claim that every fault was injected into live services.')
        versions=json.loads((ROOT/'versions.lock.json').read_text(encoding='utf-8'));versions.update(scope='G2 local synthetic only',build_lock_sha256=sha256(ROOT/'build.lock.json'),adapter_build_digest=build)
        (ROOT/'versions.lock.json').write_text(json.dumps(versions,ensure_ascii=False,indent=2),encoding='utf-8')
    except Exception as error:receipt.update(error_type=type(error).__name__,reason=str(error),P5='FAIL')
    finally:
        stop.set();monitor_thread.join(3);measure['measurement_note']='Sampled sum RSS of owned descendant processes; shared pages may be counted twice. CPU 100% means one core; short peaks may be missed. Disk free is volume-wide, not exclusively this project.'
        measure['volume_free_GiB_end']=round(shutil.disk_usage(ROOT).free/2**30,3)
        receipt.update(resource_measurement=measure,completed_at=now(),steps=progress['steps'])
        (ROOT/'artifacts'/'mvp-receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'G2':receipt['G2'],'reason':receipt.get('reason'),'receipt':'artifacts/mvp-receipt.json'},ensure_ascii=False));return 0 if receipt['G2']=='PASS' else 1
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--resume',action='store_true');args=ap.parse_args();sys.exit(main(args.resume))
