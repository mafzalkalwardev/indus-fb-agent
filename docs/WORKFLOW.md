# Dispatch workflow

```mermaid
flowchart LR
  Owner[Owner] --> API[Local dashboard]
  API --> Gate[Phase and rate checks]
  Gate --> Feed[Joined group feed]
  Feed --> Classify[EN and ES classifier]
  Classify --> Store[(SQLite)]
  Store --> Alert[Lead alert]
  Alert --> Review[Owner review]
  Review --> Gate
  Store --> API
  Feed -->|Warning| Stop[Hard stop]
```

The read-only pilot ends at the alert. Later actions require phase evidence and another governor check.
