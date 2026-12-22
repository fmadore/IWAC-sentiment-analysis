/**
 * A synthetic second-judge file for the browser tests.
 *
 * No real one exists until the paid run has been made, and inventing verdicts
 * in `static/data` would publish them. So the tests build one here and serve
 * it over the network: the articles, the panels and every count in
 * `metadata.selection` are computed from the published scores exactly as
 * `arbiter-evaluation-v2-second-judge.py` does, and only the judge's ratings
 * are made up, deterministically, and labelled as such in their prose.
 */
import { readFileSync } from 'node:fs';
import type { Page } from '@playwright/test';

type Scores = {
	polarite: string | null;
	centralite_islam_musulmans: string | null;
	subjectivite_score: number | null;
};

const read = (path: string) => JSON.parse(readFileSync(path, 'utf8'));
const contract = read('src/lib/data/sentiment-v2.json');
const published = read('static/data/iwac_arbiter_evaluations_v2.json');
const MODELS = Object.keys(contract.models);
const DEVELOPER = 'google';
const RECUSED = MODELS.filter((id) => contract.models[id].developer === DEVELOPER);
const PANEL = MODELS.filter((id) => !RECUSED.includes(id));
const PUBLISHED_PANEL: string[] = published.metadata.models;
const POLARITY: Record<string, number> = contract.scales.polarity.scores;
const CENTRALITY: Record<string, number> = contract.scales.centrality.scores;
const LABELS = ['Très négatif', 'Négatif', 'Neutre', 'Positif', 'Très positif'];

export const SECOND_JUDGE_FILE = 'iwac_arbiter_evaluations_v2_gemini-4-carbon.json';

function spreadOf(analyses: Scores[]) {
	const range = (values: number[]) => Math.max(...values) - Math.min(...values);
	const polarity = range(analyses.map((a) => POLARITY[a.polarite!]));
	const centrality = range(analyses.map((a) => CENTRALITY[a.centralite_islam_musulmans!]));
	const rated = analyses.map((a) => a.subjectivite_score);
	const subjectivity = rated.includes(null) ? 0 : range(rated as number[]);
	return {
		polarity_spread: polarity,
		subjectivity_spread: subjectivity,
		centrality_spread: centrality,
		total_spread: polarity + subjectivity + centrality,
		has_significant_spread: Math.max(polarity, subjectivity, centrality) >= 3
	};
}

export function secondJudgePayload() {
	const sentiments = Object.fromEntries(
		MODELS.map((id) => [id, read(`static/data/iwac_sentiment_${id}.json`).sentiments])
	) as Record<string, Record<string, Scores | null>>;
	const excluded = (a: Scores | null | undefined) =>
		!a?.polarite ||
		!a.centralite_islam_musulmans ||
		contract.scales.polarity.nonComparable.includes(a.polarite) ||
		contract.scales.centrality.nonComparable.includes(a.centralite_islam_musulmans);
	const side = (id: string, model: string) => {
		const rank = POLARITY[sentiments[model][id]!.polarite!];
		return rank >= 4 ? 'positive' : rank <= 2 ? 'negative' : null;
	};
	const flips = (id: string, models: string[]) => {
		const sides = models.map((model) => side(id, model));
		return sides.includes('positive') && sides.includes('negative');
	};

	const evaluations = Object.keys(sentiments[MODELS[0]])
		.filter((id) => !MODELS.some((model) => excluded(sentiments[model][id])))
		.filter((id) => flips(id, MODELS))
		.map((id) => {
			const dissenters: Record<string, string> = {};
			for (const direction of ['positive', 'negative']) {
				const alone = MODELS.filter((model) => side(id, model) === direction);
				if (alone.length === 1) dissenters[alone[0]] = direction;
			}
			const analyses = (models: string[]) => models.map((model) => sentiments[model][id]!);
			// Invented, but stable: around the panel's middle rating, nudged by the id.
			const ranks = analyses(PANEL)
				.map((a) => POLARITY[a.polarite!])
				.sort((a, b) => a - b);
			const nudge = [0, 0, -1, 0, 1, 0, -1][Number(id) % 7];
			const rank = Math.min(5, Math.max(1, ranks[2] + nudge));
			const verdict = (score: string) => ({
				score,
				justification: 'Verdict synthétique de test.',
				preferred: 'multiple',
				verdict_explanation: 'Verdict synthétique de test.'
			});
			return {
				article_id: id,
				cache_fingerprint: Number(id).toString(16).padStart(64, '0'),
				spread: spreadOf(analyses(PANEL)),
				frame_spread: spreadOf(analyses(MODELS)),
				panel_valence_flip: flips(id, PANEL),
				flip_dissenters: dissenters,
				arbiter: {
					article_id: id,
					polarity: verdict(LABELS[rank - 1]),
					subjectivity: verdict(String(2 + (Number(id) % 4))),
					centrality: verdict(Number(id) % 3 ? 'Très central' : 'Central'),
					overall_winner: (['a', 'multiple', 'b', 'c', 'none', 'd', 'e'] as const)[Number(id) % 7],
					overall_explanation: 'Verdict synthétique de test.',
					confidence_level: (['high', 'medium', 'high', 'low'] as const)[Number(id) % 4],
					timestamp: '2026-12-22T00:00:00'
				}
			};
		});

	const only = evaluations.filter((row) => !flips(row.article_id, PUBLISHED_PANEL));
	// Which side the published judge's recused model stands on, alone.
	const recusedOnly = (direction: string) =>
		only.filter((row) =>
			MODELS.some((id) => !PUBLISHED_PANEL.includes(id) && row.flip_dissenters[id] === direction)
		).length;
	return {
		metadata: {
			...published.metadata,
			usage: {},
			arbiter_model: 'gemini-4-carbon',
			arbiter_name: 'Gemini Carbon',
			arbiter_developer: DEVELOPER,
			recused_models: RECUSED,
			models: PANEL,
			model_names: Object.fromEntries(PANEL.map((id) => [id, contract.models[id].displayName])),
			blind_permutation: Object.fromEntries(
				['a', 'b', 'c', 'd', 'e'].map((label, index) => [label, PANEL[(index + 3) % PANEL.length]])
			),
			selection: {
				arbiter_rule: 'valence',
				contract_arbiter_rule: contract.arbiter.eligibility.rule,
				frame: 'full',
				frame_models: MODELS,
				frame_articles: evaluations.length,
				frame_in_published_arbiter: evaluations.length - only.length,
				recused_only_articles: only.length,
				recused_only_sole_negative: recusedOnly('negative'),
				recused_only_sole_positive: recusedOnly('positive'),
				framed_articles: evaluations.length,
				selected_articles: evaluations.length,
				panel_flip_hidden: evaluations.filter((row) => !row.panel_valence_flip).length,
				limit: null
			},
			total_articles: evaluations.length,
			successful_evaluations: evaluations.length
		},
		evaluations
	};
}

/** Serve the synthetic file wherever the release manifest puts it. */
export async function serveSecondJudge(page: Page): Promise<void> {
	const body = JSON.stringify(secondJudgePayload());
	await page.route(`**/${SECOND_JUDGE_FILE}`, (route) =>
		route.fulfill({ contentType: 'application/json', body })
	);
}
