import sys,os,json,shutil,multiprocessing as mp,traceback
from concurrent.futures import ProcessPoolExecutor,as_completed
import compact_revision as v
from compact_revision import H,R,B,RUN,en,read,durable_json
from compact_store import Store
from project_b.compact_storage import writer_lock
from project_b.development_parallel import SharedQuota
from project_b.io_recovery_v5 import disk_used
from project_b.m0_recovery_execute import read_events,append_event
from correction_authority import software
import numpy as np
W=6
def init(lock,reserved,stop):
    global guard,fingerprint,parts,lockobj
    import ctypes
    from ctypes import wintypes
    k=ctypes.WinDLL('kernel32',use_last_error=True);k.GetCurrentProcess.restype=wintypes.HANDLE
    k.IsProcessInJob.argtypes=(wintypes.HANDLE,wintypes.HANDLE,ctypes.POINTER(wintypes.BOOL));yes=wintypes.BOOL()
    if not k.IsProcessInJob(k.GetCurrentProcess(),None,ctypes.byref(yes)) or not yes.value:raise RuntimeError('supervised job required')
    fingerprint=v.bind();guard=SharedQuota(RUN,lock,reserved,stop);lockobj=lock
    parts={p['context']:p for p in en.context_data()}
def worker(label):
    pp,sel,engine,_=v.modules();p=parts[label];s=v.spec();en.science()
    fit_backend=sys.modules['renew_development_gbst'].fit_gbst
    def fit(x,t,e,candidate,seed):
        return fit_backend(x,t,e,candidate,dict(project_root=str(B),random_state=seed))
    directory=RUN/'contexts'/en.hashlib.sha256(label.encode()).hexdigest()[:20]
    class Charged(Store):
        def record(self,row):
            if row['state']=='START' and row['physical_fit']:
                with lockobj:append_event(RUN/'GLOBAL_ATTEMPTS.jsonl',{'task':row['key'],'fingerprint':fingerprint})
            super().record(row)
    with writer_lock(directory):
        store=Charged(directory,fingerprint,guard)
        z=engine.run_context(context=label,rows=v.rows(p['core_training'],p['extension_training'],s),target_rows=v.rows(p['core_target'],p['extension_target'],s),ids=p['ids'],target_ids=p['target_ids'],times=p['times'],events=p['events'],spec=s,store=store,fit=fit)
        assert set(z['budgets'])=={'6','11','14'}
        for n,a in z['budgets'].items():
            assert len(a['manual_fields'])<=int(n) and {'selected_gcsm','gcsm_assessment_age_hours'}.intersection(a['manual_fields']) in (set(),{'selected_gcsm','gcsm_assessment_age_hours'})
        ev=store.events();assert sum(x['physical_fit'] and x['state']=='SUCCESS' for x in ev)==195
        assert not any(x['state']=='FAILURE' for x in ev)
        summary=dict(label=label,target_ids=z['target_ids'],budgets=z['budgets'],count=195,fp=fingerprint)
        durable_json(directory/'RESULT.json',dict(sha256=en.digest(summary),payload=summary),exclusive=True)
    return label
def prepare():
    assert not RUN.exists()
    en.bind();software(B);s=v.spec();pp,sel,engine,metrics=v.modules()
    assert len(metrics.required_keys())==180 and sel.BUDGETS==v.BUDGET
    part=next(en.context_data());rows=v.rows(part['core_training'],part['extension_training'],s)
    st=pp.fit_preprocessor(rows,['terminal_gcsm'],s,partition_role='inner_training')
    x=pp.transform_preprocessor(st,rows);assert x.shape==(len(rows),3)
    for i,r in enumerate(rows):
        assert x[i,2]==r['gcsm_unassessable']
        for j,k in enumerate(('selected_gcsm','gcsm_assessment_age_hours')):
            assert x[i,j]==(st['gcsm_medians'][j] if r[k] is None else r[k])
    assert read(R/'internal_validation/STATUS.json')['status']=='PASS'
    assert shutil.disk_usage(H).free>=100*1024**3+128*1024**2
    full=read(R/'internal_validation/EVALUATION_BINDING.json')
    assert full['archive']==en.sha(R/'internal_validation/private_oof.npz')
    durable_json(H/'MANUAL_REGISTRY.json',s,exclusive=True);durable_json(H/'MANIFEST.json',v.manifest(),exclusive=True)
    RUN.mkdir();print('PASS',len(s['groups']),'groups',v.BUDGET,flush=True)
def child():
    if sys.stdin.readline().strip()!='GO':raise RuntimeError('no supervised handshake')
    fp=v.bind();contexts=en.science().context_labels();ctx=mp.get_context('spawn')
    lock=ctx.Lock();res=ctx.Value('q',disk_used(RUN));stop=ctx.Event();done=[]
    with ProcessPoolExecutor(max_workers=W,mp_context=ctx,initializer=init,initargs=(lock,res,stop)) as pool:
        jobs=[pool.submit(worker,c) for c in contexts]
        try:
            for j in as_completed(jobs):
                done.append(j.result());durable_json(RUN/'STATUS.json',dict(stage='fitting',completed=len(done),total=51))
        except BaseException:
            stop.set();durable_json(RUN/'ROOT_CAUSE.json',dict(exception=traceback.format_exc()),exclusive=True);raise
    charges=read_events(RUN/'GLOBAL_ATTEMPTS.jsonl')
    assert len(charges)==len({a['task'] for a in charges})==9945
    durable_json(RUN/'FIT_RECEIPT.json',dict(status='PASS',completed=51,physical_fits=9945,fp=fp),exclusive=True)
    import evaluate
    evaluate.run()
if __name__=='__main__':
    if sys.argv[1]=='prepare':prepare()
    elif sys.argv[1]=='child':child()
    elif sys.argv[1]=='launch':
        from correction_engine import supervisor_function
        v.bind();rep=supervisor_function()([sys.executable,'-B',str(H/'campaign.py'),'child'],RUN,'compact',wall_limit=96*3600,cpu_limit=800*3600,workers=W)
        if rep['outcome']!='SUCCESS' or read(RUN/'STATUS.json')['stage']!='COMPLETE':raise RuntimeError('incomplete compact analysis')
