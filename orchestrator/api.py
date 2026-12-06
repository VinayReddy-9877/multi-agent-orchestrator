import asyncio
import json
import os
import secrets
from pathlib import Path
from fastapi import FastAPI, HTTPException, Header, Depends, Request as HTTPRequest
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from .models import Request
from .store import Store
from .engine import Engine

STATIC_DIR = Path(__file__).parent / 'static'
app = FastAPI(title='Orchestrator', version='1.0')
app.mount('/static', StaticFiles(directory=STATIC_DIR), name='static')
store = Store(os.getenv('RUN_DB', 'runtime/runs.db'))
engine = Engine(store)
background = set()
submitted = set()
slots = asyncio.Semaphore(4)


def auth(x_api_key: str = Header(default='')):
    expected = os.getenv('ORCHESTRATOR_API_KEY')
    if expected and not secrets.compare_digest(x_api_key, expected):
        raise HTTPException(401, 'Invalid API key')


def get_run(run_id):
    try:
        return store.get(run_id)
    except KeyError:
        raise HTTPException(404, 'Run not found')


def launch(run_id):
    if run_id in submitted:
        return
    submitted.add(run_id)

    async def job():
        try:
            async with slots:
                await engine.execute(run_id)
        finally:
            submitted.discard(run_id)

    task = asyncio.create_task(job())
    background.add(task)
    task.add_done_callback(background.discard)


@app.get('/')
async def home():
    return FileResponse(STATIC_DIR / 'index.html')


@app.get('/health')
async def health():
    return {'status': 'ok'}


@app.post('/runs', status_code=202, dependencies=[Depends(auth)])
async def create(request: Request):
    if len(background) >= 16:
        raise HTTPException(429, 'Run queue full')
    run = store.create(request)
    launch(run['id'])
    return {'id': run['id'], 'status': run['status']}


@app.get('/runs', dependencies=[Depends(auth)])
async def history():
    return [{'id': r['id'], 'goal': r['request']['goal'], 'status': r['status']} for r in store.recent()]


@app.get('/runs/{run_id}', dependencies=[Depends(auth)])
async def status(run_id: str):
    return get_run(run_id)


@app.post('/runs/{run_id}/resume', status_code=202, dependencies=[Depends(auth)])
async def resume(run_id: str):
    run = get_run(run_id)
    if run['status'] not in ('interrupted', 'running', 'queued') or run_id in submitted or run_id in engine.active:
        raise HTTPException(409, 'Run cannot be resumed')
    if len(background) >= 16:
        raise HTTPException(429, 'Run queue full')
    run['status'] = 'queued'
    store.save(run)
    launch(run_id)
    return {'status': 'queued'}


@app.post('/runs/{run_id}/approval', status_code=202, dependencies=[Depends(auth)])
async def approval(run_id: str, approve: bool):
    run = get_run(run_id)
    if run['status'] != 'awaiting_approval':
        raise HTTPException(409, 'Run is not awaiting approval')
    if approve and len(background) >= 16:
        raise HTTPException(429, 'Run queue full')
    run.update(approved=approve, status='queued' if approve else 'rejected')
    store.save(run)
    store.event(run_id, 'approved' if approve else 'rejected')
    if approve:
        launch(run_id)
    return {'status': run['status']}


@app.get('/runs/{run_id}/events', dependencies=[Depends(auth)])
async def events(run_id: str, request: HTTPRequest, after: int = 0):
    get_run(run_id)

    async def stream():
        cursor = after
        while not await request.is_disconnected():
            for event in store.events(run_id, cursor):
                cursor = event['seq']
                yield f'id: {cursor}\ndata: {json.dumps(event)}\n\n'
            if store.get(run_id)['status'] in ('completed', 'failed', 'interrupted', 'rejected', 'awaiting_approval'):
                break
            await asyncio.sleep(0.2)
    return StreamingResponse(stream(), media_type='text/event-stream')
