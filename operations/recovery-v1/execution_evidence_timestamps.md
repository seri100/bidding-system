# Execution checkpoint evidence timestamps

The execution recorder now checks the timestamp inside the collector report as well as its file modification time. A report copied or restored during a new invocation can have a new modification time while retaining the earlier report's contents.

Road and Water use the reported collection end. D2B, KEPCO, and National Railway use the report generation time. The existing five-second tolerance applies. Missing, invalid, old, or future report timestamps preserve the evidence for review and leave it marked as stale for the current run. Freshness by itself does not change the integrity verdict.

Tested against archived report schemas in isolated state directories. Across the five collector types, the checks covered copied old evidence, current evidence, future timestamps, invalid timestamps, and a current timestamp with old file metadata. Repeated completion callbacks left all resulting state records unchanged. No collector or delivery provider ran in these tests.

When applying to a deployed recorder, preserve its current version, check that no collector is running, and replace the tested file atomically with its existing permissions. If a rollback is required, restore the backed-up recorder atomically during an idle period and preserve the existing execution-state files.

```diff
--- a/record_execution.py
+++ b/record_execution.py
@@ -64,17 +64,19 @@
             "notices": [],
         }
 
-    started = evidence_time(started_at)
-    fresh = started is not None and evidence.stat().st_mtime >= started.timestamp() - 5
     data = load(evidence)
-    if current_agency == "d2b":
-        generated = evidence_time(data.get("generated_at"))
-        finished = evidence_time(now)
-        tolerance = datetime.timedelta(seconds=5)
-        fresh = (
-            fresh and generated is not None
-            and started - tolerance <= generated <= finished + tolerance
-        )
+    timestamp_field = "end" if current_agency in {"road", "water"} else "generated_at"
+    generated_at = data.get(timestamp_field)
+    started = evidence_time(started_at)
+    generated = evidence_time(generated_at)
+    finished = evidence_time(now)
+    tolerance = datetime.timedelta(seconds=5)
+    # Copying or restoring a report can refresh mtime without refreshing its contents.
+    fresh = (
+        started is not None and generated is not None and finished is not None
+        and evidence.stat().st_mtime >= started.timestamp() - tolerance.total_seconds()
+        and started - tolerance <= generated <= finished + tolerance
+    )
     notices = []
     summary = {}
 
@@ -226,7 +228,7 @@
         "checkpoint_result": "UNVERIFIED",
         "fresh_for_execution": fresh,
         "evidence_path": str(evidence),
-        "evidence_generated_at": data.get("generated_at") or data.get("end"),
+        "evidence_generated_at": generated_at,
         "summary": summary,
         "notices": notices,
     }
```
