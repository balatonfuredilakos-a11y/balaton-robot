"""Manual, read-only pilot. No database connection."""
import json,uuid,time,argparse
from datetime import datetime,timezone,timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.robotparser import RobotFileParser
from urllib.parse import urlsplit
import requests
from monitor import parse,candidates,ROOT
from eon_adapter import adapt,BASE
AGENT='BalatonBrandMonitor/2.4'
URLS={s['url'] for s in json.loads((ROOT/'pilot_sources.json').read_text()) if s['kind']=='RSS'}
URLS |= {BASE+n for n in ('poweroutage.json','gasoutage.json','unexpectedoutage.json')}
def fetch(url,session,blocked):
 if url not in URLS:raise ValueError('NOT_ALLOWLISTED')
 host=urlsplit(url).hostname
 if host in blocked:raise ValueError('HOST_HOLD')
 def get(u):
  time.sleep(3)
  with session.get(u,timeout=(5,15),allow_redirects=False,stream=True) as r:
   if r.status_code!=200:raise ValueError('HTTP_'+str(r.status_code))
   b=bytearray()
   for chunk in r.iter_content(65536):
    b.extend(chunk)
    if len(b)>5_000_000:raise ValueError('SIZE_LIMIT')
   return bytes(b)
 try:
  rp=RobotFileParser();rp.parse(get('https://'+host+'/robots.txt').decode('utf-8').splitlines())
  if not rp.can_fetch(AGENT,url) or (rp.crawl_delay(AGENT) or rp.crawl_delay('*') or 0)>3 or rp.request_rate(AGENT) or rp.request_rate('*'):raise ValueError('ROBOTS_HOLD')
  return get(url)
 except Exception:
  blocked.add(host);raise

def fresh(r,now):
 try:
  s=r.get('published_at'); d=datetime.fromisoformat(s.replace('Z','+00:00'))
 except (ValueError,AttributeError):
  try:d=parsedate_to_datetime(s)
  except (ValueError,TypeError):return False
 return bool(d.tzinfo and now-timedelta(hours=24)<=d<=now)

def process(url,body,towns,run,now):
 if url.startswith(BASE):
  d=json.loads(body);rows=adapt(d,towns,url.rsplit('/',1)[1],run)
  for r in rows:r['payload']['candidate']['actuality']='UNKNOWN_VALIDITY';r['payload']['monitor']='LIVE_PILOT_REVIEW_ONLY'
  return len(d['outages']),rows
 records=parse('RSS',body,url)
 eligible=[r for r in records if fresh(r,now) and urlsplit(r['url']).hostname=='www.police.hu']
 rows=candidates(eligible,dict(id='POLICE',kind='RSS'),towns,run)
 for r in rows:r['payload']['monitor']='LIVE_PILOT_REVIEW_ONLY'
 return len(records),rows

def main():
 p=argparse.ArgumentParser();p.add_argument('--live',action='store_true');p.add_argument('--eon-approved',action='store_true',help='Use only after manual terms review');p.add_argument('--output',default='pilot_result');a=p.parse_args()
 now=datetime.now(timezone.utc);run=str(uuid.uuid4());towns=json.loads((ROOT/'settlements.json').read_text());logs=[];rows=[];blocked=set();session=requests.Session();session.trust_env=False;session.headers['User-Agent']=AGENT
 for url in sorted(URLS):
  log=dict(url=url,status='NOT_RUN');logs.append(log)
  if not a.live:continue
  if url.startswith(BASE) and not a.eon_approved:log['status']='TERMS_REVIEW_REQUIRED';continue
  try:
   count,found=process(url,fetch(url,session,blocked),towns,run,now);rows.extend(found);log.update(status='PARSED',records=count,candidates=len(found))
  except Exception as e:log.update(status='FAILED_OR_HOLD',error=str(e)[:250])
 rows=list({r['candidate_id']:r for r in rows}.values());report=dict(mode='LIVE_PILOT' if a.live else 'DRY_RUN',coverage='PARTIAL',sources=logs,candidate_count=len(rows),publication='HOLD',import_allowed=False)
 out=Path(a.output);out.mkdir(parents=True,exist_ok=True)
 staging=dict(alert_runs=[dict(run_id=run,mode='DELTA',started_at=now.isoformat(),finished_at=datetime.now(timezone.utc).isoformat(),status='DELTA_PARTIAL',details=report)],alert_candidates=rows)
 for n,d in [('report.json',report),('staging_REVIEW_ONLY.json',staging)]: (out/n).write_text(json.dumps(d,ensure_ascii=False,indent=2))
 print(json.dumps(report,ensure_ascii=False))
if __name__=='__main__':main()
