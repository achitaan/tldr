"""Verify a local course ZIP includes completed Shorts and excludes connection secrets."""
import argparse
import hashlib
import json
from pathlib import Path
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = {'access_token','refresh_token','session_protected','credential_protected','verifier_protected','token_protected'}

def read_json(url):
    with urllib.request.urlopen(url,timeout=30) as response:
        return json.load(response)

def check_fields(value):
    if isinstance(value,dict):
        assert not FORBIDDEN.intersection(value), 'Connection secret field in course archive.'
        for item in value.values(): check_fields(item)
    elif isinstance(value,list):
        for item in value: check_fields(item)

if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--course',type=int,default=8)
    parser.add_argument('--jobs',type=int,nargs='+',default=[77,79,78])
    args=parser.parse_args()
    jobs=[read_json(f'http://127.0.0.1:8766/api/jobs/{value}/') for value in args.jobs]
    assert all(job['course']==args.course and job['kind']=='short_export' and job['status']=='complete' for job in jobs)
    revisions=[read_json(f"http://127.0.0.1:8766/api/short-revisions/{job['result']['short_revision_id']}/") for job in jobs]
    folder=ROOT/'artifacts/shorts-browser'
    destination=folder/f'course{args.course}-export.zip'
    with urllib.request.urlopen(f'http://127.0.0.1:8766/api/courses/{args.course}/export/',timeout=180) as response, destination.open('wb') as output:
        while block:=response.read(1024*1024): output.write(block)
    movies=[]
    with zipfile.ZipFile(destination) as archive:
        names=archive.namelist()
        assert {'shorts-state.json','structured-content.json','source-lineage.json'}<=set(names)
        assert not any(any(term in name.lower() for term in ['oauth','credentials','secret']) for name in names)
        for name in names:
            if name.endswith('.json'): check_fields(json.loads(archive.read(name)))
        state=json.loads(archive.read('shorts-state.json'))
        assert {revision['id'] for revision in revisions}<={revision['id'] for revision in state['revisions']}
        for job,revision in zip(jobs,revisions):
            name=f"shorts/{revision['short_id']}/{revision['number']}/short.mp4"
            digest=hashlib.sha256()
            with archive.open(name) as movie:
                while block:=movie.read(1024*1024): digest.update(block)
            assert digest.hexdigest()==job['result']['sha256']
            movies.append({'name':name,'sha256':digest.hexdigest()})
        assert archive.testzip() is None
    report={'zip_bytes':destination.stat().st_size,'entry_count':len(names),'short_revisions':len(state['revisions']),'movies':movies,'archive_crc':'passed','credential_entries':[],'forbidden_connection_fields':[]}
    (folder/'course-export.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))
