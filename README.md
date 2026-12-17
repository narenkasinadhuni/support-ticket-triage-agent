# Support Ticket Triage Agent

A Python agent built on the Claude API (tool use) that triages support emails the way a careful support analyst would: it looks up the customer, classifies the ticket, searches approved help articles, drafts a reply, escalates anything risky or uncertain, and never sends anything without human approval. Every action is logged, and every run reports its cost and estimated time saved.

> All customers, tickets and help articles in this repo are fictional.

## The problem

Support staff spend a large share of each ticket on low-value steps: reading the email, copying the sender's address into the customer system, searching the help centre in another tab, and writing a reply from scratch. That is copying data between systems by hand. This agent does the reading, lookups and first draft, so people spend their time on judgement and on the tickets that need a human.

## What it does

```
Support email
   │
   ▼
Claude decides which tools to use ──► lookup_customer        (customer CSV)
   │                               ──► search_help_articles   (approved help articles)
   ▼
submit_triage  →  category · urgency · confidence · summary · draft reply · reason
   │
   ▼
Escalation rules (plain Python, not AI)
   ├── urgent, low confidence (< 0.7), or unfinished  →  ESCALATE to a human
   └── otherwise                                       →  DRAFT FOR APPROVAL
                                                             │
                                                             ▼
                                                 Human approves (y/n) → "sent"
Every step  →  audit_log.jsonl (timestamped)     End of run  →  cost + time-saved summary
```

| Requirement | How it is met |
|---|---|
| Reads incoming support emails | `tickets.json` (8 mock emails) |
| Looks up the customer | `lookup_customer` tool over `customers.csv` |
| Classifies the ticket | `submit_triage` form: billing · bug · how-to · account access · urgent |
| Searches the knowledge base | `search_help_articles` tool (keyword scoring) |
| Drafts a reply | Using only facts from help articles |
| Escalates urgent / low-confidence tickets | Fixed rules in `decide_action()` |
| Human approval before sending | `input()` approval step; nothing is sent without "y" |
| Logs every action | `audit_log.jsonl`: tool calls, results, decisions, approvals |
| Tracks cost per run | Tokens from every API call × published model prices |
| Summary at the end | Handled, drafted, approved, escalated, cost, time saved |

## Design choices

- **The AI recommends; code decides.** Claude does the judgement work (what kind of ticket, which article fits, what to say). Safety decisions (escalation, approval, sending) are plain, deterministic Python rules that behave the same way every time and are easy to audit and change.
- **Structured output.** Claude must hand in a fixed "triage form" (`submit_triage`) with an allowed list of categories, so results are consistent and machine-checkable.
- **Grounded replies.** The system prompt restricts drafts to facts in approved help articles and forbids promising refunds or timelines.
- **Guardrails on cost and runaway loops.** A step cap per ticket, a reply-length cap, and the smallest suitable model (Claude Haiku 5.5).
- **Secrets stay out of code.** The API key lives in a `.env` file that is excluded from Git.

## Results from a test run (8 tickets)

```
Tickets handled:         8
Drafted for approval:    4
Approved by a human:     3
Escalated to a human:    4
Tokens used:             22,324 in / 6,285 out
Cost of this run:        US$0.0054  (US$0.00067 per ticket)
Time saved this run:     22 minutes (estimate)
Projected at 100 tickets/week: 4.5 hours saved per person per week (target: 5+)
```

Escalated correctly: a company-wide login outage, a possible data-privacy issue, and a vague message from an unknown sender.

**Time-saved assumptions (in Step 13, easy to change):** 6 minutes to triage a ticket manually, 1.5 minutes to review an agent draft, 2 minutes saved on escalated tickets because the summary and customer context are ready. At 100 tickets a week the projection is about 4.5 hours per person; the 5-hour target is reached at roughly 110 tickets a week or with a higher approval rate. These are estimates for a prototype; a real pilot would measure them.

**Observed:** classifications vary slightly between runs (one run escalated 3 tickets, another 4). That is expected with language models, and is why the safety rules live in code and why a production version would be tested against a labelled set of tickets before rollout.

## How to run

```bash
conda create -n triage-agent python=3.12 -y
conda activate triage-agent
pip install -r requirements.txt
```

Create a `.env` file in this folder containing `ANTHROPIC_API_KEY=your-key`, then either:

- open `triage_agent.ipynb` in Jupyter and choose **Restart Kernel and Run All Cells**, or
- run `python triage_agent.py` in a terminal.

Answer `y` / `n` when asked to approve each draft. The audit trail is written to `audit_log.jsonl`.

## How this would move to production on AWS (concept)

| Concern | Prototype | On AWS |
|---|---|---|
| Model | Claude via Anthropic API | The same Claude models via **Amazon Bedrock**, keeping traffic inside the AWS account and chosen region (e.g. Sydney) |
| Agent loop | Hand-written loop | **Strands Agents**: tools become decorated Python functions; the framework runs the loop |
| Trigger | Run the notebook | **EventBridge** rule fires when a new ticket arrives in the helpdesk |
| Compute | Laptop | **Lambda** function processes one ticket per invocation |
| Access control | API key in `.env` | **IAM** role with least privilege: may only invoke the approved model and read the customer data it needs; no long-lived keys. **Secrets Manager** for any third-party credentials |
| Audit + monitoring | `audit_log.jsonl` | **CloudWatch** Logs for the audit trail; metrics and alarms for escalation rate, cost per ticket, latency and errors |
| Human approval | `input()` | Draft saved to the helpdesk as "pending approval", or a Step Functions wait-for-approval step |
| Data | CSV / JSON files | The real CRM and help centre, accessed via their APIs |

These controls map naturally to ISO 27001 / SOC 2 expectations: least privilege, no secrets in code, a complete audit trail, human approval for customer-facing actions, and monitoring with alerts.

## Limitations and next steps

- Keyword search is simple; a production version would use the help centre's own search or embeddings.
- Build an evaluation set of real (anonymised) tickets with correct labels, and measure accuracy before rollout.
- Use account context more fully (for example, connecting an "Overdue" account status to a login issue).
- Let the support team tune policy (for example, "always escalate high urgency") without code changes.
- Measure real time saved in a pilot against the 5-hours-per-week goal.
