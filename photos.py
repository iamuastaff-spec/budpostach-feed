from pathlib import Path
import concurrent.futures, subprocess, re, tempfile, os, shutil
import xml.etree.ElementTree as ET
docs=Path('docs')
source=docs/'budpostach.xml'
data=source.read_bytes()
base='https://budpostach.osadchyvitalia.workers.dev/e/'
public='https://iamuastaff-spec.github.io/budpostach-feed/photos/'
urls=[x.text for x in ET.fromstring(data).iter('image')]
assert urls and all(u.startswith(base) and re.fullmatch(r'\d+\.jpg',u[len(base):]) for u in urls)
names=sorted(set(u[len(base):] for u in urls))
dest=docs/'photos'
dest.mkdir(exist_ok=True)
cache=Path(os.getenv('ORIGINALS','originals'))
cache.mkdir(exist_ok=True)
def download(n):
    if (cache/n).exists(): return
    tmp=cache/(n+'.tmp')
    subprocess.run(['curl','-fsSL','--proto','=https','--retry','3','--max-time','40','-o',tmp,base+n],check=True)
    tmp.replace(cache/n)
todo=[n for n in names if not (dest/n).exists()]
with concurrent.futures.ThreadPoolExecutor(6) as pool:
    list(pool.map(download,todo))
os.environ['MAGICK_THREAD_LIMIT']='1'
with tempfile.TemporaryDirectory() as work:
    for i in range(0,len(todo),80):
        batch=todo[i:i+80]
        subprocess.run(['mogrify','-path',work,'-auto-orient','-resize','552x552','-unsharp','0x1+0.35+0.025','-gravity','center','-background','white','-extent','600x600','-strip','-sampling-factor','4:4:4','-quality','93',*[str(cache/n) for n in batch]],check=True)
        for n in batch:
            shutil.move(str(Path(work)/n),dest/n)
sizes=subprocess.check_output(['identify','-format','%m/%wx%h\\n',*[str(dest/n) for n in names]]).splitlines()
assert sizes==[b'JPEG/600x600']*len(names)
result=data.replace(('<image>'+base).encode(),('<image>'+public).encode())
assert [x.text for x in ET.fromstring(result).iter('image')]==[u.replace(base,public) for u in urls]
assert result.replace(('<image>'+public).encode(),('<image>'+base).encode())==data
(docs/'prom-photos.xml').write_bytes(result)
print(len(urls),len(names),len(todo))
