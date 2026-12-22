/**
 * Types for extreme analysis data structures
 * Generation 2 derives this shape in the browser from the scores and the shared
 * keyword file; generation 1 reads it from the frozen extreme-analysis files.
 */

import type { DatasetId } from '#lib/domain/sentimentContract.js';

/**
 * Keyword frequency map where key is the keyword and value is the count
 */
export interface KeywordFrequency {
	[keyword: string]: number;
}

/**
 * Keywords organized by type (subject/spatial)
 */
export interface KeywordsByType {
	subject: KeywordFrequency;
	spatial: KeywordFrequency;
}

/**
 * Article information for extreme analysis
 */
export interface ExtremeArticle {
	id: string;
	title: string;
	country: string;
	newspaper: string;
	pub_date: string;
	subject_keywords: string[];
	spatial_keywords: string[];
}

/**
 * Analysis data for a single extreme category
 */
export interface ExtremeCategoryAnalysis {
	subject: KeywordFrequency;
	spatial: KeywordFrequency;
	articles: ExtremeArticle[];
}

/**
 * Statistics for extreme analysis
 */
export interface ExtremeStatistics {
	total_articles: number;
	subjectivity_high_count: number;
	subjectivity_low_count: number;
	polarity_very_negative_count: number;
	polarity_very_positive_count: number;
	centrality_very_central_count: number;
	centrality_not_central_count: number;
}

/**
 * Global facets information
 */
export interface GlobalFacets {
	countries: Record<string, number>;
	newspapers: Record<string, number>;
}

/**
 * Complete extreme analysis data structure
 */
export interface ExtremeAnalysisData {
	model: DatasetId;
	analysis: {
		subjectivity_extreme_high: ExtremeCategoryAnalysis;
		subjectivity_extreme_low: ExtremeCategoryAnalysis;
		polarity_very_negative: ExtremeCategoryAnalysis;
		polarity_very_positive: ExtremeCategoryAnalysis;
		centrality_very_central: ExtremeCategoryAnalysis;
		centrality_not_central: ExtremeCategoryAnalysis;
	};
	statistics: ExtremeStatistics;
	facets: GlobalFacets;
}

/**
 * Extreme category types
 */
export type ExtremeCategory =
	| 'subjectivity_extreme_high'
	| 'subjectivity_extreme_low'
	| 'polarity_very_negative'
	| 'polarity_very_positive'
	| 'centrality_very_central'
	| 'centrality_not_central';

/**
 * Keyword type
 */
export type KeywordType = 'subject' | 'spatial';

/**
 * Display configuration for extreme categories
 */
export interface ExtremeCategoryConfig {
	id: ExtremeCategory;
	labelKey: string;
	color: string;
	gradient: string;
	icon?: string;
}
