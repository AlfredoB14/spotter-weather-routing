import Box from '@mui/material/Box'
import Paper from '@mui/material/Paper'
import Typography from '@mui/material/Typography'
import type { ReactNode } from 'react'

import { RISK_LEVELS, RISK_META } from '../../lib/risk'
import { STOP_COLORS } from './layers'

function Item({ mark, label }: { mark: ReactNode; label: string }) {
  return (
    <Box sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5 }}>
      {mark}
      <Typography variant="caption" sx={{ lineHeight: 1.4 }}>
        {label}
      </Typography>
    </Box>
  )
}

const line = (color: string) => (
  <Box component="span" sx={{ width: 14, height: 4, borderRadius: 1, bgcolor: color }} />
)

const dot = (color: string, size = 10) => (
  <Box
    component="span"
    sx={{
      width: size,
      height: size,
      borderRadius: '50%',
      bgcolor: color,
      border: '2px solid #fff',
      boxShadow: '0 0 0 1px rgba(0,0,0,0.25)',
    }}
  />
)

const row = { display: 'flex', flexWrap: 'wrap', columnGap: 1.25, rowGap: 0.25 } as const

export function MapLegend({ showGrid }: { showGrid: boolean }) {
  return (
    <Paper
      elevation={2}
      sx={{
        position: 'absolute',
        left: 10,
        bottom: 26,
        maxWidth: 'calc(100% - 20px)',
        width: 340,
        px: 1.25,
        py: 0.75,
        pointerEvents: 'none',
      }}
      aria-label="Map legend"
    >
      <Typography variant="caption" component="p" sx={{ fontWeight: 600 }}>
        Route color: risk at the truck's ETA
      </Typography>
      <Box sx={row}>
        {RISK_LEVELS.map((level) => (
          <Item key={level} mark={line(RISK_META[level].color)} label={RISK_META[level].label} />
        ))}
      </Box>
      <Box sx={{ ...row, mt: 0.25 }}>
        <Item mark={dot('#607d8b', 12)} label="Truck now" />
        <Item mark={dot(STOP_COLORS.break)} label="Break" />
        <Item mark={dot(STOP_COLORS.rest)} label="10 h rest" />
        {showGrid && (
          <Item
            mark={
              <Box
                component="span"
                sx={{
                  width: 14,
                  height: 10,
                  borderRadius: '50%',
                  bgcolor: 'rgba(198, 40, 40, 0.4)',
                  filter: 'blur(1px)',
                }}
              />
            }
            label="Weather at the slider time"
          />
        )}
      </Box>
    </Paper>
  )
}
