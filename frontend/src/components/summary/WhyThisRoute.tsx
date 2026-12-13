import Alert from '@mui/material/Alert'
import AlertTitle from '@mui/material/AlertTitle'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Collapse from '@mui/material/Collapse'
import Table from '@mui/material/Table'
import TableBody from '@mui/material/TableBody'
import TableCell from '@mui/material/TableCell'
import TableHead from '@mui/material/TableHead'
import TableRow from '@mui/material/TableRow'
import Typography from '@mui/material/Typography'
import { useId, useState } from 'react'

import type { IntervalKey, PlannedRoute, Recommendation } from '../../api/types'
import { formatDateTime } from '../../lib/format'
import { CRITERIA, criterionValue, formatCriterion } from '../../lib/routeSummary'

interface WhyThisRouteProps {
  recommendation: Recommendation
  /** Routes best first, as the recommendation ranks them. */
  ranked: PlannedRoute[]
  interval: IntervalKey
}

/** The API's explanation, plus the full comparison it comes from. */
export function WhyThisRoute({ recommendation, ranked, interval }: WhyThisRouteProps) {
  const [open, setOpen] = useState(false)
  const tableId = useId()
  const blocked = recommendation.all_no_travel
  const leastBad = ranked[0]
  const firstBlock = blocked ? leastBad?.metrics[interval].first_no_travel : null

  return (
    <Box>
      <Alert severity={blocked ? 'error' : 'success'}>
        <AlertTitle>
          {blocked ? 'No route is safe to drive' : `Why Route ${recommendation.route_id}`}
        </AlertTitle>
        {recommendation.explanation.map((line) => (
          <Typography key={line} variant="body2">
            {line}
          </Typography>
        ))}
        {firstBlock && (
          <Typography variant="body2" sx={{ mt: 0.5, fontWeight: 600 }}>
            Route {leastBad?.id} reaches it around {formatDateTime(firstBlock.eta)}
            {firstBlock.reasons.length > 0 && `: ${firstBlock.reasons.join('; ')}`}.
          </Typography>
        )}
        {ranked.length > 1 && (
          <Button
            size="small"
            color="inherit"
            onClick={() => setOpen((value) => !value)}
            aria-expanded={open}
            aria-controls={tableId}
            sx={{ mt: 0.5, ml: -0.75, textTransform: 'none' }}
          >
            {open ? 'Hide the comparison' : 'Compare all routes'}
          </Button>
        )}
      </Alert>
      {ranked.length > 1 && (
        <Collapse in={open} unmountOnExit id={tableId}>
          <Typography variant="caption" component="p" color="text.secondary" sx={{ mt: 1 }}>
            Compared top to bottom; the first difference decides (✓).
          </Typography>
          <Box sx={{ overflowX: 'auto' }}>
            <Table
              size="small"
              aria-label="Ranking criteria by route"
              sx={{
                '& td, & th': { px: 0.75, fontSize: '0.75rem', whiteSpace: 'nowrap' },
                '& tr > :first-of-type': { pl: 0 },
              }}
            >
              <TableHead>
                <TableRow>
                  <TableCell>Criterion</TableCell>
                  {ranked.map((route) => (
                    <TableCell key={route.id} align="right">
                      Route {route.id}
                    </TableCell>
                  ))}
                </TableRow>
              </TableHead>
              <TableBody>
                {CRITERIA.map((criterion) => {
                  const decided = criterion.code === recommendation.decided_by
                  return (
                    <TableRow key={criterion.code} selected={decided}>
                      <TableCell
                        component="th"
                        scope="row"
                        sx={{ fontWeight: decided ? 600 : undefined }}
                      >
                        {criterion.label}
                        {decided && ' ✓'}
                      </TableCell>
                      {ranked.map((route) => (
                        <TableCell key={route.id} align="right">
                          {formatCriterion(
                            criterion.code,
                            criterionValue(route, interval, criterion.code),
                          )}
                        </TableCell>
                      ))}
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </Box>
        </Collapse>
      )}
    </Box>
  )
}
