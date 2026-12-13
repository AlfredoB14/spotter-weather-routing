import Alert from '@mui/material/Alert'
import Button from '@mui/material/Button'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'

import type { IntervalKey, PlanResponse } from '../api/types'
import { rankedRoutes } from '../lib/routeSummary'
import { RouteCard, type RouteStatus } from './summary/RouteCard'
import { WhyThisRoute } from './summary/WhyThisRoute'

interface PlanSummaryProps {
  plan: PlanResponse
  interval: IntervalKey
  selectedRouteId: string | null
  onSelectRoute: (routeId: string) => void
}

/** The recommendation and one card per route, best first; a card selects its route on the map. */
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
      {plan.weather.synthetic && (
        <Alert severity="warning" variant="outlined">
          Demo mode: the weather is a synthetic winter storm, not a forecast.
        </Alert>
      )}
      <WhyThisRoute recommendation={recommendation} ranked={ranked} interval={interval} />
      <Stack direction="row" sx={{ alignItems: 'center', justifyContent: 'space-between' }}>
        <Typography variant="subtitle2" component="h2">
          {ranked.length === 1 ? '1 route' : `${ranked.length} routes, best first`}
        </Typography>
        {/* On small screens the map sits below the panel. */}
        <Button href="#map" size="small" sx={{ display: { md: 'none' } }}>
          Show map ↓
        </Button>
      </Stack>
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
      {plan.notes.map((note) => (
        <Alert key={note} severity="info">
          {note}
        </Alert>
      ))}
    </Stack>
  )
}
