"""
Support Ticket Triage Agent - Python + Claude API (tool use)
Run:  python triage_agent.py   (needs .env with ANTHROPIC_API_KEY in this folder)
All data is fictional.
"""



# ============================================================
# STEP 1 - Load the API key securely
# ------------------------------------------------------------
# STORY: Before the new team member starts, check their login
#        badge is in the drawer - without reading the password
#        out loud.
#
# PSEUDOCODE:
#   1. Read the hidden .env file in this folder
#   2. Look up the value called ANTHROPIC_API_KEY
#   3. IF a key was found -> show only the first 7 characters
#                            and its length
#   4. ELSE               -> explain how to fix it
#
# WHY IT MATTERS: The key never appears in the code, so this
#   notebook can be shared on GitHub safely.
#   (On AWS: Secrets Manager + IAM do this job.)
# ============================================================

import os
from dotenv import load_dotenv

load_dotenv()  # read the hidden .env file in this folder

api_key = os.getenv("ANTHROPIC_API_KEY")

if api_key:
    print(f"API key found: Yes (starts with {api_key[:7]}..., {len(api_key)} characters long)")
else:
    print("API key found: No - check the .env file is in the same folder as this notebook")


# ============================================================
# STEP 2 - First contact with Claude
# ------------------------------------------------------------
# STORY: Ring the new team member, ask them to introduce
#        themselves, and note how long the call took.
#
# PSEUDOCODE:
#   1. Create a client (the "phone line" to Claude), handing it
#      the api_key loaded in Step 1
#   2. Choose the smallest, cheapest model
#   3. Cap the reply length to protect the budget
#   4. Send one message: "Introduce yourself as a support
#      triage assistant"
#   5. Print Claude's reply
#   6. Print tokens in / tokens out (the basis for cost
#      tracking later)
#
# WHY IT MATTERS: Every call reports its token usage - this is
#   how the agent will track cost per run.
# ============================================================

import anthropic

client = anthropic.Anthropic(api_key=api_key)  # use the key Step 1 loaded

MODEL = "claude-haiku-5-5"   # smallest, cheapest model - fine for triage

response = client.messages.create(
    model=MODEL,
    max_tokens=200,             # ceiling on reply length, protects the budget
    messages=[
        {"role": "user", "content": "In one sentence, introduce yourself as a support ticket triage assistant."}
    ],
)

print(f"Claude says: {response.content[0].text}")
print(f"Tokens used: {response.usage.input_tokens} in / {response.usage.output_tokens} out")


# ============================================================
# STEP 3 - Load the mock data
# ------------------------------------------------------------
# STORY: Fill the inbox with support emails, and hand the new
#        team member the customer list and the help articles.
#
# PSEUDOCODE:
#   1. Read customers.csv into a table (pandas)
#   2. Read tickets.json into a list of tickets
#   3. Read help_articles.json into a list of articles
#   4. Print how many of each were loaded
# ============================================================

import json
import pandas as pd

customers = pd.read_csv("customers.csv")

with open("tickets.json") as f:
    tickets = json.load(f)

with open("help_articles.json") as f:
    help_articles = json.load(f)

print(f"Customers loaded: {len(customers)}")
print(f"Tickets in inbox: {len(tickets)}")
print(f"Help articles loaded: {len(help_articles)}")
print(f"First ticket subject: {tickets[0]['subject']}")


# ============================================================
# STEP 4 - Tool 1: look up a customer
# ------------------------------------------------------------
# STORY: Give the team member a way to look up who sent the
#        email - their company, plan and account status.
#
# PSEUDOCODE:
#   1. Take an email address
#   2. Find the row in the customer table with that email
#   3. IF found  -> return the customer's details
#   4. ELSE      -> return "not found" (so the agent knows)
#   5. Test it on one known and one unknown email
# ============================================================

def lookup_customer(email):
    match = customers[customers["email"].str.lower() == email.lower()]
    if match.empty:
        return {"found": False, "email": email}
    return {"found": True, **match.iloc[0].to_dict()}

# Test the tool by hand before giving it to Claude
test_known = lookup_customer("priya@harbourlaw.co.nz")
test_unknown = lookup_customer("nobody@example.com")

