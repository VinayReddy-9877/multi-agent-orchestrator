import asyncio
import time

from .agents import Agents
from .financials import FinancialTool
from .models import Graph, Request, Scope
from .planner import build_graph, plan_scope


class Interrupted(Exception):
    pass


class Engine:
    def __init__(self, store, tool=None, timeout=1.0, retries=2):
        self.store = store
        self.tool = tool or FinancialTool()
        self.agents = Agents(self.tool, store)
        self.timeout = timeout
        self.retries = retries
        self.active = set()

    async def execute(self, run_id):
        if run_id in self.active:
            return self.store.get(run_id)
        self.active.add(run_id)
        try:
            return await self._execute(run_id)
        finally:
            self.active.remove(run_id)

    async def _execute(self, run_id):
        run = self.store.get(run_id)
        if run['status'] in ('completed', 'failed', 'rejected'):
            return run

        request = Request.model_validate(run['request'])
        run['status'] = 'running'
        self.store.save(run)
        try:
            if run['scope'] is None:
                scope, usage = await plan_scope(request)
                run.update(scope=scope.model_dump(), graph=build_graph(scope).model_dump(), usage=usage)
                self.store.save(run)
                self.store.event(run_id, 'planned', usage=usage)

            scope = Scope.model_validate(run['scope'])
            graph = Graph.model_validate(run['graph'])
            await self._schedule(run, request, scope, graph)
        except Interrupted:
            run['status'] = 'interrupted'
        except Exception as exc:
            run['status'] = 'failed'
            if isinstance(exc, (ValueError, KeyError, RuntimeError)):
                run['error'] = str(exc)[:300]
            else:
                run['error'] = type(exc).__name__

        self.store.save(run)
        self.store.event(run_id, run['status'])
        return run

    async def _schedule(self, run, request, scope, graph):
        while True:
            self._repair_report(run)
            pending = [task for task in graph.tasks if task.id not in run['outputs']]
            if not pending:
                run['report'] = run['outputs']['write']
                run['status'] = 'completed'
                return

            ready = [task for task in pending if set(task.deps) <= run['outputs'].keys()]
            if not ready:
                raise RuntimeError('No runnable tasks')
            if request.approval_required and not run['approved'] and ready[0].agent == 'writer':
                run['status'] = 'awaiting_approval'
                self.store.event(run['id'], 'approval_required')
                return

            if not request.parallel:
                ready = ready[:1]
            await self._run_batch(run, request, scope, ready)

    async def _run_batch(self, run, request, scope, tasks):
        jobs = []
        for task in tasks:
            fault = self._take_fault(run, request, task)
            jobs.append(self._run_task(run['id'], task, scope, dict(run['outputs']), fault))
        self.store.save(run)

        # Save successful siblings even if another task fails.
        results = await asyncio.gather(*jobs, return_exceptions=True)
        failure = None
        for task, result in zip(tasks, results):
            if isinstance(result, BaseException):
                failure = result
                continue
            output, attempts = result
            run['attempts'][task.id] = run['attempts'].get(task.id, 0) + attempts
            run['outputs'][task.id] = output
            self.store.save(run)
        if failure:
            raise failure

    @staticmethod
    def _take_fault(run, request, task):
        target = 'writer' if request.fault == 'corrupt' else 'researcher'
        if request.fault != 'none' and task.agent == target and not run['faults_used']:
            run['faults_used'].append(request.fault)
            return request.fault
        return 'none'

    def _repair_report(self, run):
        verification = run['outputs'].get('verify')
        if not verification or verification['passed']:
            return
        if run['replans'] >= 1:
            raise ValueError('Verification failed after repair')

        run['replans'] += 1
        del run['outputs']['write']
        del run['outputs']['verify']
        self.store.event(run['id'], 'replanned', reason=verification['errors'],
                         strategy='regenerate report from validated analysis')
        self.store.save(run)

    async def _run_task(self, run_id, task, scope, outputs, fault):
        for attempt in range(1, self.retries + 2):
            start = time.perf_counter()
            self.store.event(run_id, 'task_started', task=task.id,
                             agent=task.agent, attempt=attempt)
            try:
                active_fault = fault if attempt == 1 else 'none'
                output = await asyncio.wait_for(
                    self._dispatch(run_id, task, scope, outputs, active_fault),
                    timeout=self.timeout,
                )
                elapsed_ms = round((time.perf_counter() - start) * 1000, 3)
                self.store.event(run_id, 'task_completed', task=task.id,
                                 agent=task.agent, attempt=attempt, elapsed_ms=elapsed_ms)
                return output, attempt
            except Interrupted:
                self.store.event(run_id, 'interrupted_node', task=task.id)
                raise
            except (asyncio.TimeoutError, OSError) as exc:
                event = 'retry' if attempt <= self.retries else 'task_failed'
                self.store.event(run_id, event, task=task.id, error=type(exc).__name__)
                if attempt > self.retries:
                    raise
                await asyncio.sleep(0.01 * attempt)
            except Exception as exc:
                self.store.event(run_id, 'task_failed', task=task.id, error=type(exc).__name__)
                raise

    async def _dispatch(self, run_id, task, scope, outputs, fault):
        if fault == 'timeout':
            await asyncio.sleep(self.timeout + 0.1)
        if fault == 'crash':
            raise Interrupted()
        if task.agent == 'researcher':
            return await self.agents.research(run_id, task, scope, fault)
        if task.agent == 'analyst':
            return self.agents.analyze(task, scope, outputs)
        if task.agent == 'writer':
            return self.agents.write(task, outputs, fault)
        return self.agents.verify(scope, outputs)
