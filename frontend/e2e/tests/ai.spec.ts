/**
 * S1.11 part 1: the AI assistant (FR-AI-01, FR-AI-03; S-14 panel, S-74 settings). Screens as Nile Creative's owner,
 * where AI stays off: the settings page and the panel explaining how to turn it on, in EN/AR x light/dark x
 * desktop/mobile (axe). The journey in Lotus Agency: the Owner reads the disclosure and turns AI on, asks a question
 * and gets a fact that links to its source, asks for a change and confirms the proposal (part 2), dismisses another,
 * opens the conversation again from the earlier ones and forgets it, reaches the monthly limit, and turns AI off
 * again, in English and, in Lotus's twin, in Arabic (S1.13 part 5d). The browser-test stack runs the rehearsal model (no model: it reads the home's figures and states the first
 * one; asked to make something urgent, it proposes the first open task that is not urgent as urgent, or a new urgent
 * task when there is none, as in Lotus Agency).
 */
import { expect, test, type Page } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { LOCALES, lotusStateOf, OWNER_STATE, SEED_DAY_HEADERS, SEED_NOW, THEMES } from '../support/seed';
import { escape, pattern, text } from '../support/text';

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

async function settings(page: Page, t: (key: string) => string): Promise<void> {
  await page.goto('/settings/ai');
  await expect(page.getByRole('heading', { name: t('aiSettings.title'), level: 1 })).toBeVisible();
}

/** The questions the Owner asks. The rehearsal model proposes a change when a question says "urgent" ("عاجل"). */
const QUESTIONS = {
  en: {
    first: 'What should I look at first?',
    urgent: 'Make my most pressing task urgent.',
    next: 'And make the next one urgent.',
  },
  ar: { first: 'بماذا أبدأ؟', urgent: 'اجعل أكثر مهامي إلحاحًا عاجلة.', next: 'واجعل التالية عاجلة أيضًا.' },
} as const;

