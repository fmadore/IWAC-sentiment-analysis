/**
 * Renders the matrix through the app's own ECharts setup and reads the fills
 * back: the diagonal outline is a second heatmap series, and the visualMap
 * colours every heatmap it reaches, so whether the outline hides the cell it
 * frames is only visible in the output.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render } from '@testing-library/svelte';
import { use } from 'echarts/core';
import { SVGRenderer } from 'echarts/renderers';
import type { EChartsOption } from 'echarts';

const chart = vi.hoisted(() => ({ props: null as null | { options: unknown } }));
vi.mock('svelte-echarts', () => ({
	Chart: (_anchor: unknown, props: NonNullable<typeof chart.props>) => {
		chart.props = props;
	}
}));

import { buildConfusionMatrix } from '#lib/utils/agreement.js';
import { init } from '#lib/utils/echartsSetup.js';
import { chartColors, sequentialShareRamp } from '#lib/utils/chartTheme.js';
import AgreementMatrix from './AgreementMatrix.svelte';

afterEach(cleanup);

describe('AgreementMatrix', () => {
	it('outlines the diagonal without covering its shade', () => {
		const matrix = buildConfusionMatrix(
			[
				{ a: 'Positif', b: 'Positif' },
				{ a: 'Neutre', b: 'Neutre' }
			],
			['Positif', 'Neutre']
		);
		render(AgreementMatrix, {
			props: { matrix, dimension: 'polarity', modelAName: 'A', modelBName: 'B' }
		});

		use([SVGRenderer]);
		const instance = init(null, null, { renderer: 'svg', ssr: true, width: 600, height: 500 });
		instance.setOption({ ...(chart.props!.options as EChartsOption), animation: false });
		const paths = instance.renderToSVGString().match(/<path [^>]*>/g) ?? [];
		instance.dispose();

		const outlines = paths.filter(
			(path) =>
				path.includes(`stroke="${chartColors.chrome.accent}"`) && path.includes('stroke-width="2"')
		);
		expect(outlines).toHaveLength(2);
		for (const outline of outlines) expect(outline).toMatch(/fill="(none|transparent)"/);

		// Total agreement: both diagonal cells carry the top of the ramp.
		const [r, g, b] = [1, 3, 5].map((i) =>
			parseInt(sequentialShareRamp.at(-1)!.slice(i, i + 2), 16)
		);
		const top = paths.filter((path) => path.includes(`fill="rgb(${r},${g},${b})"`));
		expect(top).toHaveLength(2);
	});
});
