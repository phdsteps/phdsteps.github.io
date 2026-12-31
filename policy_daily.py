"""Dated announcements only. A failed feed never erases prior records."""
import datetime as dt, re, json, os, gzip, sys, concurrent.futures as cf
from pathlib import Path
from urllib.parse import urljoin,urlsplit
from urllib.robotparser import RobotFileParser
from email.utils import parsedate_to_datetime
import requests
from bs4 import BeautifulSoup
from defusedxml import ElementTree as ET
from dateutil.parser import parse
now=dt.datetime.now(dt.timezone.utc)
today=now.date()
feeds=dict(x.split() for x in """
CA https://www.canada.ca/en/immigration-refugees-citizenship/news/notices.html
NZ https://www.immigration.govt.nz/about-us/news-centre/
UK https://www.gov.uk/search/news-and-communications.atom?organisations%5B%5D=home-office
NL https://ind.nl/en/news
IE https://www.irishimmigration.ie/news-and-updates/
SG https://www.mom.gov.sg/newsroom/press-releases
FI https://migri.fi/en/news
DK https://www.nyidanmark.dk/en-GB/News-Front-Page
US https://www.uscis.gov/newsroom/alerts
HK https://www.info.gov.hk/gia/rss/general_en.xml
EU https://home-affairs.ec.europa.eu/news_en
KR https://www.immigration.go.kr/immigration_eng/1832/subview.do
FR https://www.service-public.gouv.fr/particuliers/actualites
TW https://goldcard.nat.gov.tw/en/news/
GB https://www.gov.uk/search/news-and-communications.atom?organisations%5B%5D=department-for-science-innovation-and-technology
MY https://esd.imi.gov.my/portal/latest-news/announcement/
IS https://island.is/en/o/directorate-of-immigration/news
PL https://www.gov.pl/web/udsc-en/news
CN https://www.nia.gov.cn/n741440/n741542/index.html
ZA https://www.gov.za/news/media-statements
UK2 https://www.gov.uk/search/news-and-communications.atom?keywords=visa
""".strip().splitlines())
names=dict(x.split(':') for x in 'CA:加拿大 NZ:新西兰 UK:英国 NL:荷兰 SG:新加坡 HK:中国香港 EU:欧盟 KR:韩国 FR:法国 TW:中国台湾 MY:马来西亚 IS:冰岛 PL:波兰 CN:中国 ZA:南非 DK:丹麦 IE:爱尔兰 FI:芬兰 US:美国 SE:瑞典'.split())
extra={'IE2': 'https://enterprise.gov.ie/en/what-we-do/workplace-and-skills/employment-permits/latest-updates/', 'DK2': 'https://uim.dk/nyhedsarkiv/', 'FI2': 'https://infofinland.fi/en/news', 'NZ2': 'https://www.beehive.govt.nz/portfolio/nationalactnew-zealand-first-coalition-government-2023-2026/immigration'}
feeds.update(extra)
def region(k):return k[:2] if k in extra else 'UK' if k in ('GB','UK2') else k
def host(x):return urlsplit(x).hostname
def valid(x,h):
 u=urlsplit(x)
 return u.scheme=='https' and u.netloc==h and not re.search(r'[\s<>\\]',x)
def read(url):
 import time
 for attempt in range(3):
  try:return once(url)
  except requests.HTTPError as e:
   if e.response is None or e.response.status_code not in (502,503,504) or attempt==2:raise
  except (requests.Timeout,requests.ConnectionError) as e:
   if attempt==2 or isinstance(e,requests.exceptions.SSLError):raise
  time.sleep(2**attempt)
def once(url):
 for _ in range(4):
  with requests.get(url,headers={'User-Agent':'PhDStepsNews/1.0 (+https://phdsteps.github.io/)'},timeout=(12,20),allow_redirects=False,stream=True) as r:
   if r.is_redirect:
    nxt=urljoin(url,r.headers['Location'])
    if not valid(nxt,host(url)):raise ValueError('redirect')
    url=nxt;continue
   r.raise_for_status()
   buf=bytearray()
   for chunk in r.iter_content(32768):
    buf.extend(chunk)
    if len(buf)>4000000:raise ValueError('size')
   return bytes(buf)
 raise ValueError('redirect limit')
