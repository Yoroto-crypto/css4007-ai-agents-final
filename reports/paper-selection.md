# Recent Research Paper Selection (A level)

## Paper Title

SPILLWAY: Separating Target Admission from Sanitization to Defend Tool-Using Agents against Prompt Injection

## Authors

Woosang Lim, Yeseul Chang, Jaewoo Lee

## Publication or Public Release Date

November 2026 (arXiv:2611.07222). Exact first-version date: 4 Nov 2026 (v1)

## Link

https://arxiv.org/abs/2611.07222

## Why the Paper Is Relevant or Interesting

My agent lets the model propose tool calls, but permissions, argument validation, and limits are enforced in application code, because a manipulated model must not be able to run an unauthorized action. This paper tackles the same problem at a deeper level: an instruction hidden in tool output (indirect prompt injection) can redirect an agent's actions. Instead of asking another model to judge each action, it decides where an action may go from the typed fields that tools return, and it removes instruction-like text before the model reads it. The paper describes a clear method (Algorithm 1), evaluates it on the AgentDojo benchmark against several existing defenses, and discusses its limitations, so it connects directly to the guardrails I implement and test.
