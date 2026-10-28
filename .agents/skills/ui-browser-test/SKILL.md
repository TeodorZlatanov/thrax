---
name: ui-browser-test
description: Test the running app in real browsers through the project's two Playwright MCP servers (playwright and playwright-b), case by case, with a screenshot and a pass or fail per case and a results file. Use after building a task that changes the UI, when the user asks to test in the browser, click through, verify a change in the running app, check the console, or test two users at once, or when a UI bug needs reproducing. Needs docs/agents/browser-testing.md; without it, use ui-screenshots for captures, or offer to set the browsers up with /setup-project.
---

# Browser testing

Two Playwright MCP servers in Docker each drive their own headless Chromium against the dev app. You test through their `browser_*` tools; the user sees the screenshots and the results file.

Read `docs/agents/browser-testing.md` first: the app URL from inside the browsers, how logging in works, test users, and what a test may change. It overrides anything general below. No such file means the browsers aren't set up here: say so, and offer `/setup-project` (its browser testing section) instead of improvising.

## 0. Check the browsers are up

Look for the `playwright` and `playwright-b` tools. If they are missing, or a call fails to connect, ask the user to run `.docker/browsers/browsers.sh up` and then reconnect (`/mcp` in Claude Code, or a new session). Check the app itself is running (`docs/agents/commands.md` has the command); don't start long-running services without asking.

## 1. Plan the cases

Before opening a browser, read what changed (the task, the spec, the diff) and write the list of cases. Each gets a kebab-case name that says what it checks: `invite-form-rejects-bad-email`, `member-sees-shared-note`. Cover:

- the happy path, end to end;
- the guard rails: validation messages, refusals, controls only some roles see;
- the screen states the change touches (empty, loading, error, partial, no permission; `docs/blueprint/app-flow.md` lists them per screen);
- the entry points that lead into the feature;
- two users, when the feature shares, grants, or syncs anything between people.

## 2. Run each case

1. `browser_resize` once per browser per session (1440 by 900 desktop, 390 by 844 phone, or what the docs file says), so screenshots compare.
2. `browser_navigate` to the page under test.
3. `browser_snapshot` to read the page and find targets. Decide what to click from the snapshot, not from a screenshot.
4. Act: `browser_click`, `browser_type`, `browser_fill_form`, `browser_select_option`, `browser_press_key`. Wait for things that animate in or load with `browser_wait_for`.
5. Verify from what the page shows: `browser_snapshot`, or `browser_evaluate` for state the page doesn't render. Decide pass or fail on that, never on the screenshot alone.
6. `browser_console_messages` with `level: "error"`. A new error fails the case, except errors the docs file lists as expected.
7. `browser_network_requests` when the case is about data: the right call, once, with the right payload.
8. Take the screenshot (step 4 below), named after the case.

## 3. Two users

The two servers are two separate browsers, each with its own cookies and storage. Tabs in one browser can't be two users: logging in as the second replaces the first.

- User A in `playwright`, user B in `playwright-b`. Log each in once; the profiles keep the login across restarts.
- Park B on the screen that should change, act in A, then read B without navigating or reloading it. If B only shows the change after a reload, live updates failed: that is the finding.
- Allow for debouncing before you assert (a second or two), and say how long you waited.

## 4. Screenshots and results

The browsers save files inside their containers, and a relative path fails. Create the folder and pass an absolute container path:

```bash
docker compose --profile browsers exec mcp-playwright mkdir -p /tmp/.playwright-mcp/<feature>
```

`browser_take_screenshot` with `filename: "/tmp/.playwright-mcp/<feature>/<NN>-<case>.png"`, numbered in run order. Use the viewport by default; `fullPage` only for short pages; pass `target` when the case is about one element. Use `mcp-playwright-b` in both commands for the second browser.

After the run, copy the files out (into `qa/browser-tests/<feature>/` unless the docs file names another folder):

```bash
mkdir -p qa/browser-tests/<feature>
docker compose --profile browsers cp mcp-playwright:/tmp/.playwright-mcp/<feature>/. qa/browser-tests/<feature>/
```

Look at a few of the copied files to confirm they show what each case claims. Then write `qa/browser-tests/<feature>/results.md`: the date, the branch, and one line per case (number, name, `pass` or `fail`, what was checked); for a failure, what happened and the console error. Give the user the same summary.

## Logging in

Follow the docs file. Never ask for, read, or type real credentials: when a page lands on a login screen and the docs file gives no development users, stop and ask the user to log that browser in. Never print tokens or session values in tool output.

## When an action misbehaves

- **Several elements share a label:** target by role and name, a test id, or a snapshot ref.
- **A ref or selector is rejected, or a click lands on the wrong element:** `browser_evaluate` with `document.querySelector(...).click()`.
- **A React-controlled input ignores typing:** set it through the native setter, so React sees the change:

  ```js
  const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
  set.call(el, 'value'); el.dispatchEvent(new Event('input', { bubbles: true }));
  ```

- **`Blocked request. This host is not allowed`:** the dev server doesn't accept the URL's host; the docs file has the right URL.
- **`net::ERR_BLOCKED_BY_CLIENT`:** the browser is limited to the app's origin on purpose. Don't work around it.

## What this can't prove

A headless Chromium in a container is not Safari, not a phone, and not an installed app. Layout at phone widths, states, console, network, and two-user sync are covered here; Safari's engine, touch, installing as an app, and device features are not. Say which kind of check you ran, and list what still needs a real device.

## Clean up

Delete what the test created when the next case doesn't need it, so the local data stays close to its starting point. Leave the browsers running; tell the user `.docker/browsers/browsers.sh reset` ends the session and removes the logins when they want that.
