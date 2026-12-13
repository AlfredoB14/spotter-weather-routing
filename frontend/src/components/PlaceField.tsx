import Autocomplete from '@mui/material/Autocomplete'
import Box from '@mui/material/Box'
import TextField from '@mui/material/TextField'
import Typography from '@mui/material/Typography'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { searchPlaces } from '../api/client'
import type { PlaceMatch } from '../api/types'
import { useDebouncedValue } from '../hooks/useDebouncedValue'

const MIN_CHARS = 3
const DEBOUNCE_MS = 350

const KIND_LABELS: Record<string, string> = {
  Geography: 'City or area',
  POI: 'Place',
  Street: 'Street',
  'Cross Street': 'Intersection',
}

const samePlace = (a: PlaceMatch, b: PlaceMatch) =>
  a.lat === b.lat && a.lon === b.lon && a.label === b.label

const normalize = (text: string) => text.trim().replace(/\s+/g, ' ')

interface PlaceFieldProps {
  id: string
  label: string
  value: PlaceMatch | null
  onChange: (place: PlaceMatch | null) => void
  error?: string
  disabled?: boolean
}

/** US place search backed by `/api/geocode`, debounced and cached per query. */
export function PlaceField({ id, label, value, onChange, error, disabled }: PlaceFieldProps) {
  const [input, setInput] = useState(value?.label ?? '')
  const typed = normalize(input)
  const query = useDebouncedValue(typed, DEBOUNCE_MS)
  const long = query.length >= MIN_CHARS
  const search = useQuery({
    queryKey: ['geocode', query.toLowerCase()],
    queryFn: ({ signal }) => searchPlaces(query, signal),
    enabled: long && query !== value?.label,
    staleTime: Infinity,
    placeholderData: keepPreviousData,
    retry: false,
  })
  // A failed search for new text shows its message, not the selected place or old results.
  const failed = search.isError && typed !== value?.label
  const results = long && !failed ? (search.data ?? []) : []
  const options =
    value && !failed && !results.some((o) => samePlace(o, value)) ? [value, ...results] : results

  let noOptionsText = 'No places found in the US'
  if (typed.length < MIN_CHARS) noOptionsText = `Type at least ${MIN_CHARS} characters`
  else if (failed) noOptionsText = search.error.message
  else if (typed !== query || search.isFetching) noOptionsText = 'Searching…'

  return (
    <Autocomplete
      id={id}
      options={options}
      value={value}
      onChange={(_, place) => onChange(place)}
      inputValue={input}
      onInputChange={(_, text) => setInput(text)}
      filterOptions={(o) => o}
      getOptionLabel={(o) => o.label}
      isOptionEqualToValue={samePlace}
      loading={search.isFetching}
      loadingText="Searching…"
      noOptionsText={noOptionsText}
      autoHighlight
      disabled={disabled}
      renderOption={({ key, ...props }, option) => (
        <Box component="li" key={key} {...props}>
          <Box>
            <Typography variant="body2">{option.label}</Typography>
            <Typography variant="caption" color="text.secondary">
              {KIND_LABELS[option.kind] ?? 'Address'}
            </Typography>
          </Box>
        </Box>
      )}
      renderInput={(params) => (
        <TextField
          {...params}
          label={label}
          placeholder="City, address or place"
          error={Boolean(error)}
          helperText={error}
        />
      )}
    />
  )
}
