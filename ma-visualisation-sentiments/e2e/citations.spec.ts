import { expect, test, type Locator } from '@playwright/test';
import { readFileSync } from 'node:fs';

const panel = JSON.parse(readFileSync('static/data/iwac_arbiter_evaluations_v2.json', 'utf8'));
const panelId = String(panel.evaluations[0].article_id);

// The detail dialog is named by its <h2> title through aria-labelledby (the
// page keeps its one <h1>), so its accessible name is the article title.
const dialogTitle = (dialog: Locator) =>
	dialog.evaluate(
		(el) =>
			document.getElementById(el.getAttribute('aria-labelledby') ?? '')?.textContent?.trim() ?? ''
	);

test('panel detail links survive a slow arbiter load', async ({ page }) => {
	let release!: () => void;
	const gate = new Promise<void>((resolve) => (release = resolve));
	await page.route('**/iwac_arbiter_evaluations_v2.json', async (route) => {
		await gate;
		await route.continue();
	});
	await page.goto(`?view=arbiter&dataset=luna&lang=en&arbiterArticleId=${panelId}`);
	await expect(page.getByRole('heading', { name: 'Panel arbiter', exact: true })).toBeVisible();
	await expect(page).toHaveURL(new RegExp(`arbiterArticleId=${panelId}`));
	release();
	await expect(page.getByRole('dialog')).toBeVisible();
	await expect(page).not.toHaveURL(/pair=|compare=true/);
	await page.reload();
	await expect(page.getByRole('dialog')).toBeVisible();
	await expect(page).toHaveURL(new RegExp(`arbiterArticleId=${panelId}`));
});

test('panel article selection has a copyable URL, fresh-load identity and browser history', async ({
	page,
	context
}, testInfo) => {
	await context.grantPermissions(['clipboard-read', 'clipboard-write']);
	await page.goto('?view=arbiter&dataset=luna&lang=en&panelSort=title&panelPage=2');
	// The row opens through the real button in its title cell; the <tr> keeps
	// its row semantics and carries no role.
	const row = page
		.locator('tbody')
		.getByRole('button', { name: /^View the article and the verdict:/ })
		.first();
	await row.click();
	const dialog = page.getByRole('dialog');
	await expect(dialog).toBeVisible();
	await expect(page).toHaveURL(/arbiterArticleId=/);
	const title = await dialogTitle(dialog);
	await dialog.getByRole('button', { name: 'Copy link to this analysis' }).click();
	const copied = await page.evaluate(() => navigator.clipboard.readText());
	expect(new URL(copied).searchParams.get('panelPage')).toBe('2');
	const shared = await context.newPage();
	await shared.goto(copied);
	await expect(shared.getByRole('dialog')).toHaveAccessibleName(title);
	await shared.close();
	await page.screenshot({ path: testInfo.outputPath('panel-detail-desktop.png') });
	await page.setViewportSize({ width: 390, height: 844 });
	await expect
		.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
		.toBe(true);
	await page.screenshot({ path: testInfo.outputPath('panel-detail-mobile.png') });
	await page.goBack();
	await expect(dialog).toHaveCount(0);
	await expect(page).toHaveURL(/panelPage=2/);
	await page.goForward();
	await expect(dialog).toHaveAccessibleName(title);
	await page.keyboard.press('Escape');
	await expect(dialog).toHaveCount(0);
	await expect(page).not.toHaveURL(/arbiterArticleId=/);
});

test('archived arbiter details preserve their pair and dimension', async ({ page }) => {
	await page.goto('?view=arbiter&pair=gemini-mistral&lang=en&arbiterDimension=centrality');
	await page
		.locator('tbody')
		.getByRole('button', { name: /View article details/ })
		.first()
		.click();
	const dialog = page.getByRole('dialog');
	await expect(dialog).toBeVisible();
	await expect(page).toHaveURL(/arbiterArticleId=/);
	const title = await dialogTitle(dialog);
	await page.reload();
	await expect(dialog).toHaveAccessibleName(title);
	await expect(page).toHaveURL(/pair=gemini-mistral/);
	await expect(page).toHaveURL(/arbiterDimension=centrality/);
});

