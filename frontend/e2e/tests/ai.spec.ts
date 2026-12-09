/**
 * S1.11 part 1: the AI assistant (FR-AI-01, FR-AI-03; S-14 panel, S-74 settings). Screens as Nile Creative's owner,
 * where AI stays off: the settings page and the panel explaining how to turn it on, in EN/AR x light/dark x
 * desktop/mobile (axe). The journey in Lotus Agency: the Owner reads the disclosure and turns AI on, asks a question
 * and gets a fact that links to its source, asks for a change and confirms the proposal (part 2), dismisses another,
 * opens the conversation again from the earlier ones and forgets it, reaches the monthly limit, and turns AI off
 * again. The browser-test stack runs the rehearsal model (no model: it reads the home's figures and states the first
 * one; asked to make something urgent, it proposes the first open task that is not urgent as urgent, or a new urgent
 * task when there is none, as in Lotus Agency).
 */
import { expect, test, type Page } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { LOCALES, LOTUS_STATE, OWNER_STATE, SEED_DAY_HEADERS, SEED_NOW, THEMES } from '../support/seed';

const atSeedDay = { timezoneId: 'Africa/Cairo', extraHTTPHeaders: SEED_DAY_HEADERS };
const TEXT = {
  en: { settings: 'AI assistant', ask: 'Ask AI', off: 'The AI assistant is off' },
  ar: { settings: 'مساعد الذكاء الاصطناعي', ask: 'اسأل الذكاء الاصطناعي', off: 'مساعد الذكاء الاصطناعي متوقف' },
} as const;

for (const locale of LOCALES) {
  for (const theme of THEMES) {
    test.describe(`ai ${locale} ${theme}`, () => {
      test.use({ ...atSeedDay, storageState: OWNER_STATE });

      test('settings and the panel while AI is off', async ({ page }) => {
        const text = TEXT[locale];
        await page.clock.setFixedTime(SEED_NOW);
        await prefer(page, locale, theme);
        await page.goto('/settings/ai');
        await expect(page.getByRole('heading', { name: text.settings, level: 1 })).toBeVisible();
        await expect(page.getByRole('table')).toBeVisible();
        await expectDirection(page, locale);
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`ai-settings-${locale}-${theme}.png`, { fullPage: true });

        await page.getByRole('banner').getByRole('button', { name: text.ask }).click();
        const panel = page.getByRole('dialog', { name: text.ask });
        await expect(panel.getByText(text.off)).toBeVisible();
        await expectAccessible(page);
        await expect(page).toHaveScreenshot(`ai-panel-off-${locale}-${theme}.png`);
      });

      test('an answer with sources and a proposal', async ({ page }) => {
        // The answer is stubbed so the screen is the same on every run; the journey below asks for real.
        const text = TEXT[locale];
        await page.clock.setFixedTime(SEED_NOW);
        await prefer(page, locale, theme);
        await page.route('**/api/v1/ai/status', (route) => route.fulfill({ json: STATUS }));
        await page.route('**/api/v1/ai/conversations', (route) =>
          route.request().method() === 'POST' ? route.fulfill({ status: 201, json: turn(locale) }) : route.continue(),
        );
        await page.goto('/');
        await page.getByRole('banner').getByRole('button', { name: text.ask }).click();
        const panel = page.getByRole('dialog', { name: text.ask });
        await panel.getByRole('textbox').fill(turn(locale).question);
        await panel.getByRole('textbox').press('Enter');
        await expect(panel.getByRole('region')).toBeVisible();
        await expectDirection(page, locale);
        await expectAccessible(page);
        await expect(page).toHaveScreenshot(`ai-answer-${locale}-${theme}.png`);
      });
    });
  }
}

const STATUS = { state: 'ready', provider: 'local', model: 'qwen3:8b', used: 3, cap: 40, resets_on: '2026-12-01' };

