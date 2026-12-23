import re, json, hashlib, datetime, time, collections, concurrent.futures, sys, ast
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
from urllib.robotparser import RobotFileParser
from urllib.parse import urlsplit
from pathlib import Path
from html import unescape
today=datetime.datetime.now(datetime.timezone.utc).date()
def sources():
 s=Path('apply.html').read_text()
 cat=json.JSONDecoder().raw_decode(s.split(',catalogue=')[1])[0]
 funds=ast.literal_eval(s.split('const funds=')[1].split('funds.push')[0].strip())+json.JSONDecoder().raw_decode(s.split('funds.push(...')[1])[0]
 d=collections.Counter(u.split('#')[0] for i,t,u,k,*_ in cat if k)
 for r in funds:d[r[3].split('#')[0]]=0
 return d
class Limit(HTTPRedirectHandler):
 def redirect_request(self,r,fp,code,msg,h,u):
  if urlsplit(u).scheme!='https' or urlsplit(u).netloc!=urlsplit(r.full_url).netloc:raise ValueError()
  return super().redirect_request(r,fp,code,msg,h,u)
def read(u):
 with build_opener(Limit).open(Request('https://'+u,headers={'User-Agent':'PhDStepsMonitor/1.0 (+https://phdsteps.github.io/)'}),timeout=12) as f:
  if not u.endswith('/robots.txt') and f.headers.get_content_type()!='text/html':raise ValueError()
  b=f.read(3000001)
  if len(b)>3000000:raise ValueError()
  return b.decode(f.headers.get_content_charset() or 'utf8','replace')
def update(old,html,count):
 s=re.sub(r'(?is)<!--.*?-->|<(script|style|nav|footer|noscript|svg|template)\b.*?</\1>',' ',html)
 s=re.sub(r'(?i)</?(?:p|li|div|h[1-6]|br|tr|section)\b[^>]*>','\n',s)
 s=unescape(re.sub('<[^>]+>',' ',s))
 if len(' '.join(s.split()))<600 or re.search('just a moment|captcha|access denied|page not found|verify you are human|404 not found',s.strip()[:600],re.I):raise ValueError()
 lines=[' '.join(l.split()) for l in s.splitlines() if re.search('deadline|applications? (open|close|due)|stipend|tuition|admission requirements|eligibility|截止|学费',l,re.I)]
 h=hashlib.sha256((' '.join(lines) or ' '.join(s.split())).encode()).hexdigest()
 v=dict(old,checked=str(today),ok=True,hash=h)
 if old.get('hash',h)!=h:v.update(changed=str(today),previous=old.get('excerpt'))
 v['excerpt']=next((l for l in lines if 18<len(l)<180 and len(l.split())<=22 and re.search(r'\b20[2-9]\d\b',l) and re.search('deadline|applications? (open|close|due)|stipend|截止',l,re.I)),None) if count<=1 else None
 return v
def run():
 d=sources();path=Path('updates.json');data=json.loads(path.read_text()) if path.exists() else {}
 groups=collections.defaultdict(list)
 for i,(u,n) in enumerate(d.items()):
  if n and (i>=5 if '--sample' in sys.argv else int(hashlib.sha256(u.encode()).hexdigest(),16)%7!=today.weekday()):continue
  host=u.split('/')[0]
  if re.fullmatch('[a-zA-Z0-9.-]+[.][a-zA-Z]{2,}',host):groups[host].append(u)
 def scan(pair):
  host,urls=pair;rp=RobotFileParser()
  try:
   try:rp.parse(read(host+'/robots.txt').splitlines())
   except HTTPError as e:
    if e.code!=404:raise
    rp.allow_all=True
   delay=max(2,rp.crawl_delay('PhDStepsMonitor') or 0)
   if delay>30:raise ValueError()
  except Exception:rp=None
  for u in urls:
   old=data.get(u,{})
   try:
    if not rp or not rp.can_fetch('PhDStepsMonitor','https://'+u):raise ValueError()
    time.sleep(delay);data[u]=update(old,read(u),d[u])
   except Exception:data[u]=dict(old,ok=False,attempt=str(today))
 with concurrent.futures.ThreadPoolExecutor(8) as pool:list(pool.map(scan,groups.items()))
 path.write_text(json.dumps(data,sort_keys=True,ensure_ascii=False,indent=1)+'\n')
 print(len(data),sum(bool(r['ok']) for r in data.values()),'accessible')
if __name__=='__main__':run()
