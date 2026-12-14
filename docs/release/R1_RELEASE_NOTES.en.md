# Northstar R1: release notes

**Release:** R1, the pilot release for agencies in Egypt · **Date:** to be set at sign-off · العربية: [R1_RELEASE_NOTES.ar.md](R1_RELEASE_NOTES.ar.md)

Northstar R1 lets an agency sell, deliver, bill and see its margin in one place, in English and Arabic, on a computer or a phone. These notes say what is in it, what is not yet, and how to start.

## What you can do

**Your agency and its people**
- Set up your organization, legal entity, work week and public holidays, and your teams and departments.
- Invite your staff with one of 17 roles, and your clients to their portal; each person sees only what their role allows. Owners, admins, sales directors, finance managers, HR managers and anyone who can see pay or health details sign in with two-factor authentication.
- Keep each person's profile, position, seniority and skills. Pay, personal and health details are visible only to those allowed to see them.
- Ask for leave and approve it. Balances are kept for every person and year, and approved leave shows in the schedule straight away.

**Selling**
- Track leads, companies, contacts and opportunities on a pipeline board, with activities and sales targets. Import leads, companies and contacts from a spreadsheet.
- Keep your service catalogue, rate cards and cost rates.
- Build proposals from the catalogue, send them for approval inside the agency, and let the client accept or decline them online.
- Turn an accepted proposal into an agreement: fixed price, time and materials, or a retainer, with its billing schedule. Changes become a new version of the agreement through a change order.

**Delivering**
- Start projects from templates, with milestones, tasks, dependencies and risks, on a list, a board, a calendar or a Gantt chart.
- Prepare deliverables, review them inside the agency, then send them to the client.
- Plan people's time on the schedule, confirmed and tentative bookings shown apart.
- Log time on a weekly sheet or with a timer, hand in the week, and have it approved. Approved time is locked.

**Billing**
- Create the month's invoices in one run from agreements, approved time and rebillable expenses, check them, and issue them. Nothing is billed twice.
- Record payments and allocate them to invoices; issue credit notes; follow what is overdue.
- Record expenses with their receipts, approve them, and bill the client's share.

**Your clients**
- Give each client a portal in your agency's colours, in English or Arabic. Clients approve deliverables, accept proposals and change orders, read their invoices and statement, and comment.
- Comments are internal unless you choose to show them to the client.

**Knowing where you stand**
- Each role has its home: the owner's, finance, operations, projects, accounts, sales, people, and "My work".
- See margin by client and project, budget and retainer burn, and utilization. Every figure opens the records behind it; a figure that cannot be worked out says why instead of showing a wrong number.

**The assistant and automations** (off until an Owner turns them on)
- Ask the assistant about your clients, projects, tasks, money or people. It answers only from what you are allowed to see, and proposes changes that you confirm. It can also read a receipt for an expense.
- Choose the model: one Northstar runs on its own servers, or Claude where Northstar offers it. Set a monthly limit; Owners are told at 80% and 100%.
- Built-in automations notify the right people about deadlines at risk, missing timesheets, budgets and retainers running out, overdue invoices, renewals and quiet opportunities. They only notify or propose; they never change anything themselves.

**Your account**
- See your plan and its seats. Download all of your organization's data at any time (one export an hour).
- Northstar support can read your data only when an Owner approves their request, for at most 72 hours, read-only, and every page they open is listed for you.

**Moving from the previous Northstar**
- Your agency's people, leave, clients, proposals, agreements, projects, tasks, time, invoices and payments are moved for you, and checked figure by figure before you start. Records with no place yet in R1 are kept, not lost.
- Your old password is not carried over. The first time, use "Forgot password", choose a new one, and confirm your e-mail address. Roles that need two-factor authentication set it up then.

## Not in R1 yet

| What | When |
| --- | --- |
| Sending invoices to the Egyptian Tax Authority through a provider (e-invoicing) | Once an accredited provider is contracted, with the QR code on the PDF. Until then, a company with e-invoicing on submits by hand: download the document, submit it to the Tax Authority, and record its answer in Northstar. Only accepted invoices go to the client |
| Evaluations and appraisals | R3. Data moved from the previous Northstar is kept |
| Payroll, attendance, recruitment | Not planned in Northstar: use your payroll provider. Records from the previous Northstar are kept and can be exported |
| Client results from ad and social channels, client reports | R2 |
| Accounting software connections, Saudi e-invoicing | R2 |
| Paying expenses back through payroll; vendor bills | R2 |

## Known limitations

- The assistant is off for everyone until an Owner turns it on. Claude is offered once Northstar has set it up; the model Northstar runs itself needs nothing more.
- An organization can download one export an hour.
- The Arabic text is being reviewed by a native reviewer; send us any wording that reads wrongly.

## For administrators: release conditions

R1 is released to pilot agencies on these conditions, which the release sign-off accepts (QUALITY_GATES §G-REL):

| Condition | State |
| --- | --- |
| G-REL-1 Every journey, English and Arabic | In part: every journey passes in English on the local stack (no staging until hosting is approved); in Arabic every screen is checked, and signing in and leave run from start to finish. The other journeys run in Arabic before the pilots |
| G-REL-2 Security scan (authenticated) | Passed on the local stack: no high or medium finding |
| G-REL-3 Security acceptance | Passed on the local stack, except the assistant's tests with a model (waiting for a model run) and the legal review of the assistant, accepted with this release (R1_SECURITY_ACCEPTANCE) |
| G-REL-4 Performance | Passed on the local stack against its baseline; a run at production size waits for hosting |
| G-REL-5 Restore drill | Passed on the local stack, 14 Dec 2026; the 15-minute recovery point is shown by the first hosted drill |
| G-REL-6 Product sign-off and these notes | Waiting for the product owner (R1_ACCEPTANCE) |
| G-REL-7 Gradual rollout | Not applicable until Northstar is hosted |