function turn(locale: 'en' | 'ar') {
  const ar = locale === 'ar';
  return {
    id: '00000000-0000-7000-8000-000000000001',
    conversation_id: '00000000-0000-7000-8000-000000000002',
    question: ar ? 'ما المهام المتأخرة؟ واجعل مراجعة النصوص عاجلة.' : 'What is late? And make the copy review urgent.',
    outcome: 'answered',
    answer: {
      facts: [
        {
          text: ar ? 'هناك ٣ مهام مفتوحة، منها مهمة واحدة متأخرة.' : 'There are 3 open tasks; 1 of them is late.',
          sources: ['S1'],
        },
        {
          text: ar ? 'أُعدّ اقتراح بجعل «مراجعة النصوص» عاجلة.' : 'I prepared making “Copy review” urgent.',
          sources: ['S2'],
        },
      ],
      calculations: [],
      predictions: [],
      recommendations: [
        { text: ar ? 'ابدأ بالمهمة المتأخرة اليوم.' : 'Start with the late task today.', sources: ['S1'] },
      ],
      not_found: '',
      left_out: 0,
    },
    sources: [
      { id: 'S1', tool: 'tasks', link: '/tasks' },
      { id: 'S2', tool: 'change_task', link: '/tasks' },
    ],
    proposals: [
      {
        id: '00000000-0000-7000-8000-000000000003',
        tool: 'change_task',
        subject: ar ? 'مراجعة النصوص' : 'Copy review',
        changes: [
          { field: 'priority', kind: 'priority', before: 'medium', after: 'urgent' },
          { field: 'due', kind: 'date', before: '', after: '2026-11-24' },
        ],
        status: 'proposed',
        error: '',
        link: '',
        expires_at: '2026-11-21T10:00:00+00:00',
      },
    ],
    created_at: '2026-11-20T10:00:00+00:00',
  };
}

async function settings(page: Page): Promise<void> {
  await page.goto('/settings/ai');
  await expect(page.getByRole('heading', { name: 'AI assistant', level: 1 })).toBeVisible();
}