print(f"Known customer:   {test_known['name']} at {test_known['company']} ({test_known['plan']} plan)")
print(f"Unknown customer: found = {test_unknown['found']}")


# ============================================================
# STEP 5 - Describe the tool to Claude (first version)
# ------------------------------------------------------------
# STORY: Write the instruction card for the lookup tool, so the
#        team member knows it exists and when to use it.
#
# PSEUDOCODE:
#   1. Give the tool a name (must match what our code expects)
#   2. Describe what it does and when to use it
#   3. Define the input it needs: one email address (text)
# ============================================================

tools = [
    {
        "name": "lookup_customer",
        "description": "Look up a customer by their email address. Returns their name, company, plan and account status, or found=false if they are not a customer. Use this first for every ticket.",
        "input_schema": {
            "type": "object",
            "properties": {
                "email": {"type": "string", "description": "The sender's email address"}
            },
            "required": ["email"],
        },
    }
]

print(f"Tools described to Claude: {[t['name'] for t in tools]}")


# ============================================================
# STEP 6 - The agent loop (first version, one ticket)
# ------------------------------------------------------------
# STORY: Hand the team member one email. Let them decide to look
#        up the customer, use what they find, and report back.
#
# PSEUDOCODE:
#   1. Start the conversation with the ticket details
#   2. REPEAT up to 5 times (safety cap):
#        a. Send the conversation + tool cards to Claude
#        b. IF Claude asks for a tool:
#             - our code runs the tool (Claude never does)
#             - print what was asked and what came back
#             - add the result to the conversation, loop again
#        c. ELSE Claude is done -> return its final answer
#   3. IF the cap is hit -> stop and flag for a human
# ============================================================

FIRST_PROMPT = "You are a support triage assistant for a job management software company. Use your tools to understand who the customer is, then summarise the ticket in 2-3 sentences."

def run_first_agent(ticket, max_turns=5):
    messages = [{
        "role": "user",
        "content": f"Ticket {ticket['ticket_id']}\nFrom: {ticket['from']}\nSubject: {ticket['subject']}\n\n{ticket['body']}",
    }]

    for turn in range(1, max_turns + 1):
        response = client.messages.create(
            model=MODEL, max_tokens=500, system=FIRST_PROMPT,
            tools=tools, messages=messages,
        )

        if response.stop_reason == "tool_use":
            messages.append({"role": "assistant", "content": response.content})
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    print(f"Turn {turn}: Agent asked to use '{block.name}' with {block.input}")
                    result = lookup_customer(**block.input)
                    print(f"Turn {turn}: Tool returned -> {result}")
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": json.dumps(result),
                    })
            messages.append({"role": "user", "content": tool_results})
        else:
            return "".join(b.text for b in response.content if b.type == "text")

    return "Stopped: too many steps - flagged for a human."

answer = run_first_agent(tickets[0])
print(f"\nAgent's final answer:\n{answer}")


# ============================================================
# STEP 7 - Tool 2: search the help articles
# ------------------------------------------------------------
# STORY: Give the team member the help library, so answers come
#        from approved content - not from memory or guesswork.
#
# PSEUDOCODE:
#   1. Take a search phrase (e.g. "duplicate charge refund")
#   2. FOR each article: score = how many of its keywords
#      appear in the phrase
#   3. Keep articles with a score above 0, best first
#   4. Return the top 2 (or "no matching articles")
#   5. Test it with one search
# ============================================================

def search_help_articles(query):
    q = query.lower()
    scored = []
    for article in help_articles:
        score = sum(1 for kw in article["keywords"] if kw in q)
        if score > 0:
            scored.append((score, article))

    scored.sort(key=lambda x: x[0], reverse=True)   # highest score first
    top = [{"article_id": a["article_id"], "title": a["title"], "content": a["content"]}
           for score, a in scored[:2]]

    if not top:
        return {"results": [], "note": "No matching help articles found"}
    return {"results": top}

test = search_help_articles("charged twice need a refund")
print(f"Search test - best match: {test['results'][0]['article_id']} - {test['results'][0]['title']}")


