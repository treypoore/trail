# Trail: Build Log

Append one entry per phase (and per significant fix loop). It feeds the 5.3/5.4/6.2 reports and the 6.4 lifecycle presentation ("time saved", "prompts that worked", "build #2 versus Deal"). Agents write it; James adds the "James's time" and "User feedback" lines.

Use the same structure every time:

```
## Phase N: <name>  (YYYY-MM-DD)
- Agent wall-clock: <h:mm>   |  James's hands-on time: <min>
- Prompts that drove the work (verbatim or near-verbatim, most effective first):
  1. "<prompt>" → <what it produced>
- Subagents used: <names + what each did>
- What broke and how it was fixed:
  - <symptom> → <root cause> → <fix> (commit <sha>)
- Verification evidence: <commands run + key output lines / test counts / screenshots saved to docs/evidence/phase-N/>
- Eval results (if run): <gate: value>
- Scope cuts / deviations: <none | what and why>
- User feedback (James / testers): <quote + resulting change>
```

---

<!-- Entries start below this line -->
