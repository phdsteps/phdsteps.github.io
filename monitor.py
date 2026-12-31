import re, json, hashlib, datetime, time, collections, concurrent.futures, sys, ast
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
from urllib.robotparser import RobotFileParser
from urllib.parse import urlsplit
from pathlib import Path
from html import unescape
today=datetime.datetime.now(datetime.timezone.utc).date()
REPLACEMENTS={"www.ai.hku.hk/programmes/research-based":"ai.hku.hk/index.php/programmes/research-based","handbook.uts.edu.au/courses/c02093.html":"www.uts.edu.au/courses/doctor-of-philosophy-phd-thesis-artificial-intelligence","handbook.uts.edu.au/courses/c02094.html":"www.uts.edu.au/courses/doctor-of-philosophy-phd-thesis-software-engineering","handbook.uts.edu.au/courses/c02095.html":"www.uts.edu.au/courses/doctor-of-philosophy-phd-thesis-engineering","handbook.uts.edu.au/courses/c02096.html":"www.uts.edu.au/courses/doctor-of-philosophy-phd-thesis-computer-science","www.educ.cam.ac.uk/about-us/our-people/wegerif":"faculty.educ.cam.ac.uk/about-us/our-people/wegerif","www.cs.cmu.edu/degree-type/doctoral":"www.cs.cmu.edu/education/phd/","ppgsi.each.usp.br/overview/?lang=en":"www5.each.usp.br/mestrado-e-doutorado-academico-em-sistemas-de-informacao/","www.isct.ac.jp/plugins/cms/component_download_file.php?contentsDataId=&contentsId=&fileName=School+of+Computing+Brochure&key=b8c842e4b04a3cbb8c2f2223576a1f01.pdf&pageId=3328&prevId=&type=1":"www.isct.ac.jp/en/001/about/organizations/school-of-computing"}

# Track full verified programme/format sources conservatively in the existing official-source workflow.
MATERIALS_GUIDE='www.ox.ac.uk/admissions/graduate/application-guide/supporting-documents/supporting-documents-requirements'
MATERIALS_WATCH={MATERIALS_GUIDE,'www.ox.ac.uk/admissions/graduate/courses/dphil-computer-science','www.ox.ac.uk/admissions/graduate/courses/dphil-mathematics'}
def materials_observation(old,html,url):
 # Full readable page digest: a changed hash is evidence for manual review, not a confirmed rule change.
 s=re.sub(r'(?is)<!--.*?-->|<(script|style|nav|footer|noscript|svg|template)\b.*?</\1>',' ',html)
 plain=' '.join(unescape(re.sub('<[^>]+>',' ',s)).split())
 terms=('file format','file size','pdf') if url==MATERIALS_GUIDE else ('completing your application','referees','official transcript','application deadlines')
 if len(plain)<600 or not all(term in plain.lower() for term in terms):raise ValueError('content_review')
 digest=hashlib.sha256(plain.encode()).hexdigest()
 prev=old.get('materials_hash')
 v=dict(materials_hash=digest,materials_observed=str(today),materials_pending=old.get('materials_review_ack')!=digest)
 history=old.get('materials_history',[])
 if prev!=digest:history=(history+[dict(date=str(today),before=prev,after=digest)])[-5:]
 v['materials_history']=history
 return v

def calendar_sources():
 rows=json.JSONDecoder().raw_decode(Path('calendar.html').read_text().split('const datesData=',1)[1])[0]
 if not rows:raise ValueError('Empty calendar')
 for key,c,date,kind,title,note,url in rows:
  parsed=urlsplit(url)
  if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.port:raise ValueError('Invalid calendar URL')
  yield url[8:].split('#')[0],key,datetime.date.fromisoformat(date[:10])