for (const locale of LOCALES) {
  test(`the Owner turns AI on, asks, reaches the limit and turns it off (Lotus Agency) ${locale}`, async ({
    browser,
  }, info) => {
    test.skip(info.project.name !== 'desktop', 'one run: it changes data');
    const t = (key: string, values: Record<string, string | number> = {}) => text(locale, key, values);
    const asked = QUESTIONS[locale];
    const proposalName = new RegExp(
      `^(${[t('ai.proposal.change_task', { name: '' }), t('ai.proposal.create_task', { name: '' })]
        .map((s) => escape(s.replace(/[«“”»]/g, '').trim()))
        .join('|')})`,
    );
    const context = await browser.newContext({ ...atSeedDay, storageState: lotusStateOf('owner', locale) });
    const page = await context.newPage();
    await page.clock.setFixedTime(SEED_NOW);
    await prefer(page, locale, 'light');

    await page.goto('/');
    await page
      .getByRole('button', { name: t('ai.ask') })
      .first()
      .click();
    const panel = page.getByRole('dialog', { name: t('ai.title') });
    await expect(panel.getByText(t('ai.off.title'))).toBeVisible();
    await panel.getByRole('link', { name: t('ai.off.settings') }).click();
    await expect(page.getByRole('heading', { name: t('aiSettings.title'), level: 1 })).toBeVisible();

    // Turning it on needs the disclosure accepted.
    await page.getByLabel(t('aiSettings.enabled')).check();
    await expect(page.getByRole('heading', { name: t('aiSettings.disclosure') })).toBeVisible();
    await expect(page.getByText(t('aiSettings.localHint'))).toBeVisible();
    await expect(page.getByLabel(t('aiSettings.claude'))).toBeDisabled(); // no key on this server
    const save = page.getByRole('button', { name: t('common.save') });
    await expect(save).toBeDisabled();
    await page.getByLabel(t('aiSettings.accept')).check();
    await expectDirection(page, locale);
    await expectAccessible(page);
    await save.click();
    await expect(page.getByText(t('aiSettings.saved'))).toBeVisible();
    await expect(page.getByText(new RegExp(`^${escape(t('aiSettings.on'))}`))).toBeVisible();

    // A question: the answer states a figure and links to where it comes from.
    const source = page.getByRole('link', { name: pattern(locale, 'ai.source', { id: 'S1' }) });
    await page
      .getByRole('banner')
      .getByRole('button', { name: t('ai.ask') })
      .click();
    await panel.getByLabel(t('ai.question')).fill(asked.first);
    await panel.getByRole('button', { name: t('ai.send'), exact: true }).click();
    await expect(panel.getByRole('heading', { name: t('ai.facts') })).toBeVisible();
    await expect(source).toBeVisible();
    await expect(panel.getByText(pattern(locale, 'ai.used'))).toBeVisible();
    await expectAccessible(page);
    await source.click();
    await expect(page).toHaveURL(/\/$/);

    // A change: the assistant prepares it, nothing changes until the Owner confirms, then it is done with their rights.
    await page
      .getByRole('banner')
      .getByRole('button', { name: t('ai.ask') })
      .click();
    await expect(panel.getByRole('heading', { name: t('ai.facts') })).toBeVisible(); // following a source kept it
    await panel.getByLabel(t('ai.question')).fill(asked.urgent);
    await panel.getByRole('button', { name: t('ai.send'), exact: true }).click();
    const proposal = panel.getByRole('region', { name: proposalName }).first();
    await expect(proposal.getByText(t('ai.proposal.heading'))).toBeVisible();
    await expect(proposal.getByRole('definition').getByText(t('task.priority.urgent'), { exact: true })).toBeVisible();
    await expect(proposal.getByText(pattern(locale, 'ai.proposal.expires'))).toBeVisible();
    await expectAccessible(page);
    await proposal.getByRole('button', { name: t('ai.proposal.confirm') }).click();
    await expect(proposal.getByText(t('ai.proposal.done'))).toBeVisible();
    await expect(proposal.getByRole('button', { name: t('ai.proposal.confirm') })).toHaveCount(0);

    // Another one, dismissed: nothing changes.
    await panel.getByLabel(t('ai.question')).fill(asked.next);
    await panel.getByRole('button', { name: t('ai.send'), exact: true }).click();
    const second = panel.getByRole('region', { name: proposalName }).last();
    await expect(second.getByRole('button', { name: t('ai.proposal.dismiss') })).toBeVisible();
    await second.getByRole('button', { name: t('ai.proposal.dismiss') }).click();
    await expect(second.getByText(t('ai.proposal.dismissed'))).toBeVisible();

    // The confirmed change is on the task.
    await proposal.getByRole('link', { name: t('ai.proposal.open') }).click();
    await expect(page).toHaveURL(/\/tasks\//);
    await expect(page.getByText(t('task.priority.urgent')).first()).toBeVisible();

    // Earlier conversations: a new one lists the last, which opens again as it was, and can be forgotten.
    await page
      .getByRole('banner')
      .getByRole('button', { name: t('ai.ask') })
      .click();
    await panel.getByRole('button', { name: t('ai.new') }).click();
    const earlier = panel.getByRole('region', { name: t('ai.earlier.title') });
    await earlier.getByRole('button', { name: new RegExp(`^${escape(asked.first)}`) }).click();
    await expect(panel.getByText(asked.urgent)).toBeVisible();
    await expect(panel.getByText(t('ai.proposal.done'))).toBeVisible();
    await panel.getByRole('button', { name: t('ai.new') }).click();
    await expectAccessible(page);
    await earlier.getByRole('button', { name: t('ai.earlier.forgetOne', { title: asked.first }) }).click();
    await expect(earlier.getByText(pattern(locale, 'ai.earlier.confirm'))).toBeVisible();
    await earlier.getByRole('button', { name: t('ai.earlier.forget'), exact: true }).click();
    await expect(earlier).toHaveCount(0);
    await page.keyboard.press('Escape');

    // At the monthly limit, asking stops with the date it opens again.
    await settings(page, t);
    await page.getByLabel(t('aiSettings.cap')).fill('0');
    await page.getByRole('button', { name: t('common.save') }).click();
    await expect(page.getByText(t('aiSettings.saved'))).toBeVisible();
    await page
      .getByRole('banner')
      .getByRole('button', { name: t('ai.ask') })
      .click();
    await expect(panel.getByText(pattern(locale, 'ai.overCap'))).toBeVisible();
    await expect(panel.getByLabel(t('ai.question'))).toHaveCount(0);
    await page.keyboard.press('Escape');

    // Off again, as the seed left it.
    await settings(page, t);
    await page.getByLabel(t('aiSettings.cap')).fill('');
    await page.getByLabel(t('aiSettings.enabled')).uncheck();
    await page.getByRole('button', { name: t('common.save') }).click();
    await expect(page.getByText(new RegExp(`^${escape(t('aiSettings.off'))}`))).toBeVisible();
    await context.close();
  });
}
