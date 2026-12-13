import Alert from '@mui/material/Alert'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'

import type { IntervalKey, PlanResponse } from '../api/types'
import { rankedRoutes } from '../lib/routeSummary'
import { RouteCard, type RouteStatus } from './summary/RouteCard'

interface PlanSummaryProps {
  plan: PlanResponse
  interval: IntervalKey
  selectedRouteId: string | null
  onSelectRoute: (routeId: string) => void
}

/** One card per route, best first, and the recommendation; a card selects its route on the map. */
export function PlanSummary({ plan, interval, selectedRouteId, onSelectRoute }: PlanSummaryProps) {
  const recommendation = plan.recommendation[interval]
  const ranked = rankedRoutes(plan, interval)
  const top = ranked[0] ?? null

  const statusOf = (routeId: string): RouteStatus => {
    if (recommendation.route_id === routeId) return 'recommended'
    if (recommendation.all_no_travel && recommendation.best_available_id === routeId) {
      return 'least_bad'
    }
    return null
  }

  return (
    <Stack spacing={1.5}>
      <Typography variant="subtitle2" component="h2">
        {ranked.length === 1 ? '1 route' : `${ranked.length} routes, best first`}
      </Typography>
      <Stack spacing={1}>
        {ranked.map((route) => (
          <RouteCard
            key={route.id}
            route={route}
            interval={interval}
            status={statusOf(route.id)}
            reference={route === top ? null : top}
            selected={route.id === selectedRouteId}
            onSelect={() => onSelectRoute(route.id)}
          />
        ))}
      </Stack>
      <Alert severity={recommendation.all_no_travel ? 'error' : 'success'}>
        {recommendation.explanation.map((line) => (
          <Typography key={line} variant="body2">
            {line}
          </Typography>
        ))}
      </Alert>
      {plan.notes.map((note) => (
        <Alert key={note} severity="info">
          {note}
        </Alert>
      ))}
    </Stack>
  )
}
