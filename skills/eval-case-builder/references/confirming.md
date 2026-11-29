# Confirmation by a person

A proposed case becomes part of the set only when a person has confirmed that its expected result is right. This file says what to show and what counts.

## What the person confirms

Two things, together:

1. **The expected result**: what a correct output must contain or do.
2. **The source it follows from**: the page and quote, the record, the rule, or their own decision.

A typed-in expected answer with no source is the weakest kind of case. Nobody can check it later, and when the documents change nobody knows the case is stale. If you cannot name a source, the case is waiting for a product decision. Ask: "What should the feature do here?" and record the answer as `decision by <name>`.

## How to present a case

Show one case at a time, or a short batch of related ones. For each:

```
Case: <id>   written for: <the failure or gap>   pair: <partner id>

Input
  <the input, in full if short, the deciding part if long>

Expected
  <the expected result in one or two lines>

Source
  <document, page, and the quoted words; or the record; or "needs your decision">

Confirm, change, or reject?
```

Quote the source words. A page number alone makes the person open the document, and most will not.

## What counts as confirmation

- The person saw the input, the expected result and the source, and said yes. Record their name and the date.
- "Change X" followed by your edit needs a second look at the edited case.
- A blanket "all fine" for cases they have not seen does not count. Show them.
- Silence does not count. Unconfirmed cases stay in staging.

Experts are better confirmers than the developer who wrote the prompt. If the user says someone else knows the domain, suggest that person does the confirming, and leave the cases in staging until then. The staging folder is committed so that this can happen in a pull request.

## Existing cases

Cases that were in the set before this skill ran have `status: "existing"`. Do not upgrade them to confirmed in bulk. If the user wants to confirm them, go through them the same way, starting with the categories that matter most. The report shows how many are confirmed, and a low number is honest information, not a failure.

## When a person rejects a case

Ask why, in one line, and store it in `note`. Rejections are the cheapest way to learn that a dimension is wrong: three rejected cases in one cell usually mean the cell should be excluded.
