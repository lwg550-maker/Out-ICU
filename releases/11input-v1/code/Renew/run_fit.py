from pathlib import Path
import sys,os,shutil,json,traceback
for k in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):os.environ[k]='1'
import renew_engine as en
from renew_engine import H,B,RUN,sha,durable_json
from project_b.development_parallel import SharedQuota,atomic_json
from project_b.m0_recovery_execute import append_event,read_events
from project_b.io_recovery_v5 import disk_used
import multiprocessing as mp
from concurrent.futures import ProcessPoolExecutor,as_completed
import numpy as np
NWORK=6
def verify():
    import development_preprocessing as prep
    from project_b.a5_common import generate_inner_folds
    from importlib.metadata import version
    from correction_authority import software
    versions=software(B)
    checked=0;zeros=set()
    for q in en.context_data():
        c=q['context'];raw=q['core_training']
        ctx='A5|2026102405|full_development' if c=='full_development' else {k:int(v) for k,v in (p.split('=') for p in c.split('|'))}
        a=np.array(generate_inner_folds(q['ids'],q['events'],ctx,{}))
        for k in [0,1,2,3,4,5]:
            tr=np.where(a!=k)[0].tolist()
            u=[raw[i]['gcsm_unassessable'] for i in tr]; tag=en.label(c,k)
            if max(u)==min(u):
                assert max(u)==0 and tag in en.FIVE
                x,cols,_=prep.generate_c2_design(raw,tr);records=[dict(zip(cols,row)) for row in x]
                opts={**prep.load_frozen_preprocessing_spec(B),'renew_partition':tag,'partition_role':'inner_training','model_level':'M1'}
                for family in ['EN','GBST']:
                    p=prep.fit_preprocessor(records,None,tr,opts,family)
                    z=np.array(prep.transform_preprocessor(p,records,None,tr))
                    assert z.shape==(len(tr),20) and np.all(z[:,17]==0)
                zeros.add(tag)
            else:assert tag not in en.FIVE
            checked+=1
    assert zeros==en.FIVE and checked==306
    assert shutil.disk_usage(H).free>=100*1024**3+128*1024**2
    return dict(checked_training_partitions=checked,constant_only=sorted(zeros),development_only=True,
                software=versions,free_GiB=shutil.disk_usage(H).free/2**30)
def init(lock,counter,stop):
    global quota,lock_for_charge,parts
    import ctypes
    from ctypes import wintypes
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    k.GetCurrentProcess.restype=wintypes.HANDLE
    k.IsProcessInJob.argtypes=(wintypes.HANDLE,wintypes.HANDLE,ctypes.POINTER(wintypes.BOOL))
    yes=wintypes.BOOL()
    if not k.IsProcessInJob(k.GetCurrentProcess(),None,ctypes.byref(yes)) or not yes.value:raise RuntimeError('supervised job required')
    en.bind();quota=SharedQuota(RUN,lock,counter,stop);lock_for_charge=lock
    parts={q['context']:q for q in en.context_data()}
def worker(c):
    science=en.science()
    class Ledger(science.DurableTasks):
        def _record(self,row):
            if row['action']=='START':
                with lock_for_charge:
                    append_event(RUN/'GLOBAL_ATTEMPTS.jsonl',dict(task=row['task'],fingerprint=self.fingerprint))
            super()._record(row)
    directory=RUN/'contexts'/en.hashlib.sha256(c.encode()).hexdigest()
    with Ledger(directory,en.ACTIVE) as ledger:
        ledger.context=c;ledger.guard=quota;ledger.ceiling=298
        out=science.run_one_context(ledger=ledger,project_root=B,**parts[c])
        durable_json(directory/'CONTEXT.json',dict(fingerprint=en.ACTIVE,context=c,payload=out,sha256=en.digest(out)),exclusive=True)
    return c
def child():
    if sys.stdin.readline().strip()!='GO':raise RuntimeError('missing supervised handshake')
    en.bind()
    contexts=en.science().context_labels()
    first=['outer_repeat=2|outer_fold=3','outer_repeat=5|outer_fold=3','outer_repeat=7|outer_fold=2','outer_repeat=8|outer_fold=1','outer_repeat=9|outer_fold=4']
    labels=first+[c for c in contexts if c not in first]
    assert len(set(labels))==len(labels)==51
    ctx=mp.get_context('spawn');lock=ctx.Lock();count=ctx.Value('q',disk_used(RUN));stop=ctx.Event()
    done=[]
    with ProcessPoolExecutor(max_workers=NWORK,mp_context=ctx,initializer=init,initargs=(lock,count,stop)) as pool:
        jobs={pool.submit(worker,c):c for c in labels}
        try:
            for job in as_completed(jobs):
                done.append(job.result())
                atomic_json(RUN/'PROGRESS.json',dict(completed=done,total=51,status='RUNNING'))
        except BaseException:
            stop.set();durable_json(RUN/'ROOT_CAUSE.json',{'context':jobs[job],'exception':traceback.format_exc()},exclusive=True)
            for job in jobs:job.cancel()
            raise
    from project_b.development_accounting import build_receipt,read_skips
    states={};skips={}
    for path in (RUN/'contexts').iterdir():
        for row in read_events(path/'attempts.jsonl'):states[row['task']]=row['action']
        skips.update(read_skips(path,en.ACTIVE))
    charges=read_events(RUN/'GLOBAL_ATTEMPTS.jsonl')
    assert len(charges)==len(states)==len({row['task'] for row in charges})
    receipt=build_receipt(states,skips)
    assert len(states)+len(skips)==15198 and 'START' not in states.values()
    durable_json(RUN/'FIT_RECEIPT.json',receipt,exclusive=True)
    atomic_json(RUN/'PROGRESS.json',dict(completed=done,total=51,status='DEVELOPMENT_FITTING_COMPLETE'))
if __name__=='__main__':
    sys.path.insert(0,str(B/'audit/cohort_correction_20261105'))
    mode=sys.argv[1]
    if mode=='prepare':
        report=verify()
        RUN.mkdir(exist_ok=False)
        durable_json(RUN/'MANIFEST.json',en.manifest(),exclusive=True);en.bind()
        durable_json(RUN/'LAUNCH_CHECKS.json',report,exclusive=True)
        print('verified',report['checked_training_partitions'],report['free_GiB'])
    elif mode=='child':child()
    elif mode=='launch':
        from correction_engine import supervisor_function
        en.bind()
        report=supervisor_function()([sys.executable,'-B',str(Path(__file__).resolve()),'child'],RUN,'main',wall_limit=96*3600,cpu_limit=800*3600,workers=NWORK)
        if report['outcome']!='SUCCESS' or not (RUN/'FIT_RECEIPT.json').exists():raise RuntimeError('incomplete run')
    else:raise ValueError(mode)