def sources():
 s=Path('apply.html').read_text()
 cat=json.JSONDecoder().raw_decode(s.split(',catalogue=')[1])[0]
 funds=ast.literal_eval(s.split('const funds=')[1].split('funds.push')[0].strip())+json.JSONDecoder().raw_decode(s.split('funds.push(...')[1])[0]
 d=collections.Counter(u.split('#')[0] for i,t,u,k,*_ in cat if k)
 for r in funds:d[r[3].split('#')[0]]=0
 faculty=json.JSONDecoder().raw_decode(s.split('const [criteria,faculty,profiles]=',1)[1])[0][1]
 extras=ast.literal_eval('['+s.split('mentors.unshift(',1)[1].split('\n')[0].rstrip(' ;\r')[:-1]+']')
 for rows,col in ((faculty,2),(extras,3)):
  for row in rows:
   d.setdefault(row[col].split('#')[0],2)
 d.setdefault(MATERIALS_GUIDE,1)
 if not cat or not funds or not faculty:raise ValueError('Empty catalogue')
 print('Records:',len(cat),'catalogue,',len(funds),'funding,',len(faculty)+len(extras),'supervisors;',len(d),'unique monitored sources')
 return d
class Limit(HTTPRedirectHandler):
 def redirect_request(self,r,fp,code,msg,h,u):
  if urlsplit(u).scheme!='https' or urlsplit(u).netloc!=urlsplit(r.full_url).netloc:raise ValueError('redirect_review')
  return super().redirect_request(r,fp,code,msg,h,u)
def read(u):
 with build_opener(Limit).open(Request('https://'+u,headers={'User-Agent':'PhDStepsMonitor/1.0 (+https://phdsteps.github.io/)'}),timeout=35 if u.endswith('/robots.txt') else 25) as f:
  kind=f.headers.get_content_type()
  if not u.endswith('/robots.txt') and kind not in ('text/html','application/xhtml+xml','application/pdf','application/octet-stream'):raise ValueError('non_html')
  b=f.read(3000001)
  if len(b)>3000000:raise ValueError('oversize')
  if not u.endswith('/robots.txt') and kind in ('application/pdf','application/octet-stream'):
   if not b.startswith(b'%PDF-') or b'%%EOF' not in b[-2048:]:raise ValueError('non_html')
   return b
  try:return b.decode(f.headers.get_content_charset() or 'utf8','replace')
  except LookupError:return b.decode('utf8','replace')
def update(old,html,count,mentor=False):
 s=re.sub(r'(?is)<!--.*?-->|<(script|style|nav|footer|noscript|svg|template)\b.*?</\1>',' ',html)
 s=re.sub(r'(?i)</?(?:p|li|div|h[1-6]|br|tr|section)\b[^>]*>','\n',s)
 s=unescape(re.sub('<[^>]+>',' ',s))
 plain=' '.join(s.split())
 if re.search('just a moment|captcha|access denied|page not found|verify you are human|404 not found|enable javascript and cookies',plain[:700],re.I):raise ValueError('challenge_or_missing')
 if len(plain)<600:
  if len(plain)<300 or not re.search(r'\b(ph\.?\s?d|doctor of philosophy|doctoral)\b',plain,re.I) or not re.search(r'admission requirements|degree requirements|application deadline|graduate credits',plain,re.I):raise ValueError('short_content')
 lines=[' '.join(l.split()) for l in s.splitlines() if re.search('deadline|applications? (open|close|due)|stipend|tuition|admission requirements|eligibility|截止|学费',l,re.I)]
 if mentor:
  lines=[l for l in s.splitlines() if re.search('accepting|supervising|research interests|seeking students|available to supervise|recruiting',l,re.I)]
 h=hashlib.sha256((' '.join(lines) or ' '.join(s.split())).encode()).hexdigest()
 v=dict(old,checked=str(today),ok=True,hash=h)
 if old.get('hash',h)!=h:v.update(changed=str(today),previous=old.get('excerpt'))
 v['excerpt']=next((l for l in lines if 18<len(l)<180 and len(l.split())<=22 and re.search(r'\b20[2-9]\d\b',l) and re.search('deadline|applications? (open|close|due)|stipend|截止',l,re.I)),None) if count<=1 else None
 v.pop('error',None)
 v.pop('attempt',None)
 if old.get('hash',h)!=h:
  v['history']=(old.get('history',[])+[dict(date=str(today),before=old.get('excerpt'),after=v['excerpt'],prior_hash=old['hash'])])[-5:]
 return v

