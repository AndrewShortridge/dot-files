---
# system-boundaries: on-demand rule (layer 6). A rulebook rule: the model sees
# its name and description every turn and reads the body through
# rule://system-boundaries when the work matches. Moved out of RULES.md: these
# apply only to libraries, plugin hosts, generated CLIs and multi-transport stores.
description: Boundary principles for a library's public API, a plugin or extension host, a CLI generated from one definition, or a store or protocol served over several transports. Read before designing one.
---
- What the core requires of its host is a direct call, so a missing one fails the build or the static check; what is optional goes through one message type whose handler answers "handled" or not. Charge a slow feature only to those who switch it on.
- One store per concern, with where it runs (local, remote) a variant inside it and one API outside; one typed message protocol and one handler registry for every transport.
- A library's public interface is a thin shell over the same core the application uses: opaque handles, memory management supplied by the caller, result codes, no required dependency. It changes only by adding; records carry their size or version and the zero value means default; a test or the build checks that it matches the internal types.
- One typed definition is the source of truth, and the command-line interface, help, documentation and completions are generated from it.
- Untrusted extensions run isolated on their own task, are called through a queue and made to yield on a timer; an old interface version is a thin adapter onto the newest.