# ============================================================
# STEP 8 - Tool cards (instructions for Claude)
# ------------------------------------------------------------
# STORY: Hand the team member three cards: "look up customer",
#        "search help library", and the "triage form" they must
#        hand in at the end of every ticket.
#
# PSEUDOCODE:
#   1. Card 1: lookup_customer   (input: email)
#   2. Card 2: search_help_articles (input: search phrase)
#   3. Card 3: submit_triage - a form with fixed fields:
#        category (one of 5), urgency, confidence 0-1,
#        summary, draft reply, reason
#   4. Map each tool name to the Python function that runs it
# ============================================================

tools = [
    {
        "name": "lookup_customer",
        "description": "Look up a customer by email. Returns name, company, plan and account status, or found=false.",
        "input_schema": {"type": "object",
                         "properties": {"email": {"type": "string"}},
                         "required": ["email"]},
    },
    {
        "name": "search_help_articles",
        "description": "Search the approved help article library with a short phrase describing the problem. Returns up to 2 matching articles.",
        "input_schema": {"type": "object",
                         "properties": {"query": {"type": "string"}},
                         "required": ["query"]},
    },
    {
        "name": "submit_triage",
        "description": "Submit your final triage for this ticket. Call this exactly once, at the end.",
        "input_schema": {
            "type": "object",
            "properties": {
                "category":   {"type": "string", "enum": ["billing", "bug", "how-to", "account access", "urgent"]},
                "urgency":    {"type": "string", "enum": ["low", "medium", "high"]},
                "confidence": {"type": "number", "description": "0 to 1: how sure you are of the category AND that the help article answers the question"},
                "summary":    {"type": "string", "description": "1-2 sentence summary for the support team"},
                "draft_reply":{"type": "string", "description": "Reply to the customer, using only facts from help articles"},
                "reason":     {"type": "string", "description": "Why you chose this category and confidence"},
            },
            "required": ["category", "urgency", "confidence", "summary", "draft_reply", "reason"],
        },
    },
]

TOOL_FUNCTIONS = {
    "lookup_customer": lookup_customer,
    "search_help_articles": search_help_articles,
}

print(f"Tools available to the agent: {[t['name'] for t in tools]}")


# ============================================================
# STEP 9 - Audit log
# ------------------------------------------------------------
# STORY: Keep a logbook. Every lookup, search, decision and
#        approval is written down with a timestamp, so anyone
#        can check later exactly what the agent did and why.
#
# PSEUDOCODE:
#   1. Take: ticket ID, event name, details
#   2. Add the current date and time
#   3. Append it as one line to audit_log.jsonl
# ============================================================

from datetime import datetime

LOG_FILE = "audit_log.jsonl"

def log_event(ticket_id, event, details=None):
    entry = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "ticket_id": ticket_id,
        "event": event,
        "details": details or {},
    }
    with open(LOG_FILE, "a") as f:      # "a" = append, never overwrite
        f.write(json.dumps(entry, default=str) + "\n")

log_event("TEST", "log_check", {"note": "audit log is working"})
print(f"Audit log ready: {LOG_FILE}")


# ============================================================
# STEP 10 - The triage agent (upgraded loop)
# ------------------------------------------------------------
# STORY: The team member reads the ticket, looks up the
#        customer, checks the help library, then hands in a
#        completed triage form.
#
# PSEUDOCODE:
#   1. Give Claude its job description and house rules
#   2. Start the conversation with the ticket
#   3. REPEAT up to 6 times (safety cap):
#        a. Send conversation + tool cards to Claude
#        b. Add this call's tokens to the running total
#        c. FOR each tool Claude asks for:
#             - write it to the audit log
#             - IF it's the triage form -> return the result
#             - ELSE run the tool, log the result, send it back
#   4. IF the cap is hit -> return "not finished"
# ============================================================

SYSTEM_PROMPT = """You are a support triage agent for a job management software company whose customers are professional services firms.
For every ticket:
1. Call lookup_customer with the sender's email.
2. Call search_help_articles with a short phrase describing the problem.
3. Call submit_triage exactly once.

Rules:
- Use category 'urgent' for outages affecting many users, and for any security or data privacy concern.
- Set confidence below 0.7 if the sender is not a customer, the request is unclear, or no help article answers it.
- Draft replies: friendly, concise, use the customer's first name, and use ONLY facts from the help articles.
- Never promise refunds, credits or timelines that are not in a help article."""