from urllib.parse import urljoin
from html.parser import HTMLParser
class Links(HTMLParser):
 def __init__(self):
  super().__init__();self.items=[];self.href=None
 def handle_starttag(self,tag,attrs):
  if tag=='a':self.href=dict(attrs).get('href');self.words=[]
 def handle_data(self,x):
  if self.href:self.words.append(x)
 def handle_endtag(self,tag):
  if tag=='a' and self.href:
   self.items.append((self.href,' '.join(' '.join(self.words).split())))
   self.href=None

def candidates(u,page,known):
 clean=re.sub(r'(?is)<!--.*?-->|<(script|style|footer|noscript|svg|template)\b.*?</\1>',' ',page)
 p=Links();p.feed(clean)
 result=[];host=u.split('/')[0]
 for href,title in p.items:
  if not 7<len(title)<135 or not re.search(r'\b(?:ph\.?d|dphil|doctor of philosophy)\b|博士学位',title,re.I):continue
  try:q=urlsplit(urljoin('https://'+u,href))
  except ValueError:continue
  key=host+q.path
  if q.scheme=='https' and q.netloc==host and not q.query and re.fullmatch(r'/[\w./%-]{3,260}',q.path) and key.rstrip('/') not in known and not key.endswith('.pdf'):
   result.append(['programme',title,key])
 blocks=re.sub(r'(?i)</?(?:p|li|div|h[1-6]|br|tr|section)\b[^>]*>','\n',clean)
 rules={'deadline':r'deadline|applications? (?:close|due)|截止','language':r'IELTS|TOEFL|雅思|托福','grades':r'GPA|grade point|second.class|均分','funding':r'tuition|stipend|学费','degree':r"master.s degree|bachelor.s degree|硕士学位",'proposal':r'research proposal|研究计划'}
 fields=[]
 for ln in unescape(re.sub('<[^>]+>',' ',blocks)).splitlines():
  ln=' '.join(ln.split())
  if not 9<len(ln)<=240:continue
  for kind,pattern in rules.items():
   if re.search(pattern,ln,re.I) and (kind in ('degree','proposal') or re.search(r'\d',ln)):
    fields.append([kind,ln,u]);break
 return [list(x) for x in dict.fromkeys(map(tuple,fields[:12]+result[:30]))]

