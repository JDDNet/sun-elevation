# Domain Docs

How the engineering skills should consume this repo's domain documentation when exploring the codebase.

**Layout: single-context.** This repo has no `GLOSSARY.md` or `docs/adr/` of its own yet; it uses the vocabulary of the skills that generated it.

## Before exploring, read these

- **`~/Documents/Claude/ha-app-skills/GLOSSARY.md`**: the terms this app is built in (app, Core, Supervisor, option, permission key, accepted shortfall).
- **`~/Documents/Claude/ha-app-skills/docs/spec.md`** § App shape: why the app looks the way it does.
- **`GLOSSARY.md`** and **`docs/adr/`** at this repo's root, once they exist.

If any of these files don't exist, **proceed silently**. Don't flag their absence; don't suggest creating them upfront. The `/domain-modeling` skill (reached via `/grill-with-docs` and `/improve-codebase-architecture`) creates them lazily when terms or decisions actually get resolved.

## File structure

```
/
├── CLAUDE.md
├── repository.yaml
├── docs/agents/
└── sun-elevation/       ← the app
```

## Use the glossary's vocabulary

When your output names a domain concept (in an issue title, a refactor proposal, a hypothesis, a test name), use the term as defined in the glossary. Don't drift to synonyms the glossary explicitly avoids ("add-on", for one).

If the concept you need isn't in the glossary yet, that's a signal: either you're inventing language the project doesn't use (reconsider) or there's a real gap (note it for `/domain-modeling`).

## Flag ADR conflicts

If your output contradicts an ADR, or a decision in the skills' `docs/spec.md`, surface it explicitly rather than silently overriding:

> _Contradicts the skills' spec (image stays commented until the first release), but worth reopening because…_