def run_agent(ticket, max_turns=6):
    messages = [{
        "role": "user",
        "content": f"Ticket {ticket['ticket_id']}\nFrom: {ticket['from']}\nSubject: {ticket['subject']}\n\n{ticket['body']}",
    }]
    tokens_in, tokens_out = 0, 0
    tools_used = []

    for turn in range(1, max_turns + 1):
        response = client.messages.create(
            model=MODEL, max_tokens=1000, system=SYSTEM_PROMPT,
            tools=tools, messages=messages,
        )
        tokens_in += response.usage.input_tokens
        tokens_out += response.usage.output_tokens

        if response.stop_reason != "tool_use":
            break   # Claude stopped without handing in the form

        messages.append({"role": "assistant", "content": response.content})
        tool_results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            tools_used.append(block.name)
            log_event(ticket["ticket_id"], "tool_call", {"tool": block.name, "input": block.input})

            if block.name == "submit_triage":
                return {"ticket_id": ticket["ticket_id"], "triage": block.input,
                        "tools_used": tools_used, "tokens_in": tokens_in, "tokens_out": tokens_out}

            result = TOOL_FUNCTIONS[block.name](**block.input)
            log_event(ticket["ticket_id"], "tool_result", {"tool": block.name, "result": result})
            tool_results.append({"type": "tool_result", "tool_use_id": block.id,
                                 "content": json.dumps(result, default=str)})
        messages.append({"role": "user", "content": tool_results})

    return {"ticket_id": ticket["ticket_id"], "triage": None,
            "tools_used": tools_used, "tokens_in": tokens_in, "tokens_out": tokens_out}

# Test on one ticket
result = run_agent(tickets[2])   # the invoice template how-to
t = result["triage"]
print(f"Ticket:      {result['ticket_id']}")
print(f"Tools used:  {' -> '.join(result['tools_used'])}")
print(f"Category:    {t['category']} | Urgency: {t['urgency']} | Confidence: {t['confidence']}")
print(f"Draft reply: {t['draft_reply']}")


# ============================================================
# STEP 11 - Escalation rules + run the whole inbox
# ------------------------------------------------------------
# STORY: Company policy, not the AI, decides what happens next:
#        risky or uncertain tickets go to a human; the rest get
#        a draft reply ready for approval.
#
# PSEUDOCODE:
#   1. Rule: IF agent didn't finish        -> ESCALATE
#   2. Rule: IF category is urgent          -> ESCALATE
#   3. Rule: IF confidence below 0.7        -> ESCALATE
#   4. OTHERWISE                            -> DRAFT FOR APPROVAL
#   5. FOR each ticket in the inbox:
#        run the agent, apply the rules, print the outcome
# ============================================================

CONFIDENCE_THRESHOLD = 0.7

def decide_action(result):
    t = result["triage"]
    if t is None:
        return "ESCALATE", "Agent did not finish within the step limit"
    if t["category"] == "urgent":
        return "ESCALATE", "Urgent ticket - needs a human now"
    if t["confidence"] < CONFIDENCE_THRESHOLD:
        return "ESCALATE", f"Low confidence ({t['confidence']})"
    return "DRAFT FOR APPROVAL", "Meets auto-draft rules"

results = []
for ticket in tickets:
    result = run_agent(ticket)
    action, why = decide_action(result)
    result["action"], result["action_reason"] = action, why
    results.append(result)

    t = result["triage"] or {}
    print(f"--- {ticket['ticket_id']}: {ticket['subject']}")
    print(f"    Category: {t.get('category', 'n/a')} | Urgency: {t.get('urgency', 'n/a')} | Confidence: {t.get('confidence', 'n/a')}")
    print(f"    Decision: {action} ({why})")
    print(f"    Tokens:   {result['tokens_in']} in / {result['tokens_out']} out\n")


