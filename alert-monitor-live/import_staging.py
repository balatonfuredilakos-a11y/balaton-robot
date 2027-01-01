import json,os,argparse
from pathlib import Path
from urllib.parse import urlsplit
from getpass import getpass
import psycopg2
from psycopg2.extras import Json
if os.getenv('GITHUB_ACTIONS') == 'true' and not all(os.getenv(k) for k in ('ALERT_DB_URI','ALERT_DB_PASSWORD')):
 raise SystemExit('Missing database secrets')
p=argparse.ArgumentParser();p.add_argument('file');a=p.parse_args();d=json.loads(Path(a.file).read_text());uri=os.getenv('ALERT_DB_URI') or getpass('Session pooler URI: ');u=urlsplit(uri.replace('[YOUR-PASSWORD]','placeholder').replace('[YOUR-DATABASE-PASSWORD]','placeholder'));assert u.username=='postgres.ycjlrsitciksxcmxvztf' and u.hostname.endswith('.pooler.supabase.com') and u.port==5432,'Wrong project or connection type';pw=os.getenv('ALERT_DB_PASSWORD') or getpass('Database password: ')
with psycopg2.connect(host=u.hostname,port=u.port,user=u.username,password=pw,dbname='postgres',sslmode='require',connect_timeout=15) as conn:
 with conn.cursor() as c:
  for r in d['alert_runs']:
   c.execute('INSERT INTO alert_intelligence.alert_runs(run_id,mode,started_at,finished_at,status,details) VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING',(r['run_id'],r['mode'],r['started_at'],r['finished_at'],r['status'],Json(r['details'])))
  added=0
  for r in d['alert_candidates']:
   c.execute("INSERT INTO alert_intelligence.alert_candidates(candidate_id,run_id,source_url,payload,status) VALUES (%s,%s,%s,%s,'HOLD') ON CONFLICT DO NOTHING",(r['candidate_id'],r['run_id'],r['source_url'],Json(r['payload'])));added+=c.rowcount
print('SIKERES IMPORT; uj jeloltek:',added)
