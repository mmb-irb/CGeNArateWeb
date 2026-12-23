#!/usr/bin/env python3
"""Stop a job of the queue, from inside a website's container.

Only the queue manager can control Docker: this script marks the job as stopped in Redis, and the manager then ends its
container (queue_manager/manager.py, check_active_jobs). It waits until that is done, so that the job no longer writes
in its folder when the website goes on. A job that is still waiting is taken out of its queue.

Prints one line of JSON: job_id, success, message, job_info, actions_taken."""
import argparse
import json
import os
import sys
import time
from datetime import datetime

import redis

redis_host = os.environ.get('REDIS_HOST', 'shared_redis')

# The manager looks at its jobs every second, but it can be busy for up to 30 s ending one over its time limit
WAIT_SECONDS = 40

r = redis.Redis(host=redis_host, decode_responses=True)


def get_job_info(job_id):
    keys = ["queue", "worker", "command", "container", "status", "started_at"]
    values = r.mget([f"job:{job_id}:{key}" for key in keys])
    return {key: value for key, value in zip(keys, values) if value is not None}


def stop_job(job_id, queue):
    """Mark the job as stopped and wait for its end. Returns what happened, for the message."""
    r.set(f"job:{job_id}:stopped_by", "stop-job.py")
    r.set(f"job:{job_id}:status", "stopped")

    if queue and r.lrem(queue, 0, job_id):
        r.set(f"job:{job_id}:finished_at", datetime.now().isoformat())
        return "stopped before it started"

    end = time.time() + WAIT_SECONDS
    while time.time() < end:
        # The manager sets finished_at when the container is gone, or another status if the job never got to run
        if r.exists(f"job:{job_id}:finished_at") or r.get(f"job:{job_id}:status") != "stopped":
            return "stopped"
        time.sleep(0.2)

    # The manager is not running: it will end the container when it starts again
    r.set(f"job:{job_id}:finished_at", datetime.now().isoformat(), nx=True)
    return "marked as stopped, but the queue manager has not confirmed it yet"


def main():
    parser = argparse.ArgumentParser(description='Stop a job of the queue')
    parser.add_argument('job_id', help='Job ID to stop')
    parser.add_argument('--force', action='store_true', help='Stop it even if it appears to be already finished')
    args = parser.parse_args()

    result = {"job_id": args.job_id, "success": False, "message": "", "job_info": None, "actions_taken": []}

    try:
        if not r.sismember("all_jobs", args.job_id):
            result["message"] = f"Job {args.job_id} not found"
        else:
            info = result["job_info"] = get_job_info(args.job_id)
            status = info.get("status", "unknown")
            if status in ["done", "failed", "stopped"] and not args.force:
                result["message"] = f"Job {args.job_id} is already {status}. Use --force to stop anyway."
                print(json.dumps(result))
                sys.exit(0)
            result["message"] = f"Job {args.job_id} {stop_job(args.job_id, info.get('queue'))}"
            result["success"] = True
            result["actions_taken"] = ["queue_manager_stop", "status_updated"]
    except redis.RedisError as e:
        result["message"] = f"Could not use Redis at {redis_host}: {e}"

    print(json.dumps(result))
    sys.exit(0 if result["success"] else 1)


if __name__ == '__main__':
    main()