test('comparison details keep facets and survive loading without compare=true', async ({
	page
}) => {
	await page.goto(
		'?view=comparison&pair=luna-gemma&lang=en&countries=Togo&dimensions=polarity&excludeNA=false&comparisonSort=date'
	);
	await page
		.locator('.comparison-table-wrapper tbody')
		.getByRole('button', { name: /View comparison/ })
		.first()
		.click();
	await expect(page.getByRole('dialog')).toBeVisible();
	await expect(page).toHaveURL(/comparisonArticleId=/);
	const url = new URL(page.url());
	url.searchParams.delete('compare');
	await page.goto(url.href);
	await expect(page.getByRole('dialog')).toBeVisible({ timeout: 15_000 });
	await expect(page).toHaveURL(/countries=Togo/);
	await expect(page).toHaveURL(/dimensions=polarity/);
	await page.keyboard.press('Escape');
	await expect(page).not.toHaveURL(/comparisonArticleId=/);
	await expect(page).toHaveURL(/comparisonSort=date/);
});

test('table pagination, sorting and detail background survive reload and history', async ({
	page
}) => {
	// Data-coupled: page 3 at 25 rows needs at least 51 Togo articles in the
	// published base. A corpus change that drops below that breaks this test,
	// not the feature.
	await page.goto(
		'?view=table&dataset=gemma&lang=en&countries=Togo&tablePage=3&tableSize=25&tableSort=date&tableOrder=desc'
	);
	const first = page.getByRole('button', { name: /View article details for/ }).first();
	const title = await first.getAttribute('aria-label');
	await first.click();
	await expect(page).toHaveURL(/articleId=/);
	await page.reload();
	await expect(page.getByRole('dialog')).toBeVisible();
	await page.keyboard.press('Escape');
	await expect(first).toHaveAttribute('aria-label', title!);
	await expect(page).toHaveURL(/tablePage=3/);
	await page.getByRole('button', { name: 'Togo', exact: true }).click();
	await expect(page).not.toHaveURL(/tablePage=|countries=/);
	await page.goBack();
	await expect(page).toHaveURL(/tablePage=3/);
	await expect(first).toHaveAttribute('aria-label', title!);
});

for (const [view, query, selector, attribute, value] of [
	[
		'charts',
		'polarityChart=pie&polarityGrouping=journal&subjectivityChart=pie',
		'button:has-text("By newspaper")',
		'aria-pressed',
		'true'
	],
	[
		'trends',
		'polarityTrend=share&subjectivityTrend=share',
		'button:has-text("Share")',
		'aria-pressed',
		'true'
	],
	['seasonality', 'seasonalityChart=bar', 'button:has-text("Bars")', 'aria-pressed', 'true'],
	// Scoped to the toggle: the navigation also has a "Centrality by country" button.
	[
		'ranking',
		'rankingMeasure=centrality',
		'.chart-type-toggle button:has-text("Centrality")',
		'aria-pressed',
		'true'
	],
	[
		'extremes',
		'category=centrality_very_central&keywordType=spatial&topN=25',
		'button:has-text("Places")',
		'aria-pressed',
		'true'
	]
]) {
	test(`${view} controls are restored from a citable URL`, async ({ page }) => {
		await page.goto(`?view=${view}&dataset=luna&lang=en&${query}`);
		await expect(page.locator(selector).first()).toHaveAttribute(attribute, value);
		await page.reload();
		await expect(page.locator(selector).first()).toHaveAttribute(attribute, value);
		for (const [key, value] of new URLSearchParams(query))
			expect(new URL(page.url()).searchParams.get(key)).toBe(value);
	});
}

test('every ranking measure restores its pressed toggle from a citable URL', async ({ page }) => {
	// The three means predate the share measures; their links must keep working,
	// and no URL value may press more than one button across the two groups.
	for (const [measure, label] of [
		['polarity', 'Polarity'],
		['subjectivity', 'Subjectivity'],
		['centrality', 'Centrality'],
		['positive', 'Share positive'],
		['negative', 'Share negative'],
		['net', 'Net share (positive − negative)']
	]) {
		await page.goto(`?view=ranking&dataset=luna&lang=en&rankingMeasure=${measure}`);
		const toggles = page.locator('.chart-type-toggle button');
		await expect(toggles.filter({ hasText: label }).first()).toHaveAttribute(
			'aria-pressed',
			'true'
		);
		await expect(page.locator('.chart-type-toggle button[aria-pressed="true"]')).toHaveCount(1);
		if (measure === 'polarity')
			expect(new URL(page.url()).searchParams.has('rankingMeasure')).toBe(false);
		else expect(new URL(page.url()).searchParams.get('rankingMeasure')).toBe(measure);
	}
});

