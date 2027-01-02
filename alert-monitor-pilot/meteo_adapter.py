"""Offline CAP adapter. Regional matches are not settlement confirmations."""
from defusedxml import ElementTree as ET
from datetime import datetime
from monitor import uid
import hashlib,json
REGIONS={'HU21','HU22','HU23'}
def stamp(s):
 d=datetime.fromisoformat(s.replace('Z','+00:00'))
 if d.tzinfo is None: raise ValueError('TIMEZONE_REQUIRED')
 return d

def parse_cap(body,now):
 if len(body)>5_000_000: raise ValueError('SIZE_LIMIT')
 root=ET.fromstring(body)
 for e in root.iter(): e.tag=e.tag.split('}')[-1]
 if root.tag!='alert': raise ValueError('CAP_REQUIRED')
 if root.findtext('status')!='Actual' or root.findtext('scope')!='Public': return []
 sender=root.findtext('sender'); ident=root.findtext('identifier'); sent=root.findtext('sent'); typ=root.findtext('msgType')
 if not all((sender,ident,sent)) or typ not in ('Alert','Update','Cancel'): raise ValueError('CAP_METADATA')
 stamp(sent)
 refs=root.findtext('references')
 if typ in ('Update','Cancel') and not refs: raise ValueError('REFERENCES_REQUIRED')
 out=[]
 for info in root.findall('info'):
  codes={g.findtext('value') for g in info.findall('area/geocode') if 'nuts' in (g.findtext('valueName') or '').lower()}
  regions=sorted(codes & REGIONS)
  if not regions: continue
  expiry=info.findtext('expires')
  if expiry and stamp(expiry)<=now and typ!='Cancel': continue
  row=dict(event_id=uid(sender+'|'+ident),sender=sender,identifier=ident,published_at=sent,message_type=typ,references=refs,title=info.findtext('headline') or info.findtext('event'),description=info.findtext('description'),language=info.findtext('language'),severity=info.findtext('severity'),urgency=info.findtext('urgency'),certainty=info.findtext('certainty'),valid_from=info.findtext('onset') or info.findtext('effective'),valid_to=expiry,regions=regions,settlement_matches=[],category='H',verification='NEEDS_VERIFICATION',publication_status='HOLD',geography_status='REGIONAL_ONLY')
  row['revision_hash']=hashlib.sha256(json.dumps(row,sort_keys=True).encode()).hexdigest();out.append(row)
 return out
