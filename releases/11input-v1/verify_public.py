"""Verify the closed archive manifest. No model, data access, or dependencies."""
from pathlib import Path
from hashlib import sha256
import ast, csv, sys

root=Path(__file__).resolve().parent
with (root/'MANIFEST_SHA256.tsv').open(encoding='utf-8',newline='') as f:
    rows=list(csv.DictReader(f,delimiter='\t'))
seen=set()
for r in rows:
    rel=Path(r['path'])
    p=root/rel
    if (rel.is_absolute() or '..' in rel.parts or not p.resolve().is_relative_to(root)
            or p.is_symlink() or not p.is_file() or r['path'] in seen):
        sys.exit(f'Invalid path: {rel}')
    seen.add(r['path'])
    b=p.read_bytes()
    if len(b)!=int(r['bytes']) or sha256(b).hexdigest()!=r['sha256']:
        sys.exit(f'Integrity check failed: {rel}')
    if p.suffix=='.py':
        ast.parse(b,filename=str(rel))
actual={p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}
unexpected=actual-(seen|{'MANIFEST_SHA256.tsv'})
if unexpected:
    sys.exit(f'Unexpected archive files: {sorted(unexpected)}')
print(f'PASS: {len(seen)} files verified; no training or data access performed.')

