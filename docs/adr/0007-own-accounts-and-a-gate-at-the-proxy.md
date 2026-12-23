# Thrax keeps its own accounts, and the proxy checks every request

Thrax has a service of its own for who may use it, `accounts`, with its own database in the PostgreSQL that already ran. A browser proves its session with a random secret in a cookie that scripts can't read, and the database keeps only the secret's hash. Caddy asks `accounts` before it passes any request on to a service or to Yamcs, live links included. A request that isn't let through never reaches them, and one that is carries the account in a header that Caddy alone can set.

The same question settles what each person may do. `accounts` holds one table that gives every change to one role, Operator or Instructor, and refuses what it doesn't list. An address written so that the proxy and a service could read it differently is refused too. Yamcs may only be read from a browser: the Operator's Commands and alarm changes go through `ops`.

No service checks a session itself. They are reachable only through Caddy or from inside the Docker network, where they go on talking to each other as before.

## Considered Options

- **OpenID Connect with an identity server, such as Keycloak:** the usual answer for an organisation, and what a hosted Thrax may want. For a few people on one computer it is one more server to run, back up and keep patched. It can still be added as another way to start the same session, with roles staying in Thrax.
- **A check in every service:** seven copies of one rule, and a new endpoint is open until someone remembers it. At the proxy, a new address is closed until it is named.
- **Yamcs's own login:** it can take a name from a trusted proxy, but only for its API and not for its web interface.
- **A signed token (JWT) instead of a stored session:** no lookup for each request, but it can't be taken back before it runs out. The lookup costs about 1 ms.

## Consequences

- When `accounts` is down nobody gets in. The spacecraft fly on, and Automatic Passes are still sent.
- The proxy sees a live link only as it opens. Caddy closes each one after an hour, so an ended session can listen for that long at most.
- Caddy's address is the only way in. A port published from any service, or from Yamcs, would go round the check.
- With `ops` down nobody can send a Command, which until then the browser sent to Yamcs itself. In return no Command goes up without Thrax's confirmation, and each can be recorded with who sent it.
- Yamcs's web interface lists a few things by POST. Those are allowed by name, so a new version of Yamcs may need the list looked at.
- An Account manager lets others in with an invitation, a link that works once. Nobody changes their own access, so one Account manager is always left. An erased account keeps only its id, so records stay whole.
- A record keeps the account and the role it was made with, never the name. A changed name changes on every record, and an erased account's say "Former user". Yamcs has no accounts, so a Command's origin carries who queued it, and `ops` keeps who released or removed one, or acknowledged or shelved an alarm.
- Thrax asks for no email address and sends none, so a forgotten password takes a link from someone who manages accounts, or from the computer Thrax runs on.
- The first person to open a new Thrax makes the first account. That is safe on `127.0.0.1`, and has to change before Thrax is hosted, as does plain HTTP.
