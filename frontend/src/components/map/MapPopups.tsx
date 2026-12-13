import Box from '@mui/material/Box'
import Typography from '@mui/material/Typography'

import type { Checkpoint, HosStop } from '../../api/types'
import { formatDateTime, formatDuration, formatMiles } from '../../lib/format'
import { RISK_META } from '../../lib/risk'

function LevelBadge({ level }: { level: Checkpoint['level'] }) {
  const meta = RISK_META[level]
  return (
    <Box
      component="span"
      sx={{
        display: 'inline-block',
        px: 0.75,
        borderRadius: 1,
        bgcolor: meta.color,
        color: '#fff',
        fontSize: 12,
        fontWeight: 600,
      }}
    >
      {meta.label}
    </Box>
  )
}

const inches = (value: number) => `${value.toFixed(2)} in/h`

export function CheckpointDetails({
  routeId,
  checkpoint,
  lengthMi,
}: {
  routeId: string
  checkpoint: Checkpoint
  lengthMi: number
}) {
  return (
    <Box sx={{ minWidth: 220 }}>
      <Typography variant="subtitle2" component="p">
        Route {routeId} · mile {Math.round(checkpoint.mile)} of {Math.round(lengthMi)}{' '}
        <LevelBadge level={checkpoint.level} />
      </Typography>
      <Typography variant="body2" color="text.secondary">
        ETA {formatDateTime(checkpoint.eta)}
      </Typography>
      <Typography variant="body2" sx={{ mt: 0.5 }}>
        Wind {Math.round(checkpoint.wind_mph)} mph (gusts {Math.round(checkpoint.gust_mph)})
        <br />
        Rain {inches(checkpoint.rain_in_hr)} · Snow {inches(checkpoint.snow_in_hr)}
      </Typography>
      {checkpoint.reasons.length > 0 ? (
        checkpoint.reasons.map((reason) => (
          <Typography key={reason} variant="body2" sx={{ fontWeight: 500 }}>
            {reason}
          </Typography>
        ))
      ) : (
        <Typography variant="caption" color="text.secondary">
          Every condition is within the Low limits.
        </Typography>
      )}
      <Typography variant="caption" color="text.secondary" component="p">
        Stands for {formatMiles(checkpoint.covered_mi)} of road.
        {!checkpoint.weather_complete && ' Some forecast values were missing and count as 0.'}
      </Typography>
    </Box>
  )
}

export function StopDetails({ routeId, stop }: { routeId: string; stop: HosStop }) {
  const title = stop.kind === 'rest' ? 'Rest (10 h off duty)' : 'Break (30 min)'
  return (
    <Box sx={{ minWidth: 200 }}>
      <Typography variant="subtitle2" component="p">
        {title}
      </Typography>
      <Typography variant="body2" color="text.secondary">
        Route {routeId} · mile {Math.round(stop.mile)} · {formatDuration(stop.end_s - stop.start_s)}
      </Typography>
      <Typography variant="body2">
        From {formatDateTime(stop.start_at)}
        <br />
        to {formatDateTime(stop.end_at)}
      </Typography>
    </Box>
  )
}
