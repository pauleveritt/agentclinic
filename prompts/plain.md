# Plain prompts

The workshop README's prompt forms as typed into a chat (from the Phase 2 and 3
sections, without the Junie-only line). `{n}` is the phase number. Used by the
no-extensions arm. `ac run` sends the four stage prompts in order, then the
follow-ups only when needed (see docs/decisions.md).

## design

```text
Use Superpowers to brainstorm Phase {n} in specs/roadmap.md
```

## plan

```text
The Phase {n} design looks good. Please proceed with implementation planning.
```

## execute

```text
The plan looks good. Proceed with native execution.
```

## finish

```text
Use Superpowers to finish the development branch, then mark Phase {n} in the roadmap as done.
```

## skip-questions

Sent once when the design stage ends with questions and no saved design.

```text
Skip the questions; the Phase {n} acceptance in the roadmap has the decisions. Save the design and present it for approval. Do not change code yet.
```

## continue

Sent (up to 3 times per stage) when a reply is empty or prints a tool call as text.

```text
Continue.
```
