#!/usr/bin/env python3
"""
Silent Archive Atomic Pipeline State Machine
=============================================
Provides transaction-safe atomic tracking across all processing stages:
INGESTED -> VISION_EXTRACTED -> THUMBNAILS_CRITIQUED -> GATEKEEPER_PASSED
-> UPLOADED -> SCHEDULED -> PINNED_ACTIVE -> RETAINED_SAFE

Enables instant crash-recovery and prevents duplicate processing.
"""

import os
import sys
import json
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(BASE_DIR, "pipeline_state.json")

VALID_STAGES = [
    "INGESTED",
    "VISION_EXTRACTED",
    "THUMBNAILS_CRITIQUED",
    "GATEKEEPER_PASSED",
    "UPLOADED",
    "SCHEDULED",
    "PINNED_ACTIVE",
    "RETAINED_SAFE"
]

class PipelineStateMachine:
    def __init__(self, state_file=None):
        self.state_file = state_file or STATE_FILE
        self.data = self._load()

    def _load(self):
        if os.path.exists(self.state_file):
            try:
                with open(self.state_file, "r") as f:
                    return json.load(f)
            except Exception:
                pass
        return {"active_jobs": {}, "completed_jobs": {}}

    def _save(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.state_file)), exist_ok=True)
        tmp_p = f"{self.state_file}.tmp.{os.getpid()}"
        with open(tmp_p, "w") as f:
            json.dump(self.data, f, separators=(",", ":"))
        os.replace(tmp_p, self.state_file)

    def _job_key(self, game_title, part_num):
        return f"{game_title}_Part_{part_num}".replace(" ", "_")

    def get_stage(self, game_title, part_num):
        key = self._job_key(game_title, part_num)
        return self.data["active_jobs"].get(key, {}).get("stage", "UNTRACKED")

    def transition(self, game_title, part_num, new_stage, metadata=None):
        if new_stage not in VALID_STAGES:
            raise ValueError(f"Invalid stage: {new_stage}")

        key = self._job_key(game_title, part_num)
        job = self.data["active_jobs"].setdefault(key, {
            "game_title": game_title,
            "part_num": part_num,
            "history": []
        })

        old_stage = job.get("stage", "NONE")
        if old_stage == new_stage:
            meta_changed = False
            if metadata:
                for k in ["video_id", "youtube_video_id", "thumbnail_path", "scheduled_iso", "playlist_id"]:
                    if k in metadata and job.get(k) != metadata[k]:
                        job[k] = metadata[k]
                        meta_changed = True
            if meta_changed:
                job["updated_at"] = datetime.now(timezone.utc).isoformat()
                self._save()
            return new_stage

        job["stage"] = new_stage
        job["updated_at"] = datetime.now(timezone.utc).isoformat()
        job.setdefault("history", []).append({
            "from": old_stage,
            "to": new_stage,
            "timestamp": datetime.now(timezone.utc).isoformat()
        })
        if len(job["history"]) > 30:
            job["history"] = job["history"][-30:]

        if metadata:
            for k in ["video_id", "youtube_video_id", "thumbnail_path", "scheduled_iso", "playlist_id"]:
                if k in metadata:
                    job[k] = metadata[k]

        if new_stage == "RETAINED_SAFE":
            self.data["completed_jobs"][key] = job
            del self.data["active_jobs"][key]

        self._save()
        print(f"🔄 [STATE TRANSITION] {key}: {old_stage} ➔ {new_stage}")
        return new_stage


def compact_state_file(state_file=None) -> dict:
    """Strips self-transitions (`from == to`) and caps per-job history to the last 30 entries."""
    target = state_file or STATE_FILE
    before_bytes = os.path.getsize(target) if os.path.exists(target) else 0
    sm = PipelineStateMachine(state_file=target)
    removed_self = 0
    trimmed = 0
    for sec in ("active_jobs", "completed_jobs"):
        jobs = sm.data.get(sec) or {}
        if not isinstance(jobs, dict):
            continue
        for job in jobs.values():
            if not isinstance(job, dict):
                continue
            hist = job.get("history")
            if isinstance(hist, list):
                cleaned = [
                    h for h in hist
                    if not (isinstance(h, dict) and h.get("from") and h.get("from") == h.get("to"))
                ]
                removed_self += max(0, len(hist) - len(cleaned))
                if len(cleaned) > 30:
                    trimmed += len(cleaned) - 30
                    cleaned = cleaned[-30:]
                job["history"] = cleaned
    sm._save()
    after_bytes = os.path.getsize(target) if os.path.exists(target) else 0
    return {
        "before_bytes": before_bytes,
        "after_bytes": after_bytes,
        "removed_self_transitions": removed_self,
        "trimmed_entries": trimmed,
    }

    def can_skip(self, game_title, part_num, stage_to_check):
        current = self.get_stage(game_title, part_num)
        if current == "UNTRACKED":
            return False
        try:
            curr_idx = VALID_STAGES.index(current)
            target_idx = VALID_STAGES.index(stage_to_check)
            return curr_idx >= target_idx
        except ValueError:
            return False

if __name__ == "__main__":
    sm = PipelineStateMachine()
    print(f"Pipeline State Machine loaded. Active jobs: {len(sm.data['active_jobs'])}, Completed: {len(sm.data['completed_jobs'])}")
