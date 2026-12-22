import { expect, test } from '@playwright/test';
import { SECOND_JUDGE_FILE, secondJudgePayload, serveSecondJudge } from './secondJudge';

/**
 * The second judge's report and the comparison, on synthetic verdicts: no real
 * file exists before the paid run. Counts below come from the published scores
 * (346 reversals, 45 of them Haiku's alone, 27 hidden from a Google judge).
 */
const ARBITER = '?view=arbiter&dataset=luna&lang=en';
const judgeButton = {
	published: 'Claude Opus 5',
	second: 'Gemini 4 Argon',
	both: 'Compare the two'
};

test('without a second judge the published view has no switch, and a link to it says so', async ({
	page
}) => {
	await page.route(`**/${SECOND_JUDGE_FILE}`, (route) => route.fulfill({ status: 404 }));
	const missed = page.waitForResponse(`**/${SECOND_JUDGE_FILE}`);
	await page.goto(ARBITER);
	await missed;
	await expect(page.getByRole('heading', { name: 'Panel arbiter', exact: true })).toBeVisible();
	await expect(page.getByRole('table', { name: /How often each model/ })).toBeVisible();
	await expect(page.getByRole('button', { name: judgeButton.both })).toHaveCount(0);

	await page.goto(`${ARBITER}&panelJudge=compare`);
	await expect(page.getByText('No second judge yet')).toBeVisible();
	await page.getByRole('button', { name: judgeButton.published }).click();
	await expect(page).not.toHaveURL(/panelJudge/);
	await expect(page.getByRole('table', { name: /How often each model/ })).toBeVisible();
});

test('a failed load of the second judge can be retried', async ({ page }) => {
	let fail = true;
	const body = JSON.stringify(secondJudgePayload());
	await page.route(`**/${SECOND_JUDGE_FILE}`, (route) =>
		fail ? route.fulfill({ status: 500 }) : route.fulfill({ contentType: 'application/json', body })
	);
	await page.goto(`${ARBITER}&panelJudge=second`);
	const retry = page.getByRole('button', { name: 'Retry' });
	await expect(retry).toBeVisible();
	fail = false;
	await retry.click();
	await expect(page.getByRole('table', { name: 'When one model stood alone' })).toBeVisible();
});

test('the second judge’s report describes its own frame, panel and recusal', async ({ page }) => {
	await serveSecondJudge(page);
	await page.goto(ARBITER);
	await page.getByRole('button', { name: judgeButton.second }).click();
	await expect(page).toHaveURL(/panelJudge=second/);

	await expect(page.getByText(/346 articles, 346 of them judged\. 301 of the 346/)).toBeVisible();
	await expect(page.getByText(/In 27 of the selected articles this judge was shown/)).toBeVisible();
	const dissent = page.getByRole('table', { name: 'When one model stood alone' });
	const haiku = dissent.getByRole('row', { name: /^Claude Haiku 5\.5/ });
	await expect(haiku.getByRole('cell').first()).toContainText('45');
	await expect(haiku).toContainText('38 negative, 7 positive');
	await expect(dissent.getByRole('row', { name: /^Gemma/ })).toContainText('withheld');

	// Haiku is judged here, under a letter; Gemma is the one compared afterwards.
	const rates = page.getByRole('table', { name: /How often each model/ });
	await expect(rates.getByRole('row', { name: /Haiku/ })).toContainText('Shown as');
	await expect(rates.getByRole('row', { name: /Gemma/ })).toContainText('not judged');
});

test('the comparison opens both verdicts on an article, and its link restores', async ({
	page
}) => {
	const errors: string[] = [];
	page.on('pageerror', (error) => errors.push(error.message));
	await serveSecondJudge(page);
	await page.goto(`${ARBITER}&panelJudge=compare`);

	await expect(page.getByText(/both judged 301 articles/)).toBeVisible();
	await expect(page.getByText(/judged 45 more articles alone/)).toBeVisible();
	await expect(page.getByRole('table', { name: /favour its own developer/ })).toBeVisible();

	const splits = page.getByRole('table', { name: 'Where the judges part' });
	await splits.getByRole('button').first().click();
	const dialog = page.getByRole('dialog');
	await expect(dialog.getByRole('table', { name: /own ratings/ })).toBeVisible();
	await expect(dialog.getByRole('region', { name: 'Arbiter verdict' })).toHaveCount(2);
	await expect(page).toHaveURL(/arbiterArticleId=/);

	await page.reload();
	await expect(page.getByRole('dialog').getByRole('region')).not.toHaveCount(0);
	expect(errors).toEqual([]);
});

test('the comparison fits a phone', async ({ page }) => {
	await page.setViewportSize({ width: 390, height: 844 });
	await serveSecondJudge(page);
	await page.goto(`${ARBITER}&panelJudge=compare`);
	// Cards rather than a table, so both ratings are on screen with the title.
	const card = page.getByRole('listitem').filter({ hasText: 'Opposite sides' }).first();
	await expect(card).toContainText(judgeButton.published);
	await expect(card).toContainText(judgeButton.second);
	const overflow = await page.evaluate(
		() => document.documentElement.scrollWidth - document.documentElement.clientWidth
	);
	expect(overflow).toBeLessThanOrEqual(0);
});
