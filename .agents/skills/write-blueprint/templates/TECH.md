# Technical requirements

Status: draft
Signed off by:
Last updated: <YYYY-MM-DD>

Decided once and written down, so nobody swaps tools halfway through. Changing anything here after sign-off needs a new sign-off.

## Platform

<What it is built with (language, framework, CMS or site builder) and the one-line reason for each choice. For an existing codebase, what is already there.>

## Hosting

- **Where it runs:** <provider and plan>
- **Environments:** <e.g. local, staging, production, and who can reach each>
- **Domain and email:** <who owns the domain, where DNS lives, how the product sends email>

## Systems it connects to

| System | What for | Data that flows, and which way | Whose account |
|---|---|---|---|
| <e.g. Stripe> | <take payments> | <amount and email out, payment status in> | <client's> |

## Accounts and access the build needs

- [ ] <account, key, or access the builder needs, and who provides it>

## Constraints

<Anything that limits the choices: budget, compliance (GDPR, HIPAA), devices and browsers to support, expected traffic, performance promises. Delete this section if there are none.>

## Fixed decisions

<Decisions recorded as ADRs in docs/adr/, one line each with a link. Delete this section if there are none yet.>

## Open questions

- [ ] <decision nobody has made yet>
