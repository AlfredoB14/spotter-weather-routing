import Box from '@mui/material/Box'
import Paper from '@mui/material/Paper'
import Typography from '@mui/material/Typography'

import { RISK_LEVELS, RISK_META } from '../../lib/risk'
import { STOP_COLORS } from './layers'

function Swatch({ color, round = false }: { color: string; round?: boolean }) {
  return (
    <Box
      component="span"
      sx={{
        width: round ? 10 : 16,
        height: round ? 10 : 5,
        borderRadius: round ? '50%' : 1,
        bgcolor: color,
        border: round ? '2px solid #fff' : 'none',
        boxShadow: round ? '0 0 0 1px rgba(0,0,0,0.25)' : 'none',
        flexShrink: 0,
      }}
    />
  )
}

export function MapLegend() {
  const row = { display: 'flex', alignItems: 'center', gap: 1 }
  return (
    <Paper
      elevation={2}
      sx={{ position: 'absolute', left: 12, bottom: 28, px: 1.5, py: 1, pointerEvents: 'none' }}
      aria-label="Map legend"
    >
      <Typography variant="caption" sx={{ fontWeight: 600 }}>
        Risk at the truck's ETA
      </Typography>
      {RISK_LEVELS.map((level) => (
        <Box key={level} sx={row}>
          <Swatch color={RISK_META[level].color} />
          <Typography variant="caption">{RISK_META[level].label}</Typography>
        </Box>
      ))}
      <Box sx={{ ...row, mt: 0.5 }}>
        <Swatch color={STOP_COLORS.break} round />
        <Typography variant="caption">30 min break</Typography>
      </Box>
      <Box sx={row}>
        <Swatch color={STOP_COLORS.rest} round />
        <Typography variant="caption">10 h rest</Typography>
      </Box>
    </Paper>
  )
}
