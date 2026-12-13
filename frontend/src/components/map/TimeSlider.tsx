import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import FormControlLabel from '@mui/material/FormControlLabel'
import Paper from '@mui/material/Paper'
import Slider from '@mui/material/Slider'
import Switch from '@mui/material/Switch'
import Typography from '@mui/material/Typography'

import { formatDateTime, formatDuration } from '../../lib/format'

const MARKS = [0, 12, 24, 36, 48].map((h) => ({
  value: h,
  label: h === 0 ? 'Departure' : `+${h} h`,
}))

interface TimeSliderProps {
  startAt: string
  maxHours: number
  hours: number
  playing: boolean
  showGrid: boolean
  onHoursChange: (hours: number) => void
  onTogglePlay: () => void
  onShowGridChange: (show: boolean) => void
}

/** Time from departure: moves the trucks and the weather grid, never calls the API. */
export function TimeSlider({
  startAt,
  maxHours,
  hours,
  playing,
  showGrid,
  onHoursChange,
  onTogglePlay,
  onShowGridChange,
}: TimeSliderProps) {
  const moment = new Date(new Date(startAt).getTime() + hours * 3_600_000)
  return (
    <Paper square elevation={2} sx={{ px: 2, pt: 1, pb: 0.5 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>
        <Button
          variant="contained"
          size="small"
          onClick={onTogglePlay}
          sx={{ minWidth: 76 }}
          aria-label={playing ? 'Pause' : 'Play the next 48 hours'}
        >
          {playing ? 'Pause' : 'Play'}
        </Button>
        <Box sx={{ flex: 1, minWidth: 180 }}>
          <Typography variant="body2" sx={{ fontWeight: 600 }} aria-live="polite">
            {formatDateTime(moment)}
          </Typography>
          <Typography variant="caption" color="text.secondary">
            {hours === 0 ? 'Departure' : `${formatDuration(hours * 3600)} after departure`}
          </Typography>
        </Box>
        <FormControlLabel
          control={
            <Switch
              size="small"
              checked={showGrid}
              onChange={(event) => onShowGridChange(event.target.checked)}
            />
          }
          label={<Typography variant="body2">Weather grid</Typography>}
        />
      </Box>
      <Box sx={{ px: 2 }}>
        <Slider
          value={hours}
          min={0}
          max={maxHours}
          step={0.25}
          marks={MARKS.filter((m) => m.value <= maxHours)}
          onChange={(_, value) => onHoursChange(value as number)}
          valueLabelDisplay="auto"
          valueLabelFormat={(value) => `+${formatDuration(value * 3600)}`}
          aria-label="Hours after departure"
          // The value changes every frame while playing; MUI's 150 ms easing would
          // restart each frame and keep the thumb from moving.
          sx={
            playing
              ? { '& .MuiSlider-thumb, & .MuiSlider-track': { transition: 'none' } }
              : undefined
          }
          getAriaValueText={(value) =>
            formatDateTime(new Date(new Date(startAt).getTime() + value * 3_600_000))
          }
        />
      </Box>
    </Paper>
  )
}
