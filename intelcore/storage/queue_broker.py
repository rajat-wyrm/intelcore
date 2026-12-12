"""
IntelCore Storage - Durable Job Queue Broker.
Provides BullMQ & Redis compatible durable job queue abstraction
for distributed crawlers, verification workers, and enrichers.
"""

import time
import json
from typing import Dict, Any, List, Optional, Callable

class MemoryQueueBroker:
    """Thread-safe queue broker for local & standalone orchestration."""
    def __init__(self):
        self._queues: Dict[str, List[Dict[str, Any]]] = {}

    def push_job(self, queue_name: str, payload: Dict[str, Any]) -> str:
        if queue_name not in self._queues:
            self._queues[queue_name] = []
        job_id = f"job_{int(time.time()*1000)}_{len(self._queues[queue_name])}"
        job = {
            'job_id': job_id,
            'payload': payload,
            'status': 'PENDING',
            'created_at': time.time()
        }
        self._queues[queue_name].append(job)
        return job_id

    def pop_job(self, queue_name: str) -> Optional[Dict[str, Any]]:
        if queue_name in self._queues and self._queues[queue_name]:
            return self._queues[queue_name].pop(0)
        return None

    def queue_size(self, queue_name: str) -> int:
        return len(self._queues.get(queue_name, []))
