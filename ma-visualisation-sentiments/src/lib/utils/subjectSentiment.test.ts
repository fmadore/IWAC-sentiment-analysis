import { describe, expect, it } from 'vitest';
import type { Article, KeywordsPayload, PolarityValue } from '#lib/types/data.js';
import { shortSubjectList, subjectSentiment, type SubjectOrder } from './subjectSentiment';

function rated(id: number, polarite: PolarityValue | null): Article {
	return {
		'o:id': id,
		sentiment_analysis: polarite ? { polarite } : null
	} as Article;
}
const range = (from: number, to: number) => Array.from({ length: to - from }, (_, i) => from + i);

/** 40 articles on *Paix*, 40 on *Conflit*, the last ten of each on both, one on *Rare*. */
const keywords: KeywordsPayload = {
	subjects: ['Paix', 'Conflit', 'Rare'],
	spatial: [],
	articles: Object.fromEntries(
		range(0, 70).map((id) => [
			String(id),
			[[...(id < 40 ? [0] : []), ...(id >= 30 ? [1] : []), ...(id === 0 ? [2] : [])], []]
		])
	)
};
const corpus = (peace: PolarityValue | null, conflict: PolarityValue | null) =>
	range(0, 70).map((id) => rated(id, id < 40 ? peace : conflict));

const luna = corpus('Positif', 'Négatif');
const run = (panel: Array<Article[] | undefined>, order: SubjectOrder = 'mean', articles = luna) =>
	subjectSentiment({ articles, panel, keywords, measure: 'polarity', minArticles: 30, order });

describe('subjectSentiment', () => {
	it('counts an article under each of its subjects and leaves rare ones out', () => {
		const { rows, excluded } = run([luna]);
		expect(rows.map((row) => [row.subject, row.selected.n])).toEqual([
			['Conflit', 40],
			['Paix', 40]
		]);
		// Ten shared articles are positive, thirty are negative.
		expect(rows[0].selected.mean).toBeCloseTo(-0.5);
		expect(excluded).toBe(1);
	});

	it('gives every model over the same articles, whatever the order of its corpus', () => {
		const other = [...corpus('Très positif', 'Neutre')].reverse();
		const { rows } = run([luna, other]);
		expect(rows[1].panel.map((summary) => summary?.mean)).toEqual([1, 2]);
		expect(rows[1].spread).toBe(1);
		// Restricting the articles on screen restricts every model.
		const narrowed = run([luna, other], 'mean', luna.slice(0, 40));
		expect(narrowed.rows.map((row) => row.panel[1]?.n)).toEqual([40]);
	});

	it('withholds the gap until every model has a mean', () => {
		expect(run([luna, undefined]).rows[0].spread).toBeNull();
		const silentOnPeace = corpus(null, 'Neutre');
		const { rows } = run([luna, silentOnPeace]);
		expect(rows.find((row) => row.subject === 'Paix')).toMatchObject({
			panel: [{ mean: 1 }, null],
			spread: null
		});
	});

	it('orders by gap on request', () => {
		const other = corpus('Positif', 'Positif');
		expect(run([luna, other], 'spread').rows.map((row) => row.subject)).toEqual([
			'Paix',
			'Conflit'
		]);
	});
});

describe('shortSubjectList', () => {
	const rows = range(0, 10).map((n) => ({ subject: String(n) }) as never);
	const names = (order: SubjectOrder, limit: number) =>
		shortSubjectList(rows, order, limit).map((row) => row.subject);

	it('keeps both ends of the scale by mean, the largest otherwise, and the order given', () => {
		expect(names('mean', 4)).toEqual(['0', '1', '8', '9']);
		expect(names('spread', 4)).toEqual(['6', '7', '8', '9']);
		expect(names('mean', 30)).toHaveLength(10);
	});
});
