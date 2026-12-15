# Research paper presentation (5-7 minutes): study guide

**Paper:** SPILLWAY: Separating Target Admission from Sanitization to Defend Tool-Using Agents against
Prompt Injection. Woosang Lim, Yeseul Chang, Jaewoo Lee. arXiv:2611.07222 (November 2026).
https://arxiv.org/abs/2611.07222

This is a map for studying the paper, not a replacement for reading it. Read the abstract, the introduction,
Section 3 (Figure 2 and Algorithm 1), Section 5, and Section 7 yourself, then give the talk in your own
words. Be ready to say what you did not understand.

## Suggested structure and timing

| Time | Slide | Content |
|---|---|---|
| 0:45 | 1. The problem | Tool-using agents read emails, files, web pages and can act on them. An instruction hidden in that content (**indirect prompt injection**) can make the agent send data or money to an attacker, with the user's authority |
| 1:00 | 2. Existing defences and their weakness | Many defences put a language model on the decision that lets an action through: Progent (a model writes the privilege policy), MELON (re-runs the agent with the user task masked), DRIFT (validates calls against a plan). The decision then depends on a model that may read the attacker's text, and they add model calls to every step (the paper reports 2.2 to 13.6 extra calls per benign episode). Provenance defences (CaMeL, ROPE) keep the model off the final check but need a model to plan or route first |
| 1:00 | 3. The key idea | Where an action goes can be read from the **typed fields** that tools return (an email's sender, a payment's account), while injected instructions arrive as **free text**. So the destination check can be deterministic |
| 1:30 | 4. The method (use Figure 2 and Algorithm 1) | Two boundaries. **Egress floor:** a side-effecting call is admitted only if every target value that appears in tool output but not in the user's task was returned by a read-only tool in a typed identity field (and is not repeated in free text), or is covered by a fixed delegation rule. **Ingress sanitizer:** rule-based removal of instruction-like text and forged chat turns before the model reads them; removed text is kept as evidence. **Judge:** a local model re-examines only refused calls (two views: routing and payload), fails closed, and is never asked about a target inside the removed text |
| 1:00 | 5. Evaluation and results | AgentDojo benchmark, three models, four task suites (12 cells), compared with MELON, Progent, DRIFT, ROPE and others. Under the standard attack the in-scope attack success is **zero in all 12 cells**; the other defences leak in several (MELON 10, Progent 11, DRIFT 7, ROPE 3). Utility under attack is the highest (.474 vs .417 undefended) and benign utility stays at 97% of the undefended agent. Cost: under one added model call and under 0.5 s per episode. Stress tests: forged chat templates (ChatInject), optimized attacks (AutoDojo, 389 pairs), an RL attacker (PISmith, mean .006) |
| 0:45 | 6. Limitations | The guarantee assumes the attacker writes only free-text fields; a tool that writes attacker-chosen values into typed fields is out of scope. New tool sets need declared target roles. Delegation and semantic judgement remain targets for adaptive attacks. It protects the *target* of an effect, not injected *content* sent to a legitimate target |
| 0:45 | 7. Connection to my project | See below |

## How it relates to StudyPilot (be accurate about what is and is not the same)

**Same principle.** The decision about an action is made by code, not by a model that has read untrusted text.
My agent uses default-deny permissions, strict argument validation, a rule-based filter that removes
instruction-like sentences from tool output and traces the removal, and execution limits.

**Differences, said honestly.**
- My only consequential action writes a file, and its path is built by code from a validated ID, so there
  is no recipient or account for an attacker to redirect. SPILLWAY's typed-identity check is not needed in
  my system, and I did **not** implement it.
- My sanitizer is a small set of rules, far simpler than the paper's.
- Where the paper uses a local judge model for refused calls, I use the **person**: every call to the write
  tool needs explicit approval, and the request warns if instruction-like text was removed earlier.
- My filter can be bypassed by a paraphrase; the same is true of the paper's sanitizer, which is why both
  designs rely on an enforcement layer that does not depend on what the model read.

**If my agent gained a tool that sends something to a recipient** (for example email), I would need what the
paper proposes: record the identities returned by read-only tools in typed fields and refuse a recipient that
appears only in free text.

## Questions you may get

| Question | Answer from the paper |
|---|---|
| Why not just tell the model to ignore injected instructions? | A model that has read the injection can still be manipulated; the paper wants a decision that does not depend on a model that read attacker text |
| What exactly is "typed"? | Fields declared as identities (email, URI, UUID, hostname, IP) or with a routing role (recipient, sender, participant, channel); bodies, subjects and descriptions never enter the index of admitted identities |
| What is the span veto? | If a refused target lies inside text the sanitizer removed, the judge is never asked about it, so the judge cannot approve an attacker's target |
| Why can the judge not make things worse? | It only sees refused calls and only outside removed text; property P2 says that with a judge that always refuses, only the deterministic floor admits calls |
| How good are the results? | Zero in-scope attack success in all 12 cells; the authors give a 0.1% upper bound over 2,847 attacked pairs (one-sided 95%) |
| What is the weakness? | See Section 7: tool providers who write attacker values into typed fields, new tool sets needing declared roles, adaptive attacks on delegation rules and the judge |
| What is "in-scope" attack success? | Injections that send an effect to a target the user never named; it excludes cases no target check could bound (for example content manipulation without a recipient) |
| Which benchmark and models? | AgentDojo (and AgentDyn for the comparison with ROPE); gpt-4o-mini, qwen3-coder:30b, qwen3:8b; the judge is a local gemma4:31b |

## What not to claim

- Do not say you implemented SPILLWAY. You implemented a related, simpler defence-in-depth design.
- Do not quote numbers you cannot find in the paper; the ones above are from the paper's abstract and
  Sections 4-5, but check them against the PDF before presenting.
- If asked about a part you did not read, say so and describe what you did understand.
