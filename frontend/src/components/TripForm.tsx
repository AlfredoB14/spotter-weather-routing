import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import FormControlLabel from '@mui/material/FormControlLabel'
import InputAdornment from '@mui/material/InputAdornment'
import Stack from '@mui/material/Stack'
import Switch from '@mui/material/Switch'
import TextField from '@mui/material/TextField'
import Typography from '@mui/material/Typography'
import { useState, type FormEvent } from 'react'

import { ApiError } from '../api/client'
import type { PlanRequest } from '../api/types'
import { formatPounds, timeZoneName } from '../lib/format'
import {
  FEDERAL_GROSS_LIMIT_LB,
  TRUCK_TARE_LB,
  errorsFromApi,
  initialValues,
  parseLoad,
  parseLocalInput,
  toLocalInput,
  toPlanRequest,
  validateTrip,
  type TripErrors,
  type TripFormValues,
} from '../lib/tripForm'
import { PlaceField } from './PlaceField'

const HOUR_MS = 3_600_000

interface TripFormProps {
  /** Plans the trip; a rejected `ApiError` with field errors is shown on the fields. */
  onSubmit: (request: PlanRequest) => Promise<unknown>
  pending: boolean
}

export function TripForm({ onSubmit, pending }: TripFormProps) {
  const [openedAt] = useState(() => new Date())
  const [values, setValues] = useState<TripFormValues>(() => initialValues(openedAt))
  const [errors, setErrors] = useState<TripErrors>({})

  function update<K extends keyof TripFormValues>(field: K, value: TripFormValues[K]) {
    setValues((current) => ({ ...current, [field]: value }))
    // Editing a field clears its message until the next submit.
    if (field in errors) setErrors((current) => ({ ...current, [field]: undefined }))
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const found = validateTrip(values, new Date())
    setErrors(found)
    if (Object.keys(found).length > 0) return
    try {
      await onSubmit(toPlanRequest(values))
    } catch (error) {
      if (error instanceof ApiError) setErrors(errorsFromApi(error.fields))
    }
  }

  const departure = parseLocalInput(values.departure)
  const zone = timeZoneName(departure ?? openedAt)
  const load = parseLoad(values.loadLb)
  const gross = load === null ? null : load + TRUCK_TARE_LB
  let loadHelp = errors.loadLb
  if (!loadHelp && gross !== null) {
    loadHelp =
      gross > FEDERAL_GROSS_LIMIT_LB
        ? `Gross ${formatPounds(gross)} with the truck: over the 80,000 lb federal limit.`
        : `Gross ${formatPounds(gross)} with a ${formatPounds(TRUCK_TARE_LB)} truck and trailer.`
  }

  return (
    <Box component="form" noValidate onSubmit={handleSubmit} aria-label="Trip details">
      <Stack spacing={2}>
        <PlaceField
          id="origin"
          label="Origin"
          value={values.origin}
          onChange={(place) => update('origin', place)}
          error={errors.origin}
          disabled={pending}
        />
        <PlaceField
          id="destination"
          label="Destination"
          value={values.destination}
          onChange={(place) => update('destination', place)}
          error={errors.destination}
          disabled={pending}
        />
        <TextField
          id="departure"
          label="Departure"
          type="datetime-local"
          value={values.departure}
          onChange={(event) => update('departure', event.target.value)}
          error={Boolean(errors.departure)}
          helperText={errors.departure ?? `Your local time (${zone})`}
          disabled={pending}
          slotProps={{
            inputLabel: { shrink: true },
            htmlInput: {
              min: toLocalInput(new Date(openedAt.getTime() - HOUR_MS)),
              max: toLocalInput(new Date(openedAt.getTime() + 7 * 24 * HOUR_MS)),
            },
          }}
        />
        <TextField
          id="load"
          label="Cargo weight"
          value={values.loadLb}
          onChange={(event) => update('loadLb', event.target.value)}
          error={Boolean(errors.loadLb)}
          helperText={loadHelp}
          disabled={pending}
          slotProps={{
            htmlInput: { inputMode: 'numeric' },
            input: { endAdornment: <InputAdornment position="end">lb</InputAdornment> },
            formHelperText: {
              sx:
                gross !== null && gross > FEDERAL_GROSS_LIMIT_LB && !errors.loadLb
                  ? { color: 'warning.dark' }
                  : undefined,
            },
          }}
        />
        <Box>
          <FormControlLabel
            control={
              <Switch
                checked={values.hos}
                onChange={(event) => update('hos', event.target.checked)}
                disabled={pending}
              />
            }
            label="Hours-of-service stops"
          />
          <Typography variant="caption" color="text.secondary" component="p" sx={{ ml: 6.5 }}>
            30 min break after 8 h of driving, 10 h rest after 11 h.
          </Typography>
        </Box>
        <Button type="submit" variant="contained" size="large" disabled={pending}>
          {pending ? 'Planning…' : 'Plan routes'}
        </Button>
      </Stack>
    </Box>
  )
}
