from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from concurrent.futures import ThreadPoolExecutor
from engine import run, validate, ROOT
from pathlib import Path
import uuid
import json

app = FastAPI()
pool = ThreadPoolExecutor(max_workers=2)


class Job(BaseModel):
    url: str
    max_pages: int = Field(100, ge=1, le=500)


@app.post('/jobs')
def create(j: Job):
    try:
        validate(j.url)
    except Exception as e:
        raise HTTPException(400, str(e))

    id = str(uuid.uuid4())
    folder = ROOT / id
    folder.mkdir(parents=True)

    (folder / 'status.json').write_text(
        json.dumps({
            'status': 'queued',
            'pages': 0,
            'products': [],
            'errors': []
        })
    )

    pool.submit(run, id, j.url, j.max_pages)

    return {'id': id}


@app.get('/jobs/{job_id}')
def get_job(job_id: str):
    folder = ROOT / job_id
    status_file = folder / 'status.json'

    if not folder.is_dir() or not status_file.is_file():
        raise HTTPException(
            status_code=404,
            detail='Job not found'
        )

    try:
        data = json.loads(status_file.read_text())
    except (json.JSONDecodeError, OSError):
        raise HTTPException(
            status_code=500,
            detail='Unable to read job status'
        )

    return {
        'id': job_id,
        **data
    }
