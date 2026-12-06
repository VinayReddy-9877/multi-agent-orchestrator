import time
from fastapi.testclient import TestClient
from orchestrator import api
from orchestrator.store import Store
from orchestrator.engine import Engine


def test_api(tmp_path,monkeypatch):
    store=Store(tmp_path/'api.db')
    monkeypatch.setattr(api,'store',store)
    monkeypatch.setattr(api,'engine',Engine(store))
    monkeypatch.setenv('ORCHESTRATOR_API_KEY','test-key')
    headers={'X-API-Key':'test-key'}
    with TestClient(api.app) as client:
        assert client.get('/').status_code==200
        assert client.get('/static/style.css').status_code == 200
        assert client.get('/static/app.js').status_code == 200
        assert client.get('/health').json()=={'status':'ok'}
        assert client.get('/runs').status_code==401
        assert client.get('/runs/not-found',headers=headers).status_code==404
        response=client.post('/runs',headers=headers,json={'goal':'Microsoft revenue 2024','approval_required':True})
        assert response.status_code==202
        path='/runs/'+response.json()['id']
        for _ in range(200):
            run=client.get(path,headers=headers).json()
            if run['status']=='awaiting_approval': break
            time.sleep(.01)
        assert run['status']=='awaiting_approval'
        assert client.post(path+'/approval?approve=true',headers=headers).status_code==202
        for _ in range(200):
            run=client.get(path,headers=headers).json()
            if run['status']=='completed': break
            time.sleep(.01)
        assert run['report']['claims'][0]['value']==245122
        assert 'task_completed' in client.get(path+'/events',headers=headers).text
        assert client.post(path+'/resume',headers=headers).status_code==409
