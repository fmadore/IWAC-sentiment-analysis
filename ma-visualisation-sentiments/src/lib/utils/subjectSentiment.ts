/**
 * Sentiment by subject: how the articles catalogued under a subject are rated.
 *
 * Subjects come from the shared keyword file and describe the article, not a
 * rating, so the same join serves every model. A subject is an item-level tag:
 * an article under *Djihadisme* mentions it, and the rating is of the whole
 * article, never of its treatment of that subject. An article carries several
 * subjects and counts under each, so the rows overlap and cannot be summed.
 */

import type { Article, KeywordsPayload } from '#lib/types/data.js';
import { LOW_N_THRESHOLD } from '#lib/utils/stats.js';
import {
	getMeasureValue,
	summarizeMeasure,
	type MeasureSummary,
	type RankingMeasure
} from '#lib/utils/newspaperRanking.js';

export type SubjectOrder = 'mean' | 'spread' | 'count';

export interface SubjectRow {
	subject: string;
	/** The selected model's estimate over the articles on screen. */
	selected: MeasureSummary;
	/**
	 * Every panel model's mean over the same articles, in panel order. Null for
	 * a model that is not loaded or rated fewer than `LOW_N_THRESHOLD` of them.
	 */
	panel: Array<MeasureSummary | null>;
	/** Distance between the highest and lowest panel mean; null unless every model has one. */
	spread: number | null;
}

export interface SubjectSentiment {
	/** Ascending by the chosen order. */
	rows: SubjectRow[];
	/** Subjects the articles on screen carry that fell below the minimum. */
	excluded: number;
}

interface SubjectSentimentInput {
	/** The articles on screen, with the selected model's ratings. */
	articles: readonly Article[];
	/** One corpus per panel model, in panel order; undefined until loaded. */
	panel: ReadonlyArray<readonly Article[] | undefined>;
	keywords: KeywordsPayload;
	measure: RankingMeasure;
	/** Minimum articles the selected model rated for a subject to be plotted. */
	minArticles: number;
	order: SubjectOrder;
}

/** Each subject index → the positions in `ids` of the articles that carry it. */
function positionsBySubject(ids: readonly string[], keywords: KeywordsPayload) {
	const positions = new Map<number, number[]>();
	ids.forEach((id, position) => {
		for (const subject of keywords.articles[id]?.[0] ?? []) {
			const list = positions.get(subject);
			if (list) list.push(position);
			else positions.set(subject, [position]);
		}
	});
	return positions;
}

function summarizeAt(
	values: ReadonlyArray<number | null>,
	positions: readonly number[],
	measure: RankingMeasure,
	minArticles: number
): MeasureSummary | null {
	const rated: number[] = [];
	for (const position of positions) {
		const value = values[position];
		if (value !== null) rated.push(value);
	}
	return rated.length > 0 && rated.length >= minArticles ? summarizeMeasure(rated, measure) : null;
}

export function subjectSentiment({
	articles,
	panel,
	keywords,
	measure,
	minArticles,
	order
}: SubjectSentimentInput): SubjectSentiment {
	const ids = articles.map((article) => String(article['o:id']));
	const selectedValues = articles.map((article) => getMeasureValue(article, measure));
	const panelValues = panel.map((corpus) => {
		if (!corpus) return null;
		const byId = new Map(corpus.map((article) => [String(article['o:id']), article]));
		return ids.map((id) => {
			const article = byId.get(id);
			return article ? getMeasureValue(article, measure) : null;
		});
	});

	const rows: SubjectRow[] = [];
	let excluded = 0;
	for (const [subject, positions] of positionsBySubject(ids, keywords)) {
		const selected = summarizeAt(selectedValues, positions, measure, minArticles);
		if (!selected) {
			excluded++;
			continue;
		}
		const summaries = panelValues.map((values) =>
			values ? summarizeAt(values, positions, measure, LOW_N_THRESHOLD) : null
		);
		const means = summaries.flatMap((summary) => (summary ? [summary.mean] : []));
		rows.push({
			subject: keywords.subjects[subject],
			selected,
			panel: summaries,
			spread:
				means.length > 1 && means.length === panel.length
					? Math.max(...means) - Math.min(...means)
					: null
		});
	}

	const key: Record<SubjectOrder, (row: SubjectRow) => number> = {
		mean: (row) => row.selected.mean,
		spread: (row) => row.spread ?? -1,
		count: (row) => row.selected.n
	};
	rows.sort((a, b) => key[order](a) - key[order](b) || a.subject.localeCompare(b.subject, 'fr'));
	return { rows, excluded };
}

/**
 * The rows a short chart shows: both ends of the scale when ordered by mean,
 * the largest values otherwise. Rows arrive ascending and stay so.
 */
export function shortSubjectList(
	rows: readonly SubjectRow[],
	order: SubjectOrder,
	limit: number
): SubjectRow[] {
	if (rows.length <= limit) return [...rows];
	if (order !== 'mean') return rows.slice(-limit);
	const half = Math.floor(limit / 2);
	return [...rows.slice(0, half), ...rows.slice(-(limit - half))];
}