degree=r"doctoral|doctorate|ph\.?d\b|postdoc|post.doc|post.gradu|master.s degree|researchers?|scientists?|international graduates?|foreign graduates?|higher education|博士|硕士|研究生|科研人才|doctorants?|chercheurs?"
talent=r"high.ly skilled|high.skilled|high potential individual|talent|global talent|employment pass|gold card|TTPS|technology professionals|one pass|人才|高技能|qualifiés?"
migration=r"express entry|skilled (?:migrant|worker|migration)|post.study work|permanent residen|blue card|long.term residen|green card|H-1B|EB-[12]|critical skills|work permit|job.seeker visa|graduate visa|residence permit for (?:work|stud)|技术移民|永久居留|工作签证|carte bleue|talent passport"
def classify(t):
 if re.search('cumulative number|monthly data|arrest|convict|fraud|scam|smuggl|deport|tender|webinar|briefing session|speech at|tourist|arrested',t,re.I):return
 if re.search(migration+'|employment permits?\\b|arbejdstilladelse|erhvervsordning|positivlisten|beløbsordning|international arbejdskraft|green list|accredited employer work visa',t,re.I):return 1
 if re.search(talent,t,re.I) or re.search(degree,t,re.I) and re.search('visa|immigra|permit|recruit|work|residen|attract|endorse|pathway|fast.track|留学|引进|居留|签证|séjour',t,re.I):return 0
def stamp(s):
 s=' '.join(s.split())
 for i,m in enumerate('janvier février mars avril mai juin juillet août septembre octobre novembre décembre'.split(),1):
  s=s.replace(m,dt.date(2020,i,1).strftime('%B'))
 s=s.replace('Publié le ','')
 if not re.search(r'20\d\d',s):raise ValueError('year')
 if re.fullmatch(r'\d{1,2}[.-]\d{1,2}[.-]\d{4}',s):return parse(s,dayfirst=True).date().isoformat()
 if not re.fullmatch(r'(?:\d{4}[-.]\d\d[-.]\d\d|\d{1,2}(?:st|nd|rd|th)? [A-Za-z]+ \d{4}|[A-Za-z]+ \d{1,2}(?:st|nd|rd|th)?,? \d{4})',s):raise ValueError('date')
 return parse(s).date().isoformat()
rules={
 'CA':('li a[href*="/news/notices/"]',1,'span.label'),
 'SG':('article h3 a',2,'time'),
 'CN':('li a[href*="/content.html"]',1,'span'),
 'MY':('a.read-more',1,'p'),
 'PL':('.title a[href*="/web/udsc-en/"]',2,'.date'),
 'FR':('a[data-test="cards-private"]',2,'p.fr-card__desc'),
 'KR':('a.artclLinkView',2,'td'),
 'IS':('a[href*="/directorate-of-immigration/news/"]',0,'p'),
 'EU':('a[href^="/news/"]',2,'time,li'),
 'TW':('h2 a[href^="/en/news/"]',3,'div'),
 'ZA':('a[href^="/news/media-statements/"]',2,'time,span,div'),
 'NL':('a.ind-card__link',2,'[itemprop=datePublished]'),
 'US':('a[href*="/newsroom/alerts/"]',3,'time'),
 'FI':('a[href*="/en/-/"]',2,'time'),
 'NZ':('a[href*="/news-centre/"]',2,'time'),
 'IE':('a[href*="/news-and-updates/"]',3,'time.entry-date'),
 'DK':('a[href*="/News-Front-Page/"]',2,'time')}
