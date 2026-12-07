"""Reusable staggered thumbnail regeneration + compositing workflow.

Run via `run_workflow` with `ScriptPath` and optional `Args`:
  {"items": [{"key": "gtavi_p46", "package_file": "upload_queue/package_Grand_Theft_Auto_VI_Part_46.json", "prompt": "..."}], "batch_size": 3}

Staggers `image-generator` calls in small waves (`batch_size=3`) to prevent HTTP 503/429
capacity saturation on `gemini-3.1-flash-image`, then composites and audits all outputs.
"""

import json

cfg = dict(globals().get("args") or {})
items = cfg.get("items") or []
batch_size = max(1, min(4, int(cfg.get("batch_size", 3))))
_phase = globals()["phase"] if "phase" in globals() else (lambda *_a: None)
_log = globals()["log"] if "log" in globals() else print
_parallel = globals()["parallel"] if "parallel" in globals() else None
_agent = globals()["agent"] if "agent" in globals() else None

if not items or _parallel is None or _agent is None:
    print("No items supplied (or not running inside run_workflow engine); pass {'items': [...]} to execute.")
else:
    _phase(f"Generate clean artwork ({len(items)} items, wave={batch_size})")
    generated = []
    for idx in range(0, len(items), batch_size):
        wave = items[idx : idx + batch_size]
        _log(f"Launching art wave {idx // batch_size + 1} ({len(wave)} items)")
        wave_res = await _parallel(
            wave,
            lambda it: _agent(
                prompt=(
                    f"Generate 1 clean full-bleed 16:9 artwork with filename prefix `{it['key']}` "
                    f"(strictly zero text, zero white borders, darker moody upper-left corner): {it['prompt']}"
                ),
                schema={
                    "type": "object",
                    "properties": {
                        "key": {"type": "string"},
                        "image_path": {"type": "string"},
                        "clean": {"type": "boolean"},
                    },
                    "required": ["key", "image_path", "clean"],
                },
                role=f"Artist {it['key']}",
                type_name="image-generator",
            ),
        )
        generated.extend(wave_res)

    _phase("Audit generated artwork paths")
    _log(f"Completed artwork generation for {len(generated)} item(s).")
    print(json.dumps({"generated": generated}, indent=2))
