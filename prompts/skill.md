# Skill prompts

The workshop README's Phase 4 forms, which name the Superpowers skill and spell
out what to write. `{n}` is the phase number. Used by the extensions arm: the
extensions match these prompts against the patterns in `.pi/project.json`.

## design

```text
/skill:brainstorming Read specs/roadmap.md as input to brainstorm the Phase {n} design. Write only the design document under docs/superpowers/specs/ and stop for approval.
```

## plan

```text
/skill:writing-plans The Phase {n} design looks good. Proceed with planning, and write its tests with the attached FastAPI guidance.
```

## execute

```text
/skill:executing-plans The plan looks good. Proceed with native execution.
```

## finish

```text
Use Superpowers to finish Phase {n}. Keep the current branch as-is and mark Phase {n} done in specs/roadmap.md.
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
