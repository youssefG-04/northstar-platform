# 01 — System context

```mermaid
flowchart TB
  staff["Agency staff<br/>owners, ops, sales, AMs, PMs, team, finance, HR"]
  client["Client users<br/>approvers via portal"]
  dev["Customer systems<br/>public API, MCP, webhooks"]
  op["Vendor operators<br/>back office, break-glass only"]
  ns(("Northstar<br/>agency operating system"))
  staff --> ns
  client --> ns
  dev <--> ns
  op --> ns
  ns <--> einv["E-invoicing providers<br/>Egypt ETA, Saudi ZATCA"]
  ns <--> conn["Ad and analytics connector partner<br/>Meta, Google Ads, GA4, TikTok, LinkedIn"]
  ns <--> acc["Accounting<br/>Xero, QuickBooks"]
  ns <--> gw["Google Workspace / Microsoft 365"]
  ns <--> ai["AI providers<br/>Claude via Bedrock or Anthropic; OpenAI; Gemini"]
  ns --> mail["Email delivery"]
  ns <--> pay["Payments and e-signature providers"]
```
