```mermaid
flowchart LR
  S[Step Functions] --> P[Planner Lambda]
  P --> B[Bedrock Nova Lite]
  B --> P
  P --> R{Route}
  R --> T[Tool Lambda]
  T --> D[DynamoDB]
  D --> T
  T --> C{Check tool}
  C -->|Observe| P
  C -->|Retry| R
  C -->|Limit| L[Stop]
  R --> A[Answer]
  R --> V[Review]
```
