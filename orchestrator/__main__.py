import argparse
import asyncio
import json
from .engine import Engine
from .models import Request
from .store import Store


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('goal', nargs='?', default='Compare Microsoft and Alphabet R&D share of revenue in 2022–2024')
    parser.add_argument('--planner', choices=['rules', 'llm'], default='rules')
    parser.add_argument('--fault', choices=['none', 'timeout', 'missing', 'corrupt', 'injection', 'crash', 'conflict'], default='none')
    parser.add_argument('--resume')
    args = parser.parse_args()
    store = Store('runtime/runs.db')
    run_id = args.resume or store.create(Request(goal=args.goal, planner=args.planner, fault=args.fault))['id']
    result = asyncio.run(Engine(store).execute(run_id))
    print(json.dumps({k: result[k] for k in ('id', 'status', 'report', 'error', 'replans', 'usage')}, indent=2))


if __name__ == '__main__':
    main()
