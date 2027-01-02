"""Offline development candidate; no network or database writes."""
import argparse,csv,hashlib,io,json,re,uuid
from pathlib import Path
from datetime import datetime,timezone
from urllib.parse import urljoin,urlsplit
from defusedxml import ElementTree as ET
from bs4 import BeautifulSoup
ROOT=Path(__file__).parent
KEYS={'A':'gyógyszertár|helyettesítés|rendelés szünetel|orvosi ügyelet','B':'üzletbezárás|ünnepi nyitvatartás|termékvisszahívás','C':'igazgatási szünet|hivatali nyitvatartás|parkolási változás','D':'áramszünet|vízhiány|csőtörés|gázszünet|hulladékszállítás','E':'útlezárás|útzár|forgalomkorlátozás|pótlóbusz|járatkimaradás','F':'tanítási szünet|óvodabezárás|iskolabezárás','G':'strandbezárás|fürdési tilalom|elmarad|erdőlátogatási tilalom','H':'veszélyjelzés|riasztás|eltűnt|evakuálás|viharjelzés'}
def uid(s):return str(uuid.uuid5(uuid.NAMESPACE_URL,'balatonbrand:monitor2:'+s))
def clean(s):return BeautifulSoup(str(s or ''),'html.parser').get_text(' ',strip=True)
def parse(kind,body,url):
 if len(body)>5_000_000:raise ValueError('SIZE_LIMIT')
 if kind in ('RSS','ATOM','CAP'):
  root=ET.fromstring(body)
  for e in root.iter():e.tag=e.tag.split('}')[-1]
  if root.tag=='alert': nodes=[root]
  elif root.tag=='rss':nodes=root.findall('./channel/item')
  elif root.tag=='feed':nodes=root.findall('entry')
  else:raise ValueError('XML_FORMAT')
  out=[]
  for n in nodes:
   info=n.find('info'); link=n.find('link'); href=(link.get('href') or link.text) if link is not None else url
   out.append(dict(id=n.findtext('identifier') or n.findtext('guid') or n.findtext('id') or href,title=n.findtext('title') or (info.findtext('headline') or info.findtext('event') if info is not None else ''),description=n.findtext('description') or n.findtext('summary') or (info.findtext('description') if info is not None else ''),url=urljoin(url,href or url),published_at=n.findtext('pubDate') or n.findtext('updated') or n.findtext('sent'),valid_from=info.findtext('effective') if info is not None else None,valid_to=info.findtext('expires') if info is not None else None,message_type=n.findtext('msgType'),references=n.findtext('references'),area=info.findtext('area/areaDesc') if info is not None else None))
  return out
 if kind=='HTML':
  soup=BeautifulSoup(body,'html.parser');return [dict(id=url,title=soup.title.get_text(strip=True) if soup.title else '',description=' '.join(x.get_text(' ',strip=True) for x in soup.select('main,article') or soup.select('body')),url=url)]
 if kind=='JSON':rows=json.loads(body)
 elif kind=='CSV':rows=list(csv.DictReader(io.StringIO(body.decode('utf-8-sig'))))
 else:raise ValueError('UNSUPPORTED_FORMAT')
 if not isinstance(rows,list):raise ValueError('SOURCE_ADAPTER_REQUIRED')
 if any(not isinstance(r,dict) or not r.get('id') or not r.get('title') for r in rows):raise ValueError('SOURCE_ADAPTER_REQUIRED')
 return [dict(r,url=urljoin(url,r.get('url') or url)) for r in rows]
def candidates(records,source,towns,run):
 out={}
 for r in records:
  text=clean(r.get('title'))+' '+clean(r.get('description'))+' '+str(r.get('area') or '')
  cats=[k for k,v in KEYS.items() if re.search(v,text,re.I)]
  if source['kind']=='CAP':cats=['H']
  matches=[t['settlement_ref_id'] for t in towns if re.search(r'(?<!\w)'+re.escape(t['settlement'])+r'(?:ban|ben|on|en|ön|i|ra|re)?(?!\w)',text,re.I)]
  if not cats or not matches:continue
  u=r['url'];p=urlsplit(u)
  if p.scheme!='https' or not p.hostname or p.username or p.password:continue
  event=uid(source['id']+'|'+str(r.get('id') or u)); revision=hashlib.sha256(json.dumps(r,sort_keys=True,ensure_ascii=False).encode()).hexdigest(); cid=uid(event+revision)
  c=dict(r,event_id=event,revision_hash=revision,source_url=u,settlement_matches=matches,category=cats[0],categories=cats,verification='NEEDS_VERIFICATION',actuality='UNKNOWN_VALIDITY',publication_status='HOLD')
  out[cid]=dict(candidate_id=cid,run_id=run,source_url=u,payload={'candidate':c,'monitor':'OFFLINE_TEST'},status='HOLD')
 return list(out.values())
def due(source,last,now):
 return source.get('automated_access_status')=='AUTOMATED_READY' and source.get('robots_status')=='ALLOWED' and source.get('terms_status')=='ALLOWED' and now-last>=max(180,int(source.get('recommended_poll_interval_minutes') or 180))*60
def main():
 p=argparse.ArgumentParser();p.add_argument('--fixtures',required=True);p.add_argument('--output',default='result');a=p.parse_args();now=datetime.now(timezone.utc).isoformat();run=str(uuid.uuid4());towns=json.loads((ROOT/'settlements.json').read_text());rows=[];logs=[]
 for s in json.loads(Path(a.fixtures).read_text()):
  try:
   records=parse(s['kind'],s['body'].encode(),s['url']); found=candidates(records,s,towns,run);rows.extend(found);logs.append(dict(id=s['id'],status='PARSED',records=len(records),candidates=len(found)))
  except Exception as e:logs.append(dict(id=s['id'],status='ERROR',error=type(e).__name__))
 rows=list({r['candidate_id']:r for r in rows}.values());report=dict(mode='OFFLINE_TEST',coverage='PARTIAL',sources=logs,candidate_count=len(rows),publication='HOLD',synthetic=True);out=Path(a.output);out.mkdir(exist_ok=True,parents=True)
 for n,d in [('report.json',report),('staging_TEST_ONLY.json',dict(alert_runs=[dict(run_id=run,mode='DELTA',started_at=now,finished_at=datetime.now(timezone.utc).isoformat(),status='DELTA_PARTIAL',details=report)],alert_candidates=rows))]: (out/n).write_text(json.dumps(d,ensure_ascii=False,indent=2))
 print(json.dumps(report,ensure_ascii=False))
if __name__=='__main__':main()
