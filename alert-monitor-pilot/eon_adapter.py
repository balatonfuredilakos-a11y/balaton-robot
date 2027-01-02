"""Archived provider response adapter. No live access or production import."""
import json,uuid,hashlib,unicodedata,argparse,zipfile
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from monitor import uid
BASE='https://www.eon.hu/content/dam/eon/eon-hungary/external-app-data/outages/'
def norm(s):return unicodedata.normalize('NFC',str(s or '')).strip().casefold()
def adapt(data,towns,filename,run):
 index={(norm(t['settlement']),str(t['postal_code'])):t['settlement_ref_id'] for t in towns}; rows=[]
 names={}
 for t in towns:names.setdefault(norm(t['settlement']),[]).append(t['settlement_ref_id'])
 for r in data['outages']:
  addresses=[a for a in r.get('addressRanges',[]) if (norm(a.get('city')),str(a.get('zipCode'))) in index]
  matches=sorted({index[(norm(a['city']),str(a['zipCode']))] for a in addresses})
  if filename=='unexpectedoutage.json':
   possible=names.get(norm(r.get('city')),[])
   matches=possible if len(possible)==1 else []
  if not matches:continue
  event=uid('EON|'+filename+'|'+str(r['id'])); intervals=r.get('intervals',[])
  c=dict(event_id=event,title='E.ON – szolgáltatáskiesés',category='D',settlement_matches=matches,addresses=addresses,intervals=intervals,provider_status=r.get('status'),source_url=BASE+filename,verification='NEEDS_VERIFICATION',actuality='ARCHIVED_REPLAY',publication_status='HOLD',provider_event_id=r['id'], location_match='CITY_ONLY_REVIEW' if filename=='unexpectedoutage.json' else 'CITY_POSTCODE', provider_start=r.get('from'))
  rev=hashlib.sha256(json.dumps(c,sort_keys=True,ensure_ascii=False).encode()).hexdigest();c['revision_hash']=rev
  rows.append(dict(candidate_id=uid(event+rev),run_id=run,source_url=c['source_url'],payload={'candidate':c,'monitor':'ARCHIVED_REPLAY_TEST_ONLY'},status='HOLD'))
 return rows
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('archive');a=p.parse_args(); towns=json.loads(Path(__file__).with_name('settlements.json').read_text());run=str(uuid.uuid4());rows=[];logs=[]
 with zipfile.ZipFile(a.archive) as z:
  for n in ('poweroutage.json','gasoutage.json','unexpectedoutage.json'):
   d=json.loads(z.read('raw/'+n));r=adapt(d,towns,n,run);rows.extend(r);logs.append(dict(file=n,raw=len(d['outages']),matched=len(r)))
 assert len({r['candidate_id'] for r in rows})==len(rows)
 assert all(r['status']=='HOLD' for r in rows)
 report=dict(mode='ARCHIVED_REPLAY_TEST_ONLY',sources=logs,candidates=len(rows),settlements=len({t for r in rows for t in r['payload']['candidate']['settlement_matches']}),live=False,import_allowed=False)
 Path('replay_report.json').write_text(json.dumps(report,indent=2)); print(json.dumps(report,indent=2))