test('chart interactions round-trip and clearing them follows browser history', async ({
	page
}) => {
	const chartState = JSON.stringify({ 'polarity-trend': { hidden: [0], zoom: [20, 80] } });
	await page.goto('?view=trends&dataset=luna&lang=en&chartState=' + encodeURIComponent(chartState));
	await expect(page.locator('canvas').first()).toBeVisible();
	await page.reload();
	await expect(page.locator('canvas').first()).toBeVisible();
	expect(JSON.parse(new URL(page.url()).searchParams.get('chartState')!)).toEqual(
		JSON.parse(chartState)
	);
	await page.locator('button:has-text("Share")').first().click();
	await expect(page).toHaveURL(/polarityTrend=share/);
	await page.goBack();
	await expect(page).not.toHaveURL(/polarityTrend=/);
	expect(JSON.parse(new URL(page.url()).searchParams.get('chartState')!)).toEqual(
		JSON.parse(chartState)
	);
});

test('missing detail IDs remain explicit and recoverable', async ({ page }) => {
	for (const query of [
		'view=table&dataset=luna&articleId=99999999',
		'view=comparison&pair=luna-gemma&comparisonArticleId=99999999',
		'view=arbiter&dataset=luna&arbiterArticleId=99999999'
	]) {
		await page.goto('?' + query + '&lang=en');
		await expect(page.getByRole('alert')).toContainText('not available in the selected analysis');
		await expect(page).toHaveURL(/ArticleId=99999999|articleId=99999999/);
		await page.getByRole('button', { name: 'Return to the analysis' }).click();
		await expect(page.getByRole('alert')).toHaveCount(0);
		await expect(page).not.toHaveURL(/99999999/);
	}
});

test('canonical metadata retains the complete analysis state', async ({ page }) => {
	await page.goto(`?view=arbiter&dataset=luna&arbiterArticleId=${panelId}&lang=en`);
	await expect(page.getByRole('dialog')).toBeVisible();
	const canonical = page.locator('link[rel="canonical"]');
	await expect(canonical).toHaveAttribute('href', new RegExp(`arbiterArticleId=${panelId}`));
	await expect(canonical).toHaveAttribute('href', /dataset=luna/);
	await expect(page.locator('meta[property="og:url"]')).toHaveAttribute(
		'content',
		(await canonical.getAttribute('href')) ?? ''
	);
});

test('panel model reasoning reopens and loads from its URL', async ({ page }) => {
	await page.goto(`?view=arbiter&dataset=luna&arbiterArticleId=${panelId}&lang=en&reasoning=true`);
	const dialog = page.getByRole('dialog');
	await expect(dialog.getByRole('button', { name: 'Hide the models’ reasoning' })).toBeVisible();
	await expect(dialog.locator('blockquote.justification').first()).toBeVisible({ timeout: 15_000 });
	await page.reload();
	await expect(dialog.locator('blockquote.justification').first()).toBeVisible({ timeout: 15_000 });
	await dialog.getByRole('button', { name: 'Hide the models’ reasoning' }).click();
	await expect(page).not.toHaveURL(/reasoning=/);
	await page.goBack();
	await expect(dialog.getByRole('button', { name: 'Hide the models’ reasoning' })).toBeVisible();
});

test('methodology prompt is a shareable detail', async ({ page }) => {
	await page.goto('?view=charts&dataset=gemma&lang=en&prompt=true');
	await expect(page.getByRole('dialog')).toBeVisible();
	await page.reload();
	await expect(page.getByRole('dialog')).toBeVisible();
	await page
		.getByRole('dialog')
		.getByRole('button', { name: 'Close', exact: true })
		.first()
		.click();
	await expect(page).not.toHaveURL(/prompt=/);
});

test('methodology prompt closes on Escape and returns focus to its opener', async ({ page }) => {
	await page.goto('?view=charts&dataset=gemma&lang=en');
	await expect(page.getByRole('dialog')).toHaveCount(0);
	// The opener sits in the methodology card's "Method and models" accordion,
	// both collapsed on load.
	await page.getByRole('button', { name: 'Analysis methodology', exact: true }).click();
	const accordion = page.getByRole('button', { name: 'Method and models', exact: true });
	if ((await accordion.getAttribute('aria-expanded')) !== 'true') await accordion.click();
	const opener = page.getByRole('button', { name: 'View full prompt', exact: true });
	await expect(opener).toBeVisible();
	await opener.click();
	await expect(page).toHaveURL(/prompt=true/);
	const dialog = page.getByRole('dialog');
	await expect(dialog).toBeVisible();
	// Native showModal() moves focus into the dialog.
	await expect
		.poll(() => dialog.evaluate((node) => node.contains(document.activeElement)))
		.toBe(true);
	await page.keyboard.press('Escape');
	await expect(dialog).toHaveCount(0);
	await expect(page).not.toHaveURL(/prompt=/);
	await expect(opener).toBeFocused();
});

