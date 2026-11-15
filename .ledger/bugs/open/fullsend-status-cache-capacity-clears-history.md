# Fullsend status cache clears unrelated history at capacity

Medium review finding, not repaired in thread-resolution task.
https://github.com/fullsend-ai/fullsend/pull/8913#discussion_r4437458391

At c58eb771f progressReconciler.status clears statusProgressSeen whenever
len>=1024 before writing a changed non-occurrence entry, even if its key
already exists. Fill1024 distinct hook/status keys, update one key, then
send sparse completions/unchanged notices/recovery for others: attribution
and dedup history are lost; rate-limit recovery may disappear.

Suggested next work: only enforce capacity for new identities, evict one
entry (or a deliberate bounded admission policy), preserve existing keys,
and add capacity/update/attribution/dedup/recovery regression coverage.
Do not confuse with the already-fixed task-progress cache finding.
