"""Current runner dependency only; unrelated historical scheduling omitted."""
import ast,os,sys,time
from pathlib import Path
from project_b.m0_recovery_execute import durable_json,read_events
ROOT=Path(__file__).resolve().parents[2]

def supervisor_function():
    """Use established suspended-process Job supervision; zero historical counters."""
    path=ROOT/'src/project_b/serialization_resume_v6.py'
    tree=ast.parse(path.read_text())
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='supervise_v2')
    class Routing(ast.NodeTransformer):
        def visit_ImportFrom(self,n):
            if n.level: n.module='project_b.'+n.module; n.level=0
            return n
        def visit_Assign(self,n):
            if any(isinstance(t,ast.Name) and t.id=='artifact_root' for t in n.targets):
                n.value=ast.Name(id='run',ctx=ast.Load())
            return self.generic_visit(n)
    tree=ast.fix_missing_locations(Routing().visit(ast.Module(body=[fn],type_ignores=[])))
    scope=dict(globals(),PRIOR=0)
    exec(compile(tree,str(path),'exec'),scope)
    return scope['supervise_v2']
