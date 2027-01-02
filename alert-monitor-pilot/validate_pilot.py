import json,sys
from pathlib import Path
p=Path('pilot_result')
r=json.loads((p/'report.json').read_text())
s=json.loads((p/'staging_REVIEW_ONLY.json').read_text())
assert r['mode']=='LIVE_PILOT' and r['import_allowed'] is False
assert r['publication']=='HOLD' and r['coverage']=='PARTIAL'
assert len(s['alert_candidates'])==r['candidate_count']
assert all(c['status']=='HOLD' for c in s['alert_candidates'])
if not any(x['status']=='PARSED' for x in r['sources']):
    sys.exit('NO_SOURCE_PARSED: live pilot unsuccessful')
print('PARTIAL PILOT: at least one source parsed; no database import')
