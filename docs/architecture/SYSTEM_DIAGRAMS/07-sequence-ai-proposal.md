# 07 — AI assistant proposal (human confirmation)

```mermaid
sequenceDiagram
  autonumber
  participant U as User
  participant AI as AI service
  participant LLM as Model provider
  participant T as Tool registry
  participant S as Application services as the user
  U->>AI: Which projects will miss deadlines? Rebalance Nour's tasks.
  AI->>LLM: prompt with tool schemas, no raw data
  LLM-->>AI: call get_project_risk and get_workload
  AI->>T: execute read tools
  T->>S: queries with policy scope_filter
  S-->>AI: minimized results, untrusted text marked
  AI->>LLM: tool results
  LLM-->>AI: answer + proposed reassign_task commands
  AI->>S: dry run in a rolled-back savepoint
  S-->>AI: validation result and diff
  AI-->>U: facts, calculations, predictions, recommendations with sources and proposal cards
  U->>AI: Confirm proposal within 24h
  AI->>S: execute ReassignTask as the user, policy and SOD re-checked
  S-->>U: done, audited as ai_proposal by user
```
