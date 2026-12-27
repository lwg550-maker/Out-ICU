"""Original checkpoint semantics; PickleBuffer-safe streaming model serialization."""
import hashlib
import os
import pickle
import uuid
from pathlib import Path
from project_b.compact_storage import Store as OriginalStore,preserved_temp,sha

class BufferWriter:
    def __init__(self,handle,guard):self.handle=handle;self.guard=guard
    def write(self,value):
        view=memoryview(value)
        if self.guard:self.guard.check_write(view.nbytes)
        return self.handle.write(view)

class Store(OriginalStore):
    def save_model(self,key,payload):
        p=self.path/(hashlib.sha256(key.encode()).hexdigest()+'.pickle')
        if p.exists():p=p.with_name(p.stem+'.'+uuid.uuid4().hex+'.pickle')
        tmp,handle=preserved_temp(p,self.guard)
        with handle as f:
            pickle.dump(payload,BufferWriter(f,self.guard),protocol=5);f.flush();os.fsync(f.fileno())
        os.replace(tmp,p)
        return {'file':p.name,'sha256':sha(p)}
