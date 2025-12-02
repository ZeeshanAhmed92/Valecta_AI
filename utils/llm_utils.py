"""
Async helpers that orchestrate LangChain clause analysis runs.
"""

from __future__ import annotations

import asyncio
from typing import Iterable, List

from langchain_community.callbacks import get_openai_callback
from sentry_sdk import capture_exception

from chains.audit_chain import analyze_module
from src.config import SETTINGS


async def process_clause_async(clause, text: str, llm):
    """
    Execute a single audit clause batch inside a thread so it can run in parallel.
    """

    def sync_callback_wrapper():
        with get_openai_callback() as cb:
            try:
                audit_chain = analyze_module(llm)
                result = audit_chain.run(
                    text=text,
                    control_json=clause.to_json(orient="records", indent=2),
                )
                return {
                    "result": result,
                    "tokens": cb.total_tokens,
                    "cost": cb.total_cost,
                    "controls": len(clause),
                }
            except Exception as exc:  # noqa: BLE001
                capture_exception(exc)
                raise

    return await asyncio.to_thread(sync_callback_wrapper)


async def run_all_clauses(text: str, llm, clauses: Iterable):
    """
    Fan out the controls into asynchronous tasks and gather the responses.
    """
    results: List[str] = []
    total_tokens = 0
    total_cost = 0.0

    max_parallel = max(1, SETTINGS.max_parallel_clause_tasks)
    semaphore = asyncio.Semaphore(max_parallel)

    async def bounded_process(clause):
        async with semaphore:
            return await process_clause_async(clause, text, llm)

    tasks = [asyncio.create_task(bounded_process(clause)) for clause in clauses]
    clause_results = await asyncio.gather(*tasks)

    for data in clause_results:
        results.append(data["result"])
        total_tokens += data["tokens"]
        total_cost += data["cost"]
        print(f"🔎 Clause Processed: {data['controls']} controls")
        print(f"🧠 Tokens used: {data['tokens']}")
        print(f"💵 Cost: ${data['cost']:.6f}")

    print("\n✅ All clauses processed (async).")
    print(f"🔢 Total tokens used: {total_tokens}")
    print(f"💰 Total cost: ${total_cost:.6f}")

    return results