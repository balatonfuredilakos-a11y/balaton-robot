import argparse,json,re,uuid,time,unicodedata
from pathlib import Path
from datetime import datetime,timezone,timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree as ET
import requests
from bs4 import BeautifulSoup
ROOT=Path(__file__).parent
load=lambda n:json.loads((ROOT/n).read_text(encoding='utf-8'))
uid=lambda s:str(uuid.uuid5(uuid.NAMESPACE_URL,'balatonbrand:monitor:'+s))
def clean(s):return unicodedata.normalize('NFC',BeautifulSoup(str(s or ''),'html.parser').get_text(' ',strip=True))
def date(s):
 try:
  d=datetime.fromisoformat(s.replace('Z','+00:00'))
 except (ValueError,AttributeError):
  try:d=parsedate_to_datetime(s)
  except (ValueError,TypeError):return None
 return d if d.tzinfo else None

def classify(records,now):
 towns=load('settlements.json'); out={}
 for r in records:
  u=r.get('source_url',''); d=date(r.get('published_at'))
  if urlsplit(u).hostname!='www.police.hu' or urlsplit(u).scheme!='https' or not d or not now-timedelta(hours=24)<=d<=now:continue
  text=clean(r.get('title'))+' '+clean(r.get('description'))
  text=re.sub(r'\b[\w-]+\s+(?:megyei|vármegyei)\s+rendőr-főkapitányság\w*',' ',text,flags=re.I).casefold()
  if not any(w in text for w in ['útlezárás','útzár','forgalomkorlátozás','elterelés','eltűnt','eltűnés','keressük','evakuálás','veszélyhelyzet']):continue
  matches=[t['settlement_ref_id'] for t in towns if re.search(r'(?<!\w)'+re.escape((t.get('settlement') or t.get('name')).casefold())+r'(?:ben|ban|en|on|ön|nál|nél|ról|ről|ra|re|ba|be|ból|ből|i)?(?!\w)',text)]
  out[u]={'title':clean(r.get('title')),'description':clean(r.get('description')),'published_at':d.isoformat(),'source_url':u,'settlement_matches':matches,'category':'H','valid_from':None,'valid_to':None,'verification':'NEEDS_VERIFICATION','actuality':'UNKNOWN_VALIDITY','next_recheck_at':(now+timedelta(hours=1)).isoformat(),'publication_status':'HOLD'}
 return list(out.values())

def live():
 records=[]; logs=[]; blocked=set(); robots={}; session=requests.Session(); session.trust_env=False; agent='BalatonBrandMonitor/1.0'; session.headers['User-Agent']=agent
 def get(url):
  time.sleep(3)
  with session.get(url,timeout=(10,25),allow_redirects=False,stream=True) as r:
   data=b''
   if r.status_code==200:
    for chunk in r.iter_content(65536):
     data+=chunk
     if len(data)>5_000_000:raise ValueError('SIZE_LIMIT')
   return r.status_code,data
 for s in load('sources.json'):
  url=s['url']; host=urlsplit(url).netloc; log={'source':s['id'],'url':url}; logs.append(log)
  try:
   if host in blocked:log['status']='HOST_HOLD';continue
   if host not in robots:
    code,b=get('https://'+host+'/robots.txt')
    if code!=200:blocked.add(host);log.update(status='ROBOTS_HOLD',http=code);continue
    rp=RobotFileParser();rp.parse(b.decode('utf-8',errors='replace').splitlines());robots[host]=rp
   rp=robots[host]
   if not rp.can_fetch(agent,url) or (rp.crawl_delay(agent) or rp.crawl_delay('*') or 0)>3 or rp.request_rate(agent) or rp.request_rate('*'):log['status']='ROBOTS_HOLD';continue
   code,b=get(url);log['http']=code
   if code in (403,429):blocked.add(host)
   if code!=200:log['status']='HTTP_HOLD';continue
   if s['kind']=='RSS':
    root=ET.fromstring(b)
    if root.tag!='rss':raise ValueError('NOT_RSS')
    items=root.findall('./channel/item');log.update(status='RSS_PROCESSED',items=len(items))
    for i in items:records.append(dict(title=i.findtext('title'),description=i.findtext('description'),source_url=i.findtext('link') or '',published_at=i.findtext('pubDate')))
   else:
    soup=BeautifulSoup(b,'html.parser');log.update(status='HTML_REVIEW_ONLY',headlines=list(dict.fromkeys(h.get_text(' ',strip=True) for h in soup.select('h1,h2,h3')))[:40])
  except Exception as e:log.update(status='ERROR',error=type(e).__name__)
 return records,logs

def main():
 a=argparse.ArgumentParser();a.add_argument('--live',action='store_true');a.add_argument('--output',default='result');args=a.parse_args()
 if args.live:records,logs=live();now=datetime.now(timezone.utc)
 else:r=load('replay.json');records,logs=r['police'],r['logs'];now=date(r['as_of'])
 candidates=classify(records,now); run=uid(now.isoformat()); out=Path(args.output);out.mkdir(parents=True,exist_ok=True)
 rows=[dict(candidate_id=uid(c['source_url']),run_id=run,source_url=c['source_url'],payload={'candidate':c,'monitor':'POLICE_RSS'},status='HOLD') for c in candidates]
 report={'mode':'LIVE' if args.live else 'REPLAY','checked_at':now.isoformat(),'sources':logs,'rss_records':len(records),'candidate_count':len(rows),'coverage':'PARTIAL','publication':'HOLD'}
 staging={'alert_runs':[dict(run_id=run,mode='DELTA',started_at=now.isoformat(),finished_at=now.isoformat(),status='DELTA_PARTIAL',details=report)],'alert_candidates':rows}
 for name,data in [('report.json',report),('staging.json',staging)]: (out/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps({k:v for k,v in report.items() if k!='sources'},ensure_ascii=False))
if __name__=='__main__':main()
