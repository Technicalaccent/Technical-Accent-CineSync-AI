from pathlib import Path
import shutil,zipfile,hashlib
p=Path('package')
u=Path('update')
for f in u.glob("*.md"):
 if f.name!='BUILD.md':shutil.copyfile(f,p/f.name)
files=sorted(i for i in p.rglob('*') if i.is_file())
with (u/'remove.nsh').open('w') as out:
 for i in files:print('Delete "$INSTDIR\\'+str(i.relative_to(p))+'"',file=out)
 for i in reversed(sorted(i for i in p.rglob("*") if i.is_dir())):print('RMDir "$INSTDIR\\'+str(i.relative_to(p))+'"',file=out)
with zipfile.ZipFile('candidates/Technical-Accent-CineSync-AI-v2.0-Portable.zip','x',zipfile.ZIP_DEFLATED) as z:
 for i in files:
  n=i.relative_to(p).as_posix()
  assert not set(i.parts).intersection({'.cache','__pycache__','.git','local-2'})
  a=zipfile.ZipInfo(n,(2026,1,1,0,0,0))
  z.writestr(a,i.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
print(len(files))