test('the Owner turns AI on, asks, reaches the limit and turns it off (Lotus Agency)', async ({ browser }, info) => {
  test.skip(info.project.name !== 'desktop', 'one run: it changes data');
  const context = await browser.newContext({ ...atSeedDay, storageState: LOTUS_STATE });
  const page = await context.newPage();
  await page.clock.setFixedTime(SEED_NOW);
  await prefer(page, 'en', 'light');

  await page.goto('/');
  await page.getByRole('button', { name: 'Ask AI' }).first().click();
  const panel = page.getByRole('dialog', { name: 'Ask AI' });
  await expect(panel.getByText('The AI assistant is off')).toBeVisible();
  await panel.getByRole('link', { name: 'Open AI settings' }).click();
  await expect(page.getByRole('heading', { name: 'AI assistant', level: 1 })).toBeVisible();

  // Turning it on needs the disclosure accepted.
  await page.getByLabel('Turn on the AI assistant').check();
  await expect(page.getByRole('heading', { name: 'Before you turn it on' })).toBeVisible();
  await expect(page.getByText(/never leave this server/)).toBeVisible();
  await expect(page.getByLabel('Claude by Anthropic')).toBeDisabled(); // no key on this server
  const save = page.getByRole('button', { name: 'Save' });
  await expect(save).toBeDisabled();
  await page.getByLabel('I have read this and accept it').check();
  await expectAccessible(page);
  await save.click();
  await expect(page.getByText('Saved.')).toBeVisible();
  await expect(page.getByText(/^The assistant is on\./)).toBeVisible();

  // A question: the answer states a figure and links to where it comes from.
  await page.getByRole('banner').getByRole('button', { name: 'Ask AI' }).click();
  await panel.getByLabel('Your question').fill('What should I look at first?');
  await panel.getByRole('button', { name: 'Ask', exact: true }).click();
  await expect(panel.getByRole('heading', { name: 'Facts' })).toBeVisible();
  await expect(panel.getByRole('link', { name: 'Source S1: Home' })).toBeVisible();
  await expect(panel.getByText(/questions this month/)).toBeVisible();
  await expectAccessible(page);
  await panel.getByRole('link', { name: 'Source S1: Home' }).click();
  await expect(page).toHaveURL(/\/$/);

  // A change: the assistant prepares it, nothing changes until the Owner confirms, then it is done with their rights.
  await page.getByRole('banner').getByRole('button', { name: 'Ask AI' }).click();
  await expect(panel.getByRole('heading', { name: 'Facts' })).toBeVisible(); // following a source kept the conversation
  await panel.getByLabel('Your question').fill('Make my most pressing task urgent.');
  await panel.getByRole('button', { name: 'Ask', exact: true }).click();
  const proposal = panel.getByRole('region', { name: /^(Change the task|New task)/ }).first();
  await expect(proposal.getByText('Proposed: nothing changes until you confirm')).toBeVisible();
  await expect(proposal.getByRole('definition').getByText('Urgent', { exact: true })).toBeVisible();
  await expect(proposal.getByText(/^Confirm by/)).toBeVisible();
  await expectAccessible(page);
  await proposal.getByRole('button', { name: 'Confirm' }).click();
  await expect(proposal.getByText('Done.')).toBeVisible();
  await expect(proposal.getByRole('button', { name: 'Confirm' })).toHaveCount(0);

  // Another one, dismissed: nothing changes.
  await panel.getByLabel('Your question').fill('And make the next one urgent.');
  await panel.getByRole('button', { name: 'Ask', exact: true }).click();
  const second = panel.getByRole('region', { name: /^(Change the task|New task)/ }).last();
  await expect(second.getByRole('button', { name: 'Dismiss' })).toBeVisible();
  await second.getByRole('button', { name: 'Dismiss' }).click();
  await expect(second.getByText('Dismissed. Nothing was changed.')).toBeVisible();

  // The confirmed change is on the task.
  await proposal.getByRole('link', { name: 'Open' }).click();
  await expect(page).toHaveURL(/\/tasks\//);
  await expect(page.getByText('Urgent').first()).toBeVisible();

  // Earlier conversations: a new one lists the last, which opens again as it was, and can be forgotten.
  await page.getByRole('banner').getByRole('button', { name: 'Ask AI' }).click();
  await panel.getByRole('button', { name: 'New conversation' }).click();
  const earlier = panel.getByRole('region', { name: 'Earlier conversations' });
  await earlier.getByRole('button', { name: /^What should I look at first\?/ }).click();
  await expect(panel.getByText('Make my most pressing task urgent.')).toBeVisible();
  await expect(panel.getByText('Done.')).toBeVisible();
  await panel.getByRole('button', { name: 'New conversation' }).click();
  await expectAccessible(page);
  await earlier.getByRole('button', { name: 'Forget “What should I look at first?”' }).click();
  await expect(earlier.getByText(/changes already made stay/)).toBeVisible();
  await earlier.getByRole('button', { name: 'Forget', exact: true }).click();
  await expect(earlier).toHaveCount(0);
  await page.keyboard.press('Escape');

  // At the monthly limit, asking stops with the date it opens again.
  await settings(page);
  await page.getByLabel('Questions per month').fill('0');
  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText('Saved.')).toBeVisible();
  await page.getByRole('banner').getByRole('button', { name: 'Ask AI' }).click();
  await expect(panel.getByText(/Questions open again on/)).toBeVisible();
  await expect(panel.getByLabel('Your question')).toHaveCount(0);
  await page.keyboard.press('Escape');

  // Off again, as the seed left it.
  await settings(page);
  await page.getByLabel('Questions per month').fill('');
  await page.getByLabel('Turn on the AI assistant').uncheck();
  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText(/^The assistant is off\./)).toBeVisible();
  await context.close();
});
