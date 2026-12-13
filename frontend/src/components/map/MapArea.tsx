import Box from '@mui/material/Box'
import CircularProgress from '@mui/material/CircularProgress'
import Paper from '@mui/material/Paper'
import Typography from '@mui/material/Typography'
import { lazy, Suspense, useEffect, useState } from 'react'

import type { IntervalKey, PlanResponse } from '../../api/types'
import { TimeSlider } from './TimeSlider'

// MapLibre is most of the bundle: load it in parallel with the form instead of before it.
const MapView = lazy(() => import('./MapView'))

/** Simulated hours per real second while playing: 48 h in 24 s. */
const PLAY_SPEED = 2

interface Clock {
  plan: PlanResponse | undefined
  hours: number
  playing: boolean
}

interface MapAreaProps {
  plan: PlanResponse | undefined
  interval: IntervalKey
  selectedRouteId: string | null
  onSelectRoute: (routeId: string) => void
  /** A plan request is in flight. */
  pending: boolean
}

/**
 * The map plus its time slider. The clock lives here so that playing only
 * re-renders the map and the slider, not the form and the route list.
 */
export function MapArea({ plan, interval, selectedRouteId, onSelectRoute, pending }: MapAreaProps) {
  const [clock, setClock] = useState<Clock>({ plan: undefined, hours: 0, playing: false })
  const [showGrid, setShowGrid] = useState(true)
  // A new plan starts at departure, paused.
  const current = clock.plan === plan ? clock : { plan, hours: 0, playing: false }
  const maxHours = plan?.heatmap.hours ?? 48
  const playing = current.playing

  useEffect(() => {
    if (!playing) return
    let frame = 0
    let last = performance.now()
    const tick = (now: number) => {
      const seconds = (now - last) / 1000
      last = now
      setClock((c) => {
        if (c.plan !== plan || !c.playing) return c
        const hours = Math.min(maxHours, c.hours + seconds * PLAY_SPEED)
        return { ...c, hours, playing: hours < maxHours }
      })
      frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [playing, plan, maxHours])

  const togglePlay = () =>
    setClock({
      plan,
      hours: current.hours >= maxHours ? 0 : current.hours,
      playing: !current.playing,
    })

  return (
    <Box
      // Below md the page scrolls, so the map gets most of the screen on its own.
      sx={{
        display: 'flex',
        flexDirection: 'column',
        height: { xs: '85dvh', md: 'auto' },
        minHeight: { xs: 480, md: 0 },
      }}
      aria-label="Map"
      id="map"
    >
      <Box sx={{ flex: 1, minHeight: 0, bgcolor: 'grey.100', position: 'relative' }}>
        <Suspense
          fallback={
            <Box sx={{ display: 'grid', placeItems: 'center', height: '100%' }}>
              <CircularProgress aria-label="Loading map" />
            </Box>
          }
        >
          <MapView
            plan={plan}
            interval={interval}
            hours={current.hours}
            showGrid={showGrid}
            selectedRouteId={selectedRouteId}
            onSelectRoute={onSelectRoute}
          />
        </Suspense>
        {(pending || !plan) && (
          // Visual only: the panel already announces the request to screen readers.
          <Paper
            elevation={2}
            aria-hidden
            sx={{
              position: 'absolute',
              top: 12,
              left: '50%',
              transform: 'translateX(-50%)',
              width: 'max-content',
              maxWidth: 'calc(100% - 112px)',
              px: 2,
              py: 1,
              display: 'flex',
              alignItems: 'center',
              gap: 1,
              pointerEvents: 'none',
            }}
          >
            {pending && <CircularProgress size={16} />}
            <Typography variant="body2">
              {pending
                ? 'Finding truck routes and checking the weather…'
                : 'Plan a trip to compare three truck routes and the weather along them.'}
            </Typography>
          </Paper>
        )}
      </Box>
      {plan && (
        <TimeSlider
          startAt={plan.heatmap.start_at}
          maxHours={maxHours}
          hours={current.hours}
          playing={playing}
          showGrid={showGrid}
          onHoursChange={(hours) => setClock({ plan, hours, playing: false })}
          onTogglePlay={togglePlay}
          onShowGridChange={setShowGrid}
        />
      )}
    </Box>
  )
}
