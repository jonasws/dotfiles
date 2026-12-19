---
paths:
  - "**/cdk.json"
  - "**/__snapshots__/**"
  - "**/*{-stack,Stack,-stage,Stage}.ts"
---
# CDK apps (the `*-infra` repos)

- Before committing a change here, run the `cdk-reviewer` subagent on the diff.
- A change under `src/` needs `npm run snapshots` and the regenerated
  `__snapshots__/` in the same commit: CI rejects one without the other.
- `cdk deploy` and `cdk destroy` are mine to run. Give me the command.