test('map place, dimension and camera restore together', async ({ page }) => {
	// Data-coupled: place id 269 must be Abidjan in the published
	// iwac_places.json registry. Ids come from the upstream Omeka records, so a
	// re-export that renumbers places breaks this test, not the feature.
	await page.goto(
		'?view=map&dataset=luna&lang=en&placeId=269&mapDimension=centrality&mapCamera=-4,5.35,5'
	);
	await expect(page.locator('.place-popup h3')).toHaveText('Abidjan', { timeout: 15_000 });
	await expect(page.getByRole('tab', { name: 'Centrality', exact: true })).toHaveAttribute(
		'aria-selected',
		'true'
	);
	await page.reload();
	await expect(page.locator('.place-popup h3')).toHaveText('Abidjan', { timeout: 15_000 });
	await expect(page).toHaveURL(/mapCamera=-4%2C5.35%2C5/);
	await page.locator('.maplibregl-popup-close-button').click();
	await expect(page).not.toHaveURL(/placeId=/);
	await page.goBack();
	await expect(page.locator('.place-popup h3')).toHaveText('Abidjan');
});

test('the map survives its own camera events and switches place in one click', async ({ page }) => {
	// maplibre-gl 6.19 broke the Svelte wrapper on the first `move` after `load`:
	// the popup had already rendered, so a test that only looked for it passed
	// while every visitor got the error page. Wait for the map to be ready, then
	// require a camera change to complete.
	const errors: string[] = [];
	page.on('pageerror', (error) => errors.push(error.message));
	await page.goto('?view=map&dataset=luna&lang=en&placeId=269&mapCamera=-4,5.35,5');
	await expect(page.locator('#map-panel')).toHaveAttribute('data-map-ready', 'true', {
		timeout: 30_000
	});
	await page.getByRole('button', { name: 'Zoom in' }).click();
	await expect(page).toHaveURL(/mapCamera=-4[^&]*%2C6\.000/);
	await expect(page.getByRole('heading', { level: 1, name: 'Map', exact: true })).toBeVisible();

	const canvas = page.locator('.maplibregl-canvas');
	const box = (await canvas.boundingBox())!;
	const popup = page.locator('.place-popup h3');
	await expect(popup).toHaveText('Abidjan');
	// Find another bubble by the pointer cursor the hover handler sets.
	let found = false;
	for (let x = 60; x < box.width - 60 && !found; x += 24) {
		for (let y = 60; y < box.height - 40 && !found; y += 24) {
			if (Math.hypot(x - box.width / 2, y - box.height / 2) < 200) continue;
			await page.mouse.move(box.x + x, box.y + y);
			found = (await canvas.evaluate((el) => el.style.cursor)) === 'pointer';
		}
	}
	expect(found).toBe(true);
	await page.mouse.down();
	await page.mouse.up();
	await expect(popup).toBeVisible();
	await expect(popup).not.toHaveText('Abidjan');
	expect(errors).toEqual([]);
});

test('a zoom drag costs one step of Back, not one per frame', async ({ page }) => {
	await page.goto('?view=volume&dataset=luna&lang=en');
	const chart = page.locator('.chart-container canvas').first();
	await expect(chart).toBeVisible();
	await page.waitForTimeout(1200); // The entry animation must finish before the slider answers.
	await chart.scrollIntoViewIfNeeded();
	const box = (await chart.boundingBox())!;
	const before = await page.evaluate(() => history.length);
	// Drag the slider's right handle; its exact place depends on the axis labels.
	const y = box.y + box.height - 20;
	for (let x = box.x + box.width * 0.98; x > box.x + box.width * 0.9; x -= 4) {
		await page.mouse.move(x, y);
		await page.mouse.down();
		for (let step = 1; step <= 15; step++) {
			await page.mouse.move(x - step * 12, y);
			await page.waitForTimeout(30);
		}
		await page.mouse.up();
		await page.waitForTimeout(400);
		if (page.url().includes('chartState=')) break;
	}
	await expect(page).toHaveURL(/chartState=/);
	expect((await page.evaluate(() => history.length)) - before).toBe(1);
});

test('an out-of-range page is corrected without trapping Back', async ({ page }) => {
	await page.goto('?view=charts&dataset=luna&lang=en');
	await expect(page.locator('canvas').first()).toBeVisible();
	await page.goto('?view=table&dataset=luna&lang=en&countries=Togo&tablePage=9999');
	await expect(page).toHaveURL(/tablePage=(?!9999)\d+/);
	await page.goBack();
	await expect(page).toHaveURL(/view=charts/);
});