def text(x):return ' '.join(x.stripped_strings) if x else ''
def supplement(k,b):
 from urllib.parse import quote
 soup=BeautifulSoup(b,'html.parser',from_encoding='utf-8')
 url=extra[k]
 if k=='IE2':
  for a in soup.select('h1.page-header ~ h2'):
   el=a.find_next_sibling()
   if not el or el.name!='p':continue
   try:d=stamp(text(el))
   except (ValueError,OverflowError):continue
   title=text(a)
   yield title,url+'#:~:text='+quote(title,safe=''),d
  return
 sel={'FI2':'.news-content .news-title a[href]','DK2':'.results-item__text a.results-item__inner-link[href]','NZ2':'a[href*="/release/"]'}[k]
 for a in soup.select(sel)[:100]:
  title=text(a)
  if k=='NZ2':
   box=a.find_parent(['article','li']) or a.find_parent(class_='views-row')
   if not box:continue
   el=box.select_one('time')
   if not el:
    m=re.search(r'\b\d{1,2} [A-Za-z]+ 20\d\d\b',text(box))
    if not m:continue
    raw=m.group()
   else:raw=el.get('datetime','')[:10] or text(el)
  else:
   el=a.parent.parent.select_one('time' if k=='DK2' else '.news-date')
   if not el:continue
   raw=el.get('datetime','')[:10] or text(el)
  try:d=stamp(raw)
  except (ValueError,OverflowError):continue
  link=urljoin(url,a['href'])
  if valid(link,host(url)) and urlsplit(link).path.startswith({'DK2':'/nyhedsarkiv/','NZ2':'/release/','FI2':'/en/w/'}[k]):yield title,link,d

def extract(k,b):
 if k in extra:
  yield from supplement(k,b)
  return
 if k=='HK':
  for it in ET.fromstring(b).findall('.//item'):
   yield it.findtext('title'),it.findtext('link'),parsedate_to_datetime(it.findtext('pubDate')).date().isoformat()
 elif region(k)=='UK':
  for it in ET.fromstring(b).findall('{*}entry'):
   a=it.find('{*}link');t=it.findtext('{*}title');u=a.get('href','')
   if not valid(u,'www.gov.uk') or not u.startswith('https://www.gov.uk/government/news/'):continue
   d=None
   if classify(t)!=None:
    try:d=json.loads(read('https://www.gov.uk/api/content'+urlsplit(u).path))['first_published_at'][:10]
    except Exception:pass
   yield t,u,d
 else:
  soup=BeautifulSoup(b,'html.parser',from_encoding='utf-8')
  selector,n,ds=rules[k]
  for a in soup.select(selector)[:100]:
   box=a
   for _ in range(n):box=box.parent
   title=text(a);d=None
   if k=='MY':title=text(box.select_one('h1'))
   if k=='IS':title=text(a.select('p')[1]) if len(a.select('p'))>1 else ''
   for el in box.select(ds):
    raw=el.get('datetime','')[:10] if re.match(r'^\d{4}-',el.get('datetime','')) else text(el)
    if k=='TW' and re.fullmatch(r'20\d\d [A-Za-z]+ \d+(?:st|nd|th|rd)',raw):raw=raw[5:]+' '+raw[:4]
    try:d=stamp(raw);break
    except (ValueError,OverflowError):pass
   if k=='EU' and not d:
    li=box.find_parent('article')
    if li:
     for e in li.select('li,time'):
      try:d=stamp(text(e));break
      except ValueError:pass
   if k=='NL' and classify(title)!=None and a['href'].startswith('/en/news/'):
    try:
     page=BeautifulSoup(read('https://ind.nl'+a['href']),'html.parser')
     d=page.select_one('meta[property="article:published_time"],meta[name="dcterms.issued"]')['content'][:10]
    except Exception:pass
   yield title,urljoin(feeds[k],a['href']),d
# The two public homepages expose dated recent notices server-side. They are
# limited fallback lists, not substitutes for complete regional news archives.
home_fallbacks={
 'NZ':('https://www.immigration.govt.nz/','.news-announcements-block__list-item a.tile--news-announcements[href^="/about-us/news-centre/"]','.tile__title','.tile__date'),
 'DK':('https://www.nyidanmark.dk/en-gb','.news-wrapper a[href^="/en-GB/News-Front-Page/"]',None,'p.date')
}
def fallback_allowed(url):
 u=urlsplit(url);robots=u.scheme+'://'+u.netloc+'/robots.txt'
 try:raw=read(robots)
 except requests.HTTPError as e:
  return e.response is not None and e.response.status_code==404
 except Exception:return False
 if len(raw)>1000000 or b'<html' in raw[:4096].lower():return False
 parser=RobotFileParser();parser.parse(raw.decode('utf-8-sig',errors='replace').splitlines())
 return parser.can_fetch('PhDStepsNews',url)
