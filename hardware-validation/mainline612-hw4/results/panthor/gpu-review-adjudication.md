DeepSeek fresh source ~/deepseek.sh read-only review finished 2026-10-28 23:00.
F1 confirmed duplicate queue_resume_timeout (idempotent but unintended): removed before boot; Image rebuilt.
F2 requires context: panthor_sched_pre_reset -> panthor_sched_suspend -> cs_slot_reset_locked suspends all bound queues before queue_stop; included 6f53bcb4 additionally resets slots on failed termination. Thus queue_stop begins with suspended timeout. No extra speculative state rewrite added.
F3: queue_check_job_completion calls queue_suspend_timeout_locked only after in_flight_jobs becomes empty; helper then finds job=NULL, so it does not inspect group fields on that unlocked completion path. The nonempty-job call comes from cs_slot_reset_locked under sched->lock, as upstream.
F4: mod_delayed_work/cancel_delayed_work are non-sleeping and protected by fence lock as upstream; moving them out would reintroduce timer races.
F5: disable_delayed_work_sync waits for running callback and prevents requeue before queue/syncobjs free; WARN does not skip synchronization.
F6: drm_sched_fini cancels work_tdr before scheduler memory free; reset path calls drm_sched_stop.
F7: index reuse matches independent upstream patch and later loop reinitializes it.
Review conclusion claiming no RGA implies no Panthor in-flight jobs is incorrect: baseline submitted thousands of Vulkan/OpenCL GPU jobs; only RGA was idle. Root cause remains empirical A/B question. Actual JOB_TIMEOUT_MS remains 5000.

Additional primary-source audit found upstream 657803cbcafde8caf11d207b042384577a3d5f17: completion can legitimately re-enable a timer after group termination. Follow upstream by dropping only the false WARN assertion, retaining unconditional disable_delayed_work_sync. This is included in final Image #12; #11 three-fix results retained separately.
