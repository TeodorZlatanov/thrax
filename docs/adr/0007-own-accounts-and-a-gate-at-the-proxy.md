# Thrax keeps its own accounts, and the proxy checks every request

Thrax has a service of its own for who may use it, `accounts`, with its own database in the PostgreSQL that already ran. A browser proves its session with a random secret in a cookie that scripts can't read, and the database keeps only the secret's hash. Caddy asks `accounts` before it passes any request on to a service or to Yamcs, live links included. A request that isn't let through never reaches them, and one that is carries the account in a header that Caddy alone can set.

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
- Thrax asks for no email address and sends none, so a forgotten password takes a link from someone who manages accounts, or from the computer Thrax runs on.
- The first person to open a new Thrax makes the first account. That is safe on `127.0.0.1`, and has to change before Thrax is hosted, as does plain HTTP.
