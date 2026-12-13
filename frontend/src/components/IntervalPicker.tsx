import Stack from '@mui/material/Stack'
import ToggleButton from '@mui/material/ToggleButton'
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup'
import Typography from '@mui/material/Typography'

import type { IntervalKey } from '../api/types'

interface IntervalPickerProps {
  intervals: number[]
  value: IntervalKey
  onChange: (interval: IntervalKey) => void
}

/** Checkpoint spacing. Every interval is already in the plan, so switching is instant. */
export function IntervalPicker({ intervals, value, onChange }: IntervalPickerProps) {
  return (
    <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
      <Typography variant="body2" id="interval-label">
        Checkpoints every
      </Typography>
      <ToggleButtonGroup
        size="small"
        exclusive
        value={value}
        onChange={(_, next: IntervalKey | null) => next && onChange(next)}
        aria-labelledby="interval-label"
      >
        {intervals.map((miles) => (
          <ToggleButton key={miles} value={String(miles)} sx={{ px: 1.5, py: 0.25 }}>
            {miles} mi
          </ToggleButton>
        ))}
      </ToggleButtonGroup>
    </Stack>
  )
}
