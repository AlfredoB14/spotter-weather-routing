import Alert from '@mui/material/Alert'
import AppBar from '@mui/material/AppBar'
import Box from '@mui/material/Box'
import CircularProgress from '@mui/material/CircularProgress'
import LinearProgress from '@mui/material/LinearProgress'
import Paper from '@mui/material/Paper'
import Stack from '@mui/material/Stack'
import Toolbar from '@mui/material/Toolbar'
import Typography from '@mui/material/Typography'
import { useMutation } from '@tanstack/react-query'
import { lazy, Suspense, useState } from 'react'

import { ApiError, planTrip } from './api/client'
import type { IntervalKey, PlanResponse } from './api/types'
import { BackendStatus } from './components/BackendStatus'
import { IntervalPicker } from './components/IntervalPicker'
import { PlanSummary } from './components/PlanSummary'
import { TripForm } from './components/TripForm'
import { errorsFromApi } from './lib/tripForm'

// MapLibre is most of the bundle: load it in parallel with the form instead of before it.
const MapView = lazy(() => import('./components/map/MapView'))

/** Message for errors that are not tied to a form field. */
function planErrorMessage(error: Error): string | null {
  if (error instanceof ApiError) {
    if (Object.keys(errorsFromApi(error.fields)).length > 0) return null
    return error.message
  }
  return 'Could not reach the server. Check your connection and try again.'
}

export function App() {
  const plan = useMutation({ mutationFn: planTrip })
  const errorMessage = plan.error ? planErrorMessage(plan.error) : null
  const [choice, setChoice] = useState<{ plan: PlanResponse; routeId: string } | null>(null)
  // The spacing is a preference, so it carries over to the next plan.
  const [pickedInterval, setPickedInterval] = useState<IntervalKey | null>(null)

  const data = plan.data
  const interval = pickedInterval ?? (String(data?.default_interval ?? 25) as IntervalKey)
  const recommendation = data?.recommendation[interval]
  // A new plan starts on its recommended route (or the least bad one).
  const selectedRouteId =
    choice && choice.plan === data
      ? choice.routeId
      : (recommendation?.route_id ?? recommendation?.best_available_id ?? null)
  const selectRoute = (routeId: string) => data && setChoice({ plan: data, routeId })

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', height: '100dvh' }}>
      <AppBar position="static" elevation={0}>
        <Toolbar sx={{ gap: 2 }}>
          <Typography variant="h6" component="h1" sx={{ flexGrow: 1 }}>
            Weather-Aware Truck Routing
          </Typography>
          <BackendStatus />
        </Toolbar>
      </AppBar>
      <Box
        sx={{
          flex: 1,
          minHeight: 0,
          display: 'grid',
          gridTemplateColumns: { xs: '1fr', md: '380px 1fr' },
        }}
      >
        <Paper square elevation={1} sx={{ p: 2, overflow: 'auto' }}>
          <Stack spacing={2}>
            <TripForm onSubmit={plan.mutateAsync} pending={plan.isPending} />
            {plan.isPending && (
              <Box role="status">
                <LinearProgress />
                <Typography variant="caption" color="text.secondary">
                  Finding truck routes and checking the weather along each one…
                </Typography>
              </Box>
            )}
            {errorMessage && <Alert severity="error">{errorMessage}</Alert>}
            {data && (
              <IntervalPicker
                intervals={data.intervals}
                value={interval}
                onChange={setPickedInterval}
              />
            )}
            {data && (
              <PlanSummary
                plan={data}
                interval={interval}
                selectedRouteId={selectedRouteId}
                onSelectRoute={selectRoute}
              />
            )}
          </Stack>
        </Paper>
        <Box sx={{ bgcolor: 'grey.100', minHeight: { xs: 360, md: 0 } }} aria-label="Map">
          <Suspense
            fallback={
              <Box sx={{ display: 'grid', placeItems: 'center', height: '100%' }}>
                <CircularProgress aria-label="Loading map" />
              </Box>
            }
          >
            <MapView
              plan={data}
              interval={interval}
              selectedRouteId={selectedRouteId}
              onSelectRoute={selectRoute}
            />
          </Suspense>
        </Box>
      </Box>
    </Box>
  )
}
