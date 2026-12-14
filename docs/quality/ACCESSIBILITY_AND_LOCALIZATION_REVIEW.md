# Accessibility and localization review (R1)

The review ACCEPTANCE_CRITERIA §3 asks for before a release, done in S1.13 part 5b on 14 Dec 2026, on the local stack. What a machine can check is now a test in the gate; what needs a person is listed at the end, with the material for it.

| Criterion (ACCEPTANCE_CRITERIA §3) | State |
| --- | --- |
| WCAG 2.2 AA automated checks clean | **Met.** Every route of both apps but two (§1), on top of the 94 checks in the journeys' own tests |
| Manual keyboard pass on the critical journeys, EN and AR | **Met by machine** for the journeys in §2, with the keyboard alone; a person's pass is still asked for (§5) |
| Manual screen-reader pass on the critical journeys, EN and AR | **Not done**: it needs a person with VoiceOver (§5) |
| No missing translation keys | **Met**, and more is checked (§3) |
| Arabic content reviewed by a native reviewer | **First pass done** (§3); the native review needs a person (§5) |
| RTL visual baselines approved | Refreshed at a tighter threshold (§4); **approval is the product owner's** (DoD-11) |

## 1. Every route (`frontend/e2e/tests/sweep.spec.ts`)

60 of the 62 routes, 54 of the staff app's 56 and the client portal's 6, each opened as someone who may open it: signed out (sign-in, sign-up, password reset, e-mail confirmation, invitations, a proposal's decision link), Nile Creative's owner (everything their navigation shows), its designer (their week), a new organization's owner (onboarding), and Sun Hotels' portal user. Each in three runs: desktop in English and light, desktop in Arabic and dark, phone in Arabic and light. Each must show its level-1 heading, finish loading, set the language and direction, pass axe (WCAG 2.0, 2.1 and 2.2 A and AA, colour contrast included) and never scroll sideways. A route added to either router and not to the sweep fails the sweep. Two routes are not swept: `/account/mfa` (reached only half signed in; `auth.spec.ts` and `keyboard.spec.ts` sign in through it) and `/dev/charts` (not in production builds).

**Found and fixed:** the portal's invitation page had no heading when its link was missing or used (only the error), so screen-reader users landed on a page without a title.

## 2. The keyboard alone (`frontend/e2e/tests/keyboard.spec.ts`)

No click and no mouse: each control is reached with Tab or Shift+Tab in the page's own order, must show its focus (an outline or a ring, WCAG 2.4.7), and is used with Enter, Escape or typing.

| Journey (USER_JOURNEYS) | With the keyboard | EN | AR |
| --- | --- | --- | --- |
| J1 Signing in | E-mail, password, Enter; the second factor; the organization | ✓ | ✓ |
| Every page | The skip link is the first Tab and takes the focus to the content; back to the navigation and to another page | ✓ | ✓ |
| J5 A team member's day | The week's navigation and the tasks of the week (typing a day's time: `time.spec.ts`) | ✓ | ✓ |
| J12 and J6 Leave | The rep asks for a day off from the leave page's dialog; HR approves it in the inbox | | ✓ |
| J7 A client's approval | The client opens a post from their approvals; the change request dialog keeps the focus while open, closes with Escape and gives the focus back | ✓ | ✓ |

**Found and fixed:** a dialog its page shows only while open (the portal's change request) lost the focus to the page when it closed, so a keyboard user started again from the top. The design system's dialogs and drawers now give the focus back to what opened them (WCAG 2.4.3), and a unit test reproduces the case.

A native date field is the browser's own control: its parts follow the browser's language, not the page's. The test reaches it with Tab and gives it its date as the browser takes it.

## 3. Arabic

Checked by tests in the gate, for the staff app's and the portal's catalogues (2,193 texts), the API's 32 error titles and the 124 e-mail templates (subjects, texts and pages) in both languages:

- every text in both languages, with the same values (`{name}`, `{count}`) in each, the e-mails included;
- every Arabic plural gives all six Arabic forms (none, one, two, a few, many, other);
- Arabic is written in Arabic letters, and with the Arabic comma, semicolon and question mark after Arabic words (three texts are allowed to stay as they are: the language switch's "English", a colour code and a dash).

**First-pass review**, by reading the texts for the product's key terms:

| Found | Change |
| --- | --- |
| "Holidays" had no Arabic form for none or for many (11 and more) | Both added: «لا أيام عطلة», «# يومَ عطلة»; one is now «يوم عطلة واحد» |
| "Projects" was «مشروعات» in 13 texts and «مشاريع» in 6 | «مشروعات» everywhere |
| "Agreement" was «العقد» in one text, «الاتفاق» in all others | «الاتفاق» |
| "Timesheet" was «سجل الساعات» in two texts and «سجل الوقت» in one | «سجل الساعات» |

The terms as used, for the native reviewer to confirm: organization «المؤسسة», project «مشروع / مشروعات», agreement «اتفاق / اتفاقية», proposal «عرض / عروض», client «عميل / عملاء», lead «عميل محتمل», opportunity «فرصة», deliverable «مُخرَج / مخرجات», leave «إجازة», approve «اعتماد» (an approval in the inbox «موافقة»), timesheet «سجل الساعات», two-factor «التحقق بخطوتين».

## 4. Screenshots

The browser tests compare 440 screenshots on each platform (macOS and Linux). A difference of up to 1% of a screen's pixels passed, so the sidebar's Expenses entry (S1.7c) never refreshed the older screenshots. The threshold is now **0.2%**, and every screenshot further apart than that was taken again: 105 on macOS and 100 on Linux, on 14 Dec 2026. Each was compared with its old copy: they show the navigation and header later slices added (Expenses and Insights in the sidebar, Home, the assistant's button) and an invoice's e-invoicing status; no page's own content changed.

## 5. What needs a person

| Check | Who | Material |
| --- | --- | --- |
| Screen-reader pass of J1, J5, J6, J7, J12 in English and Arabic | Anyone, with VoiceOver on macOS (Cmd+F5) and Safari, or on an iPhone for J5 and J7 | For each page: the title is read first; every button and field says what it is; a dialog says its title when it opens; a form's error is read when it appears; Arabic is read with the Arabic voice |
| Native Arabic review of every text | A native Arabic speaker who knows agency work | `python3 tools/i18n/review_sheet.py` writes `.local/i18n/arabic-review.csv`: 2,256 texts, English beside Arabic, with a column for corrections. The terms above first |
| The Arabic screenshots | The product owner, with the release sign-off (DoD-11) | `frontend/e2e/tests/__screenshots__/*/*/*-ar-*.png` |
