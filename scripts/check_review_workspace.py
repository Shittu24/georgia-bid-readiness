"""Check existing warehouse prerequisites and export live review counts."""
from pathlib import Path
from datetime import datetime,timezone
import argparse,json,sys
import psycopg
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.transformation import interactive_review as service

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--backup',action='store_true');args=ap.parse_args()
    with psycopg.connect(**service.settings(),autocommit=True) as conn:
        with conn.transaction():
            conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            for name in ['reporting.requirement_review_queue','reporting.split_parent_resolution','reporting.current_requirement_assertions','reporting.amendment_relation_status']:
                if conn.execute('SELECT to_regclass(%s)',(name,)).fetchone()[0] is None:raise ValueError(f'Missing schema object: {name}')
            report=[]
            for s in service.rows(conn,'SELECT solicitation_id,title FROM core.solicitations ORDER BY solicitation_id'):
                q=service.queue(conn,s['solicitation_id']);items=service.checklist(conn,s['solicitation_id'])
                report.append(dict(**s,candidates=len(q),reviewed_checklist_source_items=len(items),
                    split_items=sum(x['source_type']=='split_review' for x in items),
                    unresolved=sum(x['review_status']=='unreviewed' or (x['review_status']=='needs_followup' and not x['resolved_by_split']) for x in q)))
    result=dict(status='ready',database_changes=False,solicitations=report)
    if args.backup:
        from de_backup import database_backup
        result['backup']=database_backup(ROOT.parent/(ROOT.name+'-backups')/'review_workspace',verify=True)
    out=ROOT/'reports/review_workspace';out.mkdir(parents=True,exist_ok=True)
    dest=out/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    dest.write_text(json.dumps(result,indent=2,default=str),encoding='utf-8')
    print(json.dumps(result,indent=2,default=str));print('Report:',dest)
if __name__=='__main__':main()