def extract_home(k,b):
 url,selector,title_selector,date_selector=home_fallbacks[k]
 soup=BeautifulSoup(b,'html.parser',from_encoding='utf-8')
 for a in soup.select(selector)[:20]:
  t=text(a.select_one(title_selector)) if title_selector else text(a)
  d=None; el=(a if k=='NZ' else a.parent).select_one(date_selector)
  try:d=stamp(text(el))
  except (ValueError,OverflowError):pass
  yield t,urljoin(url,a['href']),d
def scan(k):
 rows=[];count=dated=missing=0;coverage='primary';fallback=None
 try:
  if k in extra and not fallback_allowed(feeds[k]):return dict(status='robots_unavailable_or_denied',seen=0,dates=0,missing=0),[]
  candidates=list(extract(k,read(feeds[k])))
  # Do not use a fallback to evade a denied primary request. Only a successful
  # primary read with no dated links can try the same-host robots-permitted home page.
  if k in home_fallbacks and not any(t and u and d and valid(u,host(feeds[k])) for t,u,d in candidates):
   url=home_fallbacks[k][0]
   if fallback_allowed(url):
    candidates=list(extract_home(k,read(url)));coverage='homepage_latest_only';fallback=url
  for t,u,d in candidates:
   if not t or not u or not valid(u,host(feeds[k])):continue
   count+=1;cat=classify(t)
   if d:dated+=1
   if cat==None or (k=='IE2' and 'seasonal' in t.lower()):continue
   if not d:missing+=1;continue
   try:age=(today-dt.date.fromisoformat(d)).days
   except ValueError:continue
   if not 0<=age<=365 or not 12<=len(t)<=350:continue
   rows.append(dict(c=region(k),t=t,u=u,d=d,g=cat))
  status='partial' if count and dated and coverage=='homepage_latest_only' or missing else 'ok' if count and (dated or k in ['UK','UK2','GB','NL']) else 'empty'
 except Exception as e:
  status=type(e).__name__
  if isinstance(e,requests.HTTPError) and e.response is not None:status='HTTP'+str(e.response.status_code)
 print(k,status,count,dated,len(rows),flush=True)
 result=dict(status=status,seen=count,dates=dated,missing=missing)
 if k in extra:result.update(coverage='supplementary',region=region(k))
 if fallback:result.update(coverage=coverage,fallback=fallback)
 return result,rows
def run():
 p=Path('policy-feed.json')
 old=json.loads(p.read_text()) if p.exists() else {'items':[]}
 records={x['u']:x for x in old['items'] if (today-dt.date.fromisoformat(x['d'])).days<=365}
 stats={}
 with cf.ThreadPoolExecutor(7) as pool:
  for k,(s,items) in zip(feeds,pool.map(scan,feeds)):
   stats[k]=s
   for x in items:records[x['u']]=x
 for line in Path('policy-picks.txt').read_text().splitlines():
  c,d,g,u,t,z=line.split('|')
  assert valid(u,host(u)) and c in names and dt.date.fromisoformat(d)<=today
  records[u]=dict(c=c,d=d,g=int(g),u=u,t=t,z=z)
 if not any(s['status']=='ok' for s in stats.values()):raise RuntimeError('No feeds available')
 payload=dict(checked=now.isoformat(timespec='minutes'),stats=stats,names=names,feeds=feeds,items=sorted(records.values(),key=lambda r:(r['d'],'z' in r,bool(re.search(degree,r['t'],re.I))),reverse=True)[:250])
 p.write_text(json.dumps(payload,ensure_ascii=False,indent=1)+'\n')
 if os.getenv('GITHUB_STEP_SUMMARY'):
  with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as out:
   for k,s in stats.items():print('-',k,s,file=out)
if __name__=='__main__':run()
