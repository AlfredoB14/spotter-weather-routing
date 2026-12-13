import Alert from '@mui/material/Alert'
import AppBar from '@mui/material/AppBar'
import Box from '@mui/material/Box'
import LinearProgress from '@mui/material/LinearProgress'
import Paper from '@mui/material/Paper'
import Stack from '@mui/material/Stack'
import Toolbar from '@mui/material/Toolbar'
import Typography from '@mui/material/Typography'
import { useMutation } from '@tanstack/react-query'

import { ApiError, planTrip } from './api/client'
import { BackendStatus } from './components/BackendStatus'
import { PlanSummary } from './components/PlanSummary'
import { TripForm } from './components/TripForm'
import { errorsFromApi } from './lib/tripForm'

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
            {plan.data && <PlanSummary plan={plan.data} />}
          </Stack>
        </Paper>
        <Box sx={{ bgcolor: 'grey.100' }} aria-label="Map" />
      </Box>
    </Box>
  )
}
