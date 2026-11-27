from pathlib import Path
import sys,argparse,json
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.ingestion.upload_packet import run
from src.transformation.interactive_review import settings
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('request');a=p.parse_args()
    print('UPLOAD_RESULT_JSON='+json.dumps(run(ROOT,a.request,settings())))
