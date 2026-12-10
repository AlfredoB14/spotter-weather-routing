import AppBar from '@mui/material/AppBar'
import Box from '@mui/material/Box'
import Paper from '@mui/material/Paper'
import Toolbar from '@mui/material/Toolbar'
import Typography from '@mui/material/Typography'

import { BackendStatus } from './components/BackendStatus'

export function App() {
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
          <Typography variant="body2" color="text.secondary">
            Trip planner
          </Typography>
        </Paper>
        <Box sx={{ bgcolor: 'grey.100' }} aria-label="Map" />
      </Box>
    </Box>
  )
}
