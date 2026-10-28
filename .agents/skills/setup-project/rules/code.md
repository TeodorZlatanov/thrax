---
paths:
  - "**/*"
---

# Writing code

Code is read far more often than it is written, by people and agents who weren't there when it was written. Write for that reader. These rules hold in every language; the project's linters and formatters settle anything mechanical.

## Readable and explicit

- Names say what a thing is or does, in the domain's words (`GLOSSARY.md`). No abbreviations a newcomer must decode, no `data`, `info`, `manager`, `helper`, `utils` as a whole name.
- One function does one job at one level of abstraction. When a block needs a comment to say what it does, it wants to be a function with that name.
- Make behaviour visible at the call site: explicit parameters over hidden globals and ambient state, return values over mutation of arguments, named options over boolean flags.
- Types carry the contract. Prefer precise types (enums, unions, value objects) over strings and loose maps; no `any` or untyped escape hatches without a comment saying why.
- Handle the unhappy path where it happens. Fail loudly on states that shouldn't exist; never swallow an error, and never catch one you can't act on.
- Follow the patterns already in the codebase. A second way to do the same thing is a cost every future reader pays. Change a pattern everywhere in its own change, or not at all.

## Simple first

- Build what the task needs, in the shape the finished system needs. No speculative abstraction, configuration, or extension points for needs nobody has stated.
- Three similar lines beat a premature abstraction; extract once the shape has repeated and is understood.
- Delete dead code, unused parameters, and stale flags instead of leaving them for later.

## Secure by default

- Treat every input from outside the process (requests, files, environment, third-party responses, model output) as untrusted: validate its shape at the boundary, once, and work with typed values inside.
- Check authorization on the server, for every operation, against the data being touched, never only in the UI.
- Build queries, shell commands, paths, and HTML from parameters and the framework's escaping, never by string concatenation of input.
- Secrets come from the environment or a secret store. They never appear in code, logs, error messages, URLs, or test fixtures.
- Log enough to investigate an incident, and nothing that identifies a person or authenticates as one.
- Use the platform's vetted primitives for crypto, sessions, and password hashing; never write your own.

## Performant where it matters

- Know the shape of the data: no query or network call inside a loop over a collection (batch it), no unbounded list (paginate it), no full scan where an index exists.
- Keep work off the hot path: cache what is read often and changes rarely, and give every cache an owner and an invalidation rule.
- Bound everything that can grow: timeouts on every network call, limits on retries, sizes on queues and buffers.
- Measure before optimizing anything subtler; leave the measurement in a comment or the commit when it justifies unusual code.

## Built to grow

- Organise by what the code does for the product (features, domains), not by technical layer, so a change lands in one place.
- Depend on interfaces at the seams where things vary (storage, external services, the clock); keep the core free of framework and I/O details so it tests in memory.
- Make state and side effects easy to find: a module either decides or acts, and the deciding part is pure where it can be.
- Every change keeps the build, the types, the linters, and the tests green.