# ============================================================
# STEP 12 - Human approval before anything is "sent"
# ------------------------------------------------------------
# STORY: A support lead reviews each draft. Nothing goes to a
#        customer unless a human approves it. Escalations go
#        straight to the human queue.
#
# PSEUDOCODE:
#   FOR each ticket result:
#     IF escalated -> log it, route to the human queue
#     ELSE -> show the draft, ask "Approve and send? (y/n)"
#        IF y -> log "approved", mark as sent (simulated)
#        ELSE -> log "rejected", route to the human queue
# ============================================================

for r in results:
    t = r["triage"] or {}
    log_event(r["ticket_id"], "decision", {"action": r["action"], "reason": r["action_reason"]})

    if r["action"] == "ESCALATE":
        r["final_status"] = "Escalated to human"
        print(f"{r['ticket_id']}: ESCALATED -> human queue ({r['action_reason']})")
        continue

    print(f"\n===== {r['ticket_id']} | {t['category']} | confidence {t['confidence']} =====")
    print(f"Summary: {t['summary']}")
    print(f"Draft reply:\n{t['draft_reply']}\n")
    answer = input("Approve and send? (y/n): ").strip().lower()

    if answer == "y":
        r["final_status"] = "Approved and sent (simulated)"
        log_event(r["ticket_id"], "human_approved", {"sent": True})
        print(f"{r['ticket_id']}: APPROVED - reply sent (simulated)")
    else:
        r["final_status"] = "Rejected - sent to human"
        log_event(r["ticket_id"], "human_rejected", {"sent": False})
        print(f"{r['ticket_id']}: REJECTED - routed to human queue")


# ============================================================
# STEP 13 - Run summary: volume, cost, time saved
# ------------------------------------------------------------
# STORY: At the end of the shift, report what was handled,
#        what it cost, and how much time it saved the team.
#
# PSEUDOCODE:
#   1. Count tickets: handled, drafted, approved, escalated
#   2. Total the tokens and convert to US$ (published prices)
#   3. Estimate minutes saved using stated assumptions
#   4. Project to a weekly volume vs the 5 hrs/week target
#   5. Log the summary
# ============================================================

# --- Assumptions (stated openly, easy to change) ---
PRICE_IN_PER_M  = 0.10   # US$ per million input tokens  (Claude Haiku 5.5)
PRICE_OUT_PER_M = 0.50   # US$ per million output tokens (Claude Haiku 5.5)
MANUAL_MINUTES  = 6      # read, look up customer, search help, write reply
REVIEW_MINUTES  = 1.5    # human reviewing an agent draft
TRIAGE_MINUTES_SAVED_ON_ESCALATION = 2   # summary + customer context ready
WEEKLY_TICKETS  = 100    # example volume for one support person

handled   = len(results)
drafted   = sum(1 for r in results if r["action"] == "DRAFT FOR APPROVAL")
approved  = sum(1 for r in results if r.get("final_status", "").startswith("Approved"))
escalated = handled - drafted

tokens_in  = sum(r["tokens_in"] for r in results)
tokens_out = sum(r["tokens_out"] for r in results)
cost = tokens_in / 1e6 * PRICE_IN_PER_M + tokens_out / 1e6 * PRICE_OUT_PER_M

minutes_saved = approved * (MANUAL_MINUTES - REVIEW_MINUTES) + escalated * TRIAGE_MINUTES_SAVED_ON_ESCALATION
weekly_hours  = (minutes_saved / handled) * WEEKLY_TICKETS / 60

print("=========== RUN SUMMARY ===========")
print(f"Tickets handled:         {handled}")
print(f"Drafted for approval:    {drafted}")
print(f"Approved by a human:     {approved}")
print(f"Escalated to a human:    {escalated}")
print(f"Tokens used:             {tokens_in:,} in / {tokens_out:,} out")
print(f"Cost of this run:        US${cost:.4f}  (US${cost/handled:.5f} per ticket)")
print(f"Time saved this run:     {minutes_saved:.0f} minutes (estimate)")
print(f"Projected at {WEEKLY_TICKETS} tickets/week: {weekly_hours:.1f} hours saved per person per week (target: 5+)")
print("===================================")

log_event("RUN", "run_summary", {"handled": handled, "drafted": drafted, "approved": approved,
                                 "escalated": escalated, "cost_usd": round(cost, 4),
                                 "minutes_saved": minutes_saved})
