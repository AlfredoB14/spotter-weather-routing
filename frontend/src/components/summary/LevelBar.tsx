import Box from '@mui/material/Box'

import { formatMiles } from '../../lib/format'
import { RISK_META } from '../../lib/risk'
import type { BarPart } from '../../lib/routeSummary'

/** Share of the route's miles in each risk level, Low on the left. */
export function LevelBar({ parts }: { parts: BarPart[] }) {
  const summary = parts.map((p) => `${formatMiles(p.miles)} ${RISK_META[p.level].label}`)
  return (
    <Box
      role="img"
      aria-label={`Miles by risk level: ${summary.join(', ')}`}
      sx={{ display: 'flex', height: 8, borderRadius: 4, overflow: 'hidden', bgcolor: 'grey.200' }}
    >
      {parts.map((part) => (
        // A few Severe miles on a long trip still get a visible sliver.
        <Box
          key={part.level}
          sx={{
            flexGrow: part.percent,
            flexBasis: 0,
            minWidth: 4,
            bgcolor: RISK_META[part.level].color,
          }}
        />
      ))}
    </Box>
  )
}
