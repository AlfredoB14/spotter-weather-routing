import Alert from '@mui/material/Alert'
import Chip from '@mui/material/Chip'
import List from '@mui/material/List'
import ListItemButton from '@mui/material/ListItemButton'
import ListItemText from '@mui/material/ListItemText'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'

import type { IntervalKey, PlanResponse } from '../api/types'
import { formatDateTime, formatDuration, formatMiles } from '../lib/format'
import { RISK_META } from '../lib/risk'

interface PlanSummaryProps {
  plan: PlanResponse
  interval: IntervalKey
  selectedRouteId: string | null
  onSelectRoute: (routeId: string) => void
}

/** Plain list of the planned routes and the recommendation; a click shows a route on the map. */
export function PlanSummary({ plan, interval, selectedRouteId, onSelectRoute }: PlanSummaryProps) {
  const recommendation = plan.recommendation[interval]

  return (
    <Stack spacing={1.5}>
      <Typography variant="subtitle2" component="h2">
        {plan.routes.length === 1 ? '1 route' : `${plan.routes.length} routes`}, checkpoints every{' '}
        {interval} mi
      </Typography>
      <List dense disablePadding>
        {plan.routes.map((route) => {
          const metrics = route.metrics[interval]
          const recommended = recommendation.route_id === route.id
          const leastBad =
            recommendation.all_no_travel && recommendation.best_available_id === route.id
          return (
            <ListItemButton
              key={route.id}
              selected={route.id === selectedRouteId}
              onClick={() => onSelectRoute(route.id)}
              sx={{ borderRadius: 1 }}
            >
              <ListItemText
                primary={
                  <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                    <span>Route {route.id}</span>
                    {recommended && <Chip size="small" color="success" label="Recommended" />}
                    {leastBad && <Chip size="small" color="warning" label="Least bad" />}
                  </Stack>
                }
                secondary={
                  `${formatMiles(route.length_mi)} · ${formatDuration(route.total_time_s)} · ` +
                  `arrives ${formatDateTime(route.arrival_at)} · worst: ` +
                  RISK_META[metrics.max_level].label
                }
              />
            </ListItemButton>
          )
        })}
      </List>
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
