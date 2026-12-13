import Card from '@mui/material/Card'
import CardActionArea from '@mui/material/CardActionArea'
import Chip from '@mui/material/Chip'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'

import type { IntervalKey, PlannedRoute } from '../../api/types'
import { formatDateTime, formatDuration, formatMiles } from '../../lib/format'
import { RISK_META } from '../../lib/risk'
import {
  levelBar,
  riskBreakdown,
  SOURCE_LABELS,
  stopSummary,
  timeDelta,
} from '../../lib/routeSummary'
import { LevelBar } from './LevelBar'

export type RouteStatus = 'recommended' | 'least_bad' | null

interface RouteCardProps {
  route: PlannedRoute
  interval: IntervalKey
  status: RouteStatus
  /** Route to compare the total time with; `null` on the top-ranked card. */
  reference: PlannedRoute | null
  selected: boolean
  onSelect: () => void
}

export function RouteCard({
  route,
  interval,
  status,
  reference,
  selected,
  onSelect,
}: RouteCardProps) {
  const metrics = route.metrics[interval]
  const blocked = metrics.first_no_travel
  const timing = [`Driving ${formatDuration(route.drive_time_s)}`, stopSummary(route.hos_stops)]
  if (reference) {
    timing.push(
      `${timeDelta(route.total_time_s - reference.total_time_s)} vs Route ${reference.id}`,
    )
  }

  return (
    <Card
      variant="outlined"
      sx={{
        borderColor: selected ? 'primary.main' : 'divider',
        bgcolor: selected ? 'action.hover' : undefined,
        boxShadow: selected ? (theme) => `inset 0 0 0 1px ${theme.palette.primary.main}` : 'none',
      }}
    >
      {/* A div, not a button: the card holds block content. ButtonBase adds role and keys. */}
      <CardActionArea component="div" onClick={onSelect} aria-pressed={selected} sx={{ p: 1.5 }}>
        <Stack spacing={0.75}>
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
            <Typography variant="subtitle2" component="h3" sx={{ whiteSpace: 'nowrap' }}>
              Route {route.id}
            </Typography>
            <Typography variant="caption" color="text.secondary" title="How TomTom built it">
              {SOURCE_LABELS[route.source]}
            </Typography>
            <Stack sx={{ flex: 1 }} />
            {status === 'recommended' && <Chip size="small" color="success" label="Recommended" />}
            {status === 'least_bad' && <Chip size="small" color="warning" label="Least bad" />}
          </Stack>
          <Typography variant="body2">
            {formatMiles(route.length_mi)} · {formatDuration(route.total_time_s)} · arrives{' '}
            {formatDateTime(route.arrival_at)}
          </Typography>
          <LevelBar parts={levelBar(metrics.miles_by_level)} />
          <Typography variant="caption" color="text.secondary">
            {riskBreakdown(metrics.miles_by_level)}
          </Typography>
          <Typography variant="caption" color="text.secondary">
            {timing.join(' · ')}
          </Typography>
          {blocked && (
            <Typography
              variant="caption"
              sx={{ color: RISK_META.no_travel.color, fontWeight: 600 }}
            >
              No Travel from mile {Math.round(blocked.mile).toLocaleString('en-US')} at{' '}
              {formatDateTime(blocked.eta)}
              {blocked.reasons[0] && `: ${blocked.reasons[0]}`}
            </Typography>
          )}
        </Stack>
      </CardActionArea>
    </Card>
  )
}
