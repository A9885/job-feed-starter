# UX spec: Live feed upgrade of docs/index.html
Data: docs/api-contracts/live-feed.md (`live_jobs.json`). Single static page, mobile-first, no libraries. Extends existing tokens/16px system-ui/8-10-12-16px spacing/12px card radius.

## Layout (top to bottom, max-width 720px, 16px side padding)
1. Sticky header: h1 "Fresher jobs"; line "Feed updated <local date+time> (<relative>)"; note (mute, .85rem): "A snapshot refreshed about every 30 minutes, not real-time. Open the posting to confirm it is still open."
2. Tablist (inside header): two equal-width tabs "Live jobs" (default) and "Demo jobs (fictional)". Count in label optional: "Live jobs (12)".
3. Row: search input (flex 1) + city select. Applies to the active tab only. Count line: "12 jobs".
4. Banner slot (one message region), then source-failure `<details>`, then card list.

## Tabs (a11y)
- `role=tablist` > `button role=tab` with `aria-selected`, `aria-controls`, roving `tabindex` (selected 0, other -1); panel `role=tabpanel` `aria-labelledby`.
- Left/Right arrows move+activate, Home/End jump. Min height 44px, full-width halves. Selected: 3px accent bottom border + ink text + 600 weight (not color alone). Unselected: mute text.
- Switching tabs keeps query/city; city list rebuilt from the active tab's data; reset city if absent.

## Live card (whole card NOT a link; only Apply is)
- Title (600), then "Company · location" (mute). Use `location` text; city only for the filter.
- Chips row (.8rem, pill): source badge (Greenhouse / Lever / Ashby, text only, neutral outline), experience label, "Posted <date>" if posted_at.
- If `experience_ambiguous`: extra chip, always visible, warn colors, text "Experience not stated - check posting" with a leading "!" glyph (aria-hidden). Never hidden or truncated.
- Footer row: "verified <relative>" (mute, `<time datetime>`), right-aligned "Apply" link: filled accent button, min 44x44, text "Apply", `aria-label="Apply to <title> at <company>"`, `target=_blank rel="noopener noreferrer"`. Render only if apply_url is http(s); otherwise omit button.
- All strings via textContent.

## Demo tab (must not read as real)
- Persistent info banner: "Sample data, not real vacancies. These companies and roles are fictional." Tab label carries "(fictional)".
- Cards: dashed border, "SAMPLE" chip (info colors), NO Apply button and no link; no hover/pointer affordance. Company text suffixed nothing else; keep jobs.json fields (title, company, city, experience, posted).

## States
- Loading: count line "Loading live jobs..." plus 3 skeleton cards (mute blocks, no animation under `prefers-reduced-motion`); panel `aria-busy=true`.
- Empty (live file ok, 0 jobs or filters match none): centered "No live jobs match." with "Clear filters" button (44px) when filters set; if file has 0 jobs: "No live jobs right now. Check back after the next refresh."
- Error / missing / invalid schema live_jobs.json: auto-select Demo tab; error banner above list: "Live jobs could not be loaded. Showing sample data instead." Live tab stays selectable and shows the same error with a "Retry" button. Banner is `role=status` (not alert, avoids interrupting).
- Stale (now - generated_at > 2h): warn banner on Live: "This feed is over <N> hours old. Some roles may be closed." Jobs still shown. Header time also uses warn color + text.
- Failed sources (`sources[].status=failed`): below banners, `<details><summary>N companies could not be refreshed</summary>` listing "Company: showing roles last verified <last_ok relative>" (or "never fetched"). Collapsed by default; summary min 44px.
- Disabled: Apply never disabled (omit instead). Retry disabled + "Retrying..." while fetching.

## Color tokens (contrast on its paired background)
| token | light | dark | use |
|---|---|---|---|
| --bg / --card | #f6f7f9 / #fff | #101218 / #181b22 | surfaces |
| --ink | #1a1d23 | #eef0f4 | text 15:1+ |
| --mute | #566070 (6:1) | #a4adbb (7:1) | secondary text |
| --accent | #4338ca (7:1 on card) | #a5b4fc (9:1) | tab bar, focus |
| --on-accent | #fff on #4338ca | #101218 on #a5b4fc | Apply button (accent bg) |
| --warn-bg/fg | #fff4d6 / #7a4b00 (7:1) | #3a2a08 / #fcd98a (10:1) | ambiguous chip, stale |
| --err-bg/fg | #fde8e8 / #9b1c1c (7:1) | #3b1414 / #fecaca (11:1) | error banner |
| --info-bg/fg | #eef2ff / #3730a3 (9:1) | #1e2140 / #c7d2fe (10:1) | demo banner, SAMPLE |
| --line | #d0d5dd | #2a2e38 | borders (decorative) |
Dark follows `prefers-color-scheme`; no toggle. Status never by color alone (always text + glyph).

## Focus, motion, touch
- `:focus-visible` on tabs, input, select, Apply, summary, buttons: 2px solid --accent, 2px offset. Never `outline:none` without replacement.
- All interactive targets >=44px high; 8px min gap. Inputs 16px font (avoids iOS zoom).
- Banners 12px padding, 10px radius, 1px border in fg color, text .9rem; one banner per type, stacked, never dismissible.
- Relative time: "just now", "12 min ago", "3 h ago", "2 days ago"; full timestamp in `title`/`datetime`.

## Breakpoints
- <480px: header stacks (search full-width over select 50/50 not required; select min 120px); chips wrap; Apply full-width inside card footer.
- >=480px: search+select on one row; Apply right-aligned auto width.
- >=720px: centered column only; no multi-column grid.