def run():
 test=candidates('a.edu/list','<p>IELTS 7.0 overall</p><a href="/science">Science PhD</a><a href="https://evil.org/phd">History PhD</a>',set())
 assert test==[['language','IELTS 7.0 overall','a.edu/list'],['programme','Science PhD','a.edu/science']]
 assert not candidates('a.edu/list','<a href="/science">Science PhD</a>',{'a.edu/science'})
 d=sources();path=Path('updates.json');data=json.loads(path.read_text()) if path.exists() else {}
 calendar=list(calendar_sources())
 original=set(d)
 for u,key,deadline in calendar:
  if deadline>=today-datetime.timedelta(days=1):d.setdefault(u,1)
 groups=collections.defaultdict(list)
 # Exercise change detection before any live reads.
 sample='<p>'+('Academic programme details '*32)+'</p><p>Application deadline 2027-01-01</p>'
 baseline=update({},sample,1)
 assert 'changed' not in update(baseline,sample,1)
 revised=update(baseline,sample.replace('2027','2028'),1)
 assert revised['history'][0]['before']==baseline['excerpt'] and '2028' in revised['excerpt']
 try:update(baseline,'<p>Access denied</p>',1)
 except ValueError:pass
 else:raise AssertionError('invalid response accepted')
 for bad in ('<p>PhD Admission requirements</p>', '<p>Verify you are human</p>'+sample):
  try:update({},bad,1)
  except ValueError:pass
  else:raise AssertionError('Invalid page accepted')
 print('Regression checks passed',flush=True)
 known={k.rstrip('/') for k in d}
 # Continue verifying links to projects added by review. Otherwise an approved
 # discovery suppresses its own evidence on the next source refresh.
 snapshot=Path('_catalogue_base.json')
 if snapshot.exists():
  ledger=json.loads(snapshot.read_text())
  def links(rows):return {r[2].split('#')[0].rstrip('/') for r in rows}
  known-=links(ledger['merged'])-links(ledger['original'])
  assert not ((links(ledger['merged'])-links(ledger['original'])) & known)
 pilot=not any('review' in v for v in data.values())
 start=time.monotonic()
 def priority(u):
  r=data.get(u,{})
  return (u in data,d[u]!=0,r.get('attempt') or r.get('checked') or '',u)
 for u in sorted(d,key=priority):
  effective=REPLACEMENTS.get(u,u)
  host=effective.split('/')[0]
  r=data.get(u,{})
  if u in REPLACEMENTS and r.get('effective')!=effective:r={}
  elif r.get('attempt')==str(today) and r.get('error') not in ('content_review','robots_TimeoutError','robots_ConnectionResetError','robots_RemoteDisconnected','robots_gaierror','robots_OSError','HTTP_500'):continue
  if not re.fullmatch('[a-zA-Z0-9.-]+[.][a-zA-Z]{2,}',host) or host.endswith(('.internal','.local','.localhost')):continue
  if r.get('attempt')==str(today) and r.get('error') in ('HTTP_403','robots_HTTP_403','HTTP_404','robots_disallow','HTTP_429','robots_HTTP_429','robots_SSLCertVerificationError','redirect_review','robots_redirect_review'):continue
  days=1 if any(link==u and today<=end<=today+datetime.timedelta(days=30) for link,_,end in calendar) or not d[u] or not r.get('ok') else 7
  if ('/researcher/' in u or 'review' in r) and r.get('ok') and r.get('checked','')>str(today-datetime.timedelta(days=days)):continue
  if '--sample' in sys.argv and sum(map(len,groups.values()))>=5:break
  if pilot and ('/researcher/' in u or len(groups[host])>=3 or sum(map(len,groups.values()))>=80):continue
  groups[host].append(u)
 print('Due:',sum(map(len,groups.values())),flush=True)
 if '--validate' in sys.argv:return
 def reason(err):
  if isinstance(err,HTTPError):return 'HTTP_'+str(err.code)
  if isinstance(err,ValueError):return str(err) if str(err) in ('redirect_review','non_html','oversize','short_content','challenge_or_missing') else 'content_review'
  return type(getattr(err,'reason',err)).__name__
 def scan(pair):
  if time.monotonic()-start>1330:return
  host,urls=pair;rp=RobotFileParser()
  try:
   try:rp.parse(read(host+'/robots.txt').splitlines())
   except HTTPError as e:
    if e.code!=404:raise
    rp.allow_all=True
   delay=max(2,rp.crawl_delay('PhDStepsMonitor') or 0)
   if delay>30:raise ValueError()
  except Exception as err:rp=None;policy_error=reason(err)
  for u in urls:
   if time.monotonic()-start>1330:break
   old=data.get(u,{})
   try:
    effective=REPLACEMENTS.get(u,u)
    if effective!=u:old=dict(old,effective=effective,previous_error=old.get('previous_error',old.get('error')))
    if not rp or not rp.can_fetch('PhDStepsMonitor','https://'+effective):
     data[u]=dict(old,ok=False,attempt=str(today),error='robots_'+policy_error if not rp else 'robots_disallow');continue
    time.sleep(delay)
    try:page=read(effective)
    except Exception as transient:
     if old.get('error')=='TimeoutError' or time.monotonic()-start>1290 or reason(transient) not in ('TimeoutError','ConnectionResetError','HTTP_502','HTTP_503','HTTP_504') or (isinstance(transient,HTTPError) and transient.headers.get('Retry-After')):raise
     time.sleep(max(8,delay));page=read(effective)
    mentor='/researcher/' in u
    if isinstance(page,bytes):
     digest=hashlib.sha256(page).hexdigest()
     record=dict(old,checked=str(today),ok=True,hash=digest,format='PDF',manual_review=True,review=[])
     if old.get('hash')!=digest:record['changed']=str(today)
     for key in ('attempt','error','excerpt'):record.pop(key,None)
     data[u]=record;continue
    record=update(old,page,d[u],mentor)
    record.pop('manual_review',None);record.pop('format',None)
    if u in MATERIALS_WATCH:record.update(materials_observation(old,page,u))
    if u==MATERIALS_GUIDE or effective!=u or u not in original:
     record['review']=[];record['manual_review']=True
    elif not mentor:record['review']=candidates(u,page,known)
    data[u]=record
   except Exception as e:data[u]=dict(old,ok=False,attempt=str(today),error=reason(e))
 with concurrent.futures.ThreadPoolExecutor(8) as pool:list(pool.map(scan,groups.items()))
 print('Candidate rows',sum(len(v.get('review',[])) for v in data.values()))
 import os
 if os.getenv('GITHUB_STEP_SUMMARY'):
  with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as out:
   print('## Application calendar · review required before deadline edits',file=out)
   for url,key,day in calendar:
    if day<today-datetime.timedelta(days=1):continue
    row=data.get(url,{})
    status='pending' if not row else 'failed' if not row.get('ok') else 'changed' if row.get('changed')==str(today) else 'checked'
    if status!='checked' or day<=today+datetime.timedelta(days=7):
     print('-',re.sub('[^a-zA-Z0-9_-]','',key),day,status,file=out)
   print('## Application materials evidence · manual review only',file=out)
   for u in sorted(MATERIALS_WATCH):
    r=data.get(u,{})
    status='not checked' if not r else 'failed' if not r.get('ok') else 'manual review pending' if r.get('materials_pending') else 'observed'
    print('-',u,status,r.get('materials_observed',''),r.get('materials_hash','')[:12],file=out)
   print('## PhDSteps · Official sources',file=out)
   print('PDF files read, content pending manual verification:',sum(data.get(u,{}).get('format')=='PDF' for u in d),file=out)
   errors=collections.Counter(data[u].get('error','unknown') for u in d if u in data and not data[u].get('ok'))
   print('Unresolved:',sum(errors.values()),' | Previously unchecked:',sum(u not in data for u in d),file=out)
   for why,count in errors.most_common():print('-',why,count,file=out)
   print('Deferred due this run:',sum(u not in data or (data[u].get('attempt') or data[u].get('checked'))!=str(today) for group in groups.values() for u in group),file=out)
   for label,urls in [('Review changes',[u for u in d if data.get(u,{}).get('changed')==str(today)]),('Failed checks',[u for u in d if u in data and not data[u].get('ok')]),('Queued',[u for u in d if u not in data])]:
    print('###',label,len(urls),file=out)
    for u in urls[:30]:print('- <https://'+re.sub(r'[^a-zA-Z0-9./_?&=%+-]','',u)+'>',file=out)
 path.write_text(json.dumps(data,sort_keys=True,ensure_ascii=False,indent=1)+'\n')
 print(len(data),sum(bool(r['ok']) for r in data.values()),'accessible')
