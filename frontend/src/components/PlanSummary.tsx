import Alert from '@mui/material/Alert'
import Chip from '@mui/material/Chip'
import List from '@mui/material/List'
import ListItem from '@mui/material/ListItem'
import ListItemText from '@mui/material/ListItemText'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'

import type { IntervalKey, PlanResponse } from '../api/types'
import { formatDateTime, formatDuration, formatMiles } from '../lib/format'
import { RISK_META } from '../lib/risk'

/** Plain list of the planned routes and the recommendation. */
export function PlanSummary({ plan }: { plan: PlanResponse }) {
  const interval = String(plan.default_interval) as IntervalKey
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
            <ListItem key={route.id} disableGutters>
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
            </ListItem>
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
