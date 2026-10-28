# App flow

Status: draft
Signed off by:
Last updated: <YYYY-MM-DD>

The path a visitor or client takes, screen by screen. Every click has somewhere to go, and so does every failure.

## Ways in

- <how people arrive: the homepage, a login page, an invite email link, a shared link>

## Screens

### S1: <screen name> (F#)

- **Who sees it:** <users, and whether they must be logged in>
- **What is on it:** <the content and controls, in plain words>
- **Actions:**

  | When they... | What happens | Where they land |
  |---|---|---|
  | <click "Send"> | <message is saved and emailed> | <S2, with a "sent" notice> |

- **When something goes wrong:**

  | Situation | What they see | Where they land |
  |---|---|---|
  | <a required field is empty> | <the field is marked, with what to fix> | <stays on S1> |
  | <not logged in> | | <login, then back here> |
  | <not allowed to see this> | | |
  | <nothing to show yet> | | |
  | <the server fails> | | |

## Journeys

One line per main goal, as a path through the screens:

1. <Client pays an invoice>: S1 → S4 → S5

## Dead-end check

- [ ] Every screen has a way forward or back.
- [ ] Every form has a landing for success and for each failure.
- [ ] Every feature in the PRD appears on at least one screen.

## Open questions

- [ ] <decision nobody has made yet>
