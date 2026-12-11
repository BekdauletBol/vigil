# Case procedure

A training procedure for the demo system. Not a regulatory document.

## Case statuses
1. **Open**: the alert was created automatically by the rules, the ML model or the network scan.
2. **Investigating**: an analyst is assigned and gathering information.
3. **Escalated**: the suspicion holds up; the case goes to a senior analyst or the compliance officer.
4. **Closed**: the suspicion did not hold (false positive), or the case was completed with a report.

## Structure of an analyst conclusion
- Short summary: who, what, when, how much.
- Red flags (rules, ML, network pattern) and what they mean.
- Link analysis: counterparties, repetition, jurisdictions.
- Risk assessment and confidence.
- Recommended decision and next steps.

## Principles
- A human makes the decision; the model only helps.
- Every status change is written to the audit log.
- Draw no conclusions about guilt, only about the presence of red flags.
