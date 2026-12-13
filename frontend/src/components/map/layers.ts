/** MapLibre layer definitions for the routes, checkpoints and HOS stops. */
import type { LayerProps } from 'react-map-gl/maplibre'

import { riskColorExpression } from '../../lib/mapData'
import {
  cellRadiusExpression,
  riskAtHourExpression,
  riskOpacity,
  riskStepColor,
} from '../../lib/timeline'

export const STOP_COLORS = { break: '#f9a825', rest: '#0b3d4f' } as const

type Filter = ['==' | '!=', ['get', string], string]

/** Matches features of the selected route (or none when nothing is selected). */
const onRoute = (op: '==' | '!=', routeId: string | null): Filter => [
  op,
  ['get', 'route'],
  routeId ?? '',
]

export function routeLayers(selected: string | null): LayerProps[] {
  return [
    {
      // Invisible and wide, so a thin route is easy to click or tap.
      id: 'routes-hit',
      type: 'line',
      layout: { 'line-join': 'round', 'line-cap': 'round' },
      paint: { 'line-color': '#000000', 'line-width': 18, 'line-opacity': 0 },
    },
    {
      id: 'routes-other',
      type: 'line',
      filter: onRoute('!=', selected),
      layout: { 'line-join': 'round', 'line-cap': 'round', 'line-sort-key': ['get', 'score'] },
      paint: {
        'line-color': riskColorExpression() as never,
        'line-width': ['interpolate', ['linear'], ['zoom'], 4, 2.5, 10, 5],
        'line-opacity': 0.5,
      },
    },
    {
      id: 'routes-selected-casing',
      type: 'line',
      filter: onRoute('==', selected),
      layout: { 'line-join': 'round', 'line-cap': 'round' },
      paint: {
        'line-color': '#ffffff',
        'line-width': ['interpolate', ['linear'], ['zoom'], 4, 8, 10, 13],
      },
    },
    {
      id: 'routes-selected',
      type: 'line',
      filter: onRoute('==', selected),
      layout: { 'line-join': 'round', 'line-cap': 'round', 'line-sort-key': ['get', 'score'] },
      paint: {
        'line-color': riskColorExpression() as never,
        'line-width': ['interpolate', ['linear'], ['zoom'], 4, 5, 10, 8],
      },
    },
  ]
}

export function checkpointLayer(selected: string | null): LayerProps {
  return {
    id: 'checkpoints',
    type: 'circle',
    filter: onRoute('==', selected),
    paint: {
      'circle-color': riskColorExpression() as never,
      'circle-radius': ['interpolate', ['linear'], ['zoom'], 4, 4, 10, 7],
      'circle-stroke-color': '#ffffff',
      'circle-stroke-width': 1.5,
    },
  }
}

export function stopLayer(selected: string | null): LayerProps {
  return {
    id: 'stops',
    type: 'circle',
    filter: onRoute('==', selected),
    paint: {
      'circle-color': ['match', ['get', 'kind'], 'rest', STOP_COLORS.rest, STOP_COLORS.break],
      'circle-radius': ['interpolate', ['linear'], ['zoom'], 4, 6.5, 10, 9],
      'circle-stroke-color': '#ffffff',
      'circle-stroke-width': 2.5,
    },
  }
}

/** Layers that respond to hover and click, topmost first. */
export const INTERACTIVE_LAYERS = ['stops', 'checkpoints', 'routes-hit']

/**
 * Weather risk on the grid at the slider time: one soft circle per cell.
 * A MapLibre heatmap layer would add up overlapping points, so a dense
 * patch of calm cells would look risky; circles show each cell's own value.
 */
export function gridLayer(hours: number, maxHours: number, cellDeg: number, latitude: number) {
  const value = riskAtHourExpression(hours, maxHours)
  const layer: LayerProps = {
    id: 'weather-grid',
    type: 'circle',
    paint: {
      'circle-color': riskStepColor(value) as never,
      'circle-opacity': riskOpacity(value) as never,
      'circle-radius': cellRadiusExpression(cellDeg, latitude) as never,
      'circle-blur': 0.6,
    },
  }
  return layer
}
