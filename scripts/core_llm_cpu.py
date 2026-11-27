from pathlib import Path
import argparse,json,sys
import psycopg
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.extraction.core_llm_bridge import prepare,import_run
from src.transformation.interactive_review import settings,rows
if __name__=='__main__':
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='action',required=True)
    sub.add_parser('list')
    a=sub.add_parser('prepare');a.add_argument('--solicitation',required=True);a.add_argument('--extraction-run',required=True)
    a=sub.add_parser('import');a.add_argument('--run',required=True);a.add_argument('--commit',action='store_true')
    args=p.parse_args()
    with psycopg.connect(**settings(),autocommit=True) as conn:
        if args.action=='list':
            result=rows(conn,'''SELECT d.solicitation_id,s.title,p.extraction_run_id,count(*) AS pages,
                count(*) FILTER(WHERE p.needs_review) AS originally_flagged_pages
                FROM core.page_extractions p JOIN core.documents d USING(document_id)
                JOIN core.solicitations s USING(solicitation_id)
                JOIN core.pipeline_runs r ON r.run_id=p.extraction_run_id
                WHERE p.status='ok' AND r.status='ok'
                GROUP BY d.solicitation_id,s.title,p.extraction_run_id ORDER BY p.extraction_run_id DESC''')
        elif args.action=='prepare':result=prepare(conn,ROOT,args.solicitation,args.extraction_run)
        else:result=import_run(conn,ROOT,args.run,args.commit)
    print(json.dumps(result,indent=2,default=str))