if __name__=='__main__':run()
def qs_watch():
 import urllib.request,os,html
 from pathlib import Path
 url='https://www.topuniversities.com/qs-top-uni-wur'
 try:
  with urllib.request.urlopen(url,timeout=18) as response:
   if urlsplit(response.url).hostname!='www.topuniversities.com':raise ValueError()
   page=response.read(6000000).decode()
  clean=' '.join(html.unescape(re.sub('<[^>]*>',' ',page)).split())
  versions=set(re.findall(r'QS World University Rankings[®™ ]+(20\d\d)\b',clean,re.I))
  if not versions:raise ValueError()
  current=max(versions)
  if current!='2027':msg='New edition detected: '+current+'. Map university identities before publication.'
  else:
   rows=re.findall('<tr><td>([0-9]+)</td><td>[^<]+<br>([^<]+)</td>',Path('apply.html').read_text())
   confirmed=sum(bool(re.search(r'(?<!\d)=?'+rank+r'\s+'+re.escape(html.unescape(name)),clean)) for rank,name in rows)
   msg=f'2027: {confirmed}/200 rank and name pairs verified. '+('Review unmatched records.' if confirmed!=200 else 'No revision needed.')
 except Exception as e: msg='Source unavailable or ambiguous. Retained last verified edition. '+type(e).__name__
 print('QS check:',msg)
 if os.getenv('GITHUB_STEP_SUMMARY'):
  with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as out:print('### QS edition monitor\n'+msg+'\n'+url,file=out)
if __name__=='__main__':qs_watch()
