"""Current runner dependency only; unrelated historical scheduling omitted."""
import json,os,sys
from pathlib import Path
THREADS=("OMP_NUM_THREADS","MKL_NUM_THREADS","OPENBLAS_NUM_THREADS","NUMEXPR_NUM_THREADS")
_SOFTWARE_CACHE=None

def software(root):
    global _SOFTWARE_CACHE
    import importlib.metadata
    from project_b.a5_common import validate_installed_software_lock
    if sys.version_info[:2]!=(3,12) or Path(sys.executable).resolve()!=root/'.venv-a5/Scripts/python.exe':
        raise PermissionError('LOCKED_PYTHON312_REQUIRED')
    if not sys.dont_write_bytecode: raise PermissionError('PYTHON_B_REQUIRED')
    if any(os.environ.get(k)!='1' for k in THREADS): raise PermissionError('ONE_THREAD_REQUIRED')
    lock=json.loads((root/'config/SOFTWARE_LOCK.json').read_text())
    paths=[root/'config/SOFTWARE_LOCK.json',Path(sys.executable),*[root/r['path'] for r in lock['offline_wheels']]]
    stamps=[(str(p),p.stat().st_size,p.stat().st_mtime_ns,p.stat().st_ctime_ns) for p in paths]
    packages=[(r['distribution'],importlib.metadata.version(r['distribution'])) for r in lock['offline_wheels']]
    key=(stamps,packages)
    if _SOFTWARE_CACHE is not None and _SOFTWARE_CACHE[0]==key: return _SOFTWARE_CACHE[1]
    value={'interpreter':str(Path(sys.executable).resolve()),'version':sys.version,
           'packages':validate_installed_software_lock(root),'threads':{k:'1' for k in THREADS}}
    _SOFTWARE_CACHE=(key,value)
    return value
