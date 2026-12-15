---
# hot-path-shared-state-trigger: sends the agent to rule://hot-path-shared-state
# when an edit/write adds concurrency or hot-path code.
# An omp TTSR rule: matched against the lines an edit/write ADDS (hashline `+`
# bodies, write `content`; deletions are not in the snapshot), it interrupts
# the tool call before the file changes, so the guidance lands before the code.
# Extensions are spelled [Pp][Yy]: omp matches scopes with Bun.Glob, which is
# case-sensitive, while omp's servers take A.PY as Python.
#   condition: lock, atomic, thread, channel, worker and parallel-loop names of
#     Rust, C++, Go, Python, JS/TS and Fortran (`!$omp`, `do concurrent`), plus
#     `#[bench]` and `#[inline(always)]`. Identifiers are matched whole and
#     case-sensitively, so `mutable_thing` or a `.md` file never fires.
#   repeatMode after-gap: re-arms after `ttsr.repeatGap` turns (default 10), so
#     the rule returns after compaction drops what the agent read; `once` would
#     stay silent for the rest of the session.
# Measured: `omp ttsr scan -r <this file> ~/dot-files` matched 51 of 304 scanned
# code files (4 vendored Obsidian bundles, the rest ksession-rs threads/perf
# code and the threaded helix server wrappers). A scan reads whole files; a
# live edit is matched on its added lines only.
# Test: omp ttsr test --rule <this file> --source tool --tool edit --path a.rs 'let m = Arc::new(Mutex::new(0));'
description: Send the agent to rule://hot-path-shared-state when an edit adds concurrency or hot-path code
scope: 'tool:edit(*.{[Rr][Ss],[Cc],[Cc][Cc],[Cc][Pp][Pp],[Cc][Xx][Xx],[Hh],[Hh][Hh],[Hh][Pp][Pp],[Hh][Xx][Xx],[Gg][Oo],[Pp][Yy],[Pp][Yy][Ii],[Tt][Ss],[Tt][Ss][Xx],[Mm][Tt][Ss],[Cc][Tt][Ss],[Jj][Ss],[Jj][Ss][Xx],[Mm][Jj][Ss],[Cc][Jj][Ss],[Ff]90,[Ff]95,[Ff]03,[Ff]08,[Ff]18,[Zz][Ii][Gg]}), tool:write(*.{[Rr][Ss],[Cc],[Cc][Cc],[Cc][Pp][Pp],[Cc][Xx][Xx],[Hh],[Hh][Hh],[Hh][Pp][Pp],[Hh][Xx][Xx],[Gg][Oo],[Pp][Yy],[Pp][Yy][Ii],[Tt][Ss],[Tt][Ss][Xx],[Mm][Tt][Ss],[Cc][Tt][Ss],[Jj][Ss],[Jj][Ss][Xx],[Mm][Jj][Ss],[Cc][Jj][Ss],[Ff]90,[Ff]95,[Ff]03,[Ff]08,[Ff]18,[Zz][Ii][Gg]})'
condition:
  - '(?:\b(?:Mutex|RwLock|Condvar|Arc<|Atomic[A-Z]\w*|mpsc::|crossbeam|rayon::|tokio::sync|std::(?:mutex|shared_mutex|atomic|thread|jthread|condition_variable)|SharedArrayBuffer|Atomics\.|new Worker\(|threading\.|asyncio\.(?:Lock|Queue|Semaphore)|multiprocessing|concurrent\.futures|sync\.(?:Mutex|RWMutex|WaitGroup|Pool)|do concurrent)|!\$omp|#\[(?:bench|inline\(always\))\])'
interruptMode: tool-only
repeatMode: after-gap
---
This edit adds shared-state or hot-path code. Read `rule://hot-path-shared-state` now, then redo this edit so it follows those principles (data layout, hot-path work, ownership of shared state, bounded queues, measured optimisation).

If the code is neither on a hot path nor shared between threads or components (a one-off script that happens to take a lock), write the plain form and say so in one line.
