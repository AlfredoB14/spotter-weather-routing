import Box from '@mui/material/Box'
import { Marker } from 'react-map-gl/maplibre'

import { RISK_META } from '../../lib/risk'
import type { TruckState, TruckStatus } from '../../lib/timeline'
import { STOP_COLORS } from './layers'

const STATUS_TEXT: Record<TruckStatus, string> = {
  driving: 'driving',
  break: 'on a 30 min break',
  rest: 'on a 10 h rest',
  arrived: 'arrived',
}

const STATUS_SHORT: Partial<Record<TruckStatus, string>> = {
  break: 'break',
  rest: 'rest',
  arrived: 'arrived',
}

function badgeColor(truck: TruckState): string {
  if (truck.status === 'break' || truck.status === 'rest') return STOP_COLORS[truck.status]
  if (truck.status === 'arrived' || !truck.level) return '#607d8b'
  return RISK_META[truck.level].color
}

interface TruckMarkerProps {
  truck: TruckState
  selected: boolean
  onSelect: (routeId: string) => void
}

/** A truck at the slider time, colored by the risk of the stretch it is on. */
export function TruckMarker({ truck, selected, onSelect }: TruckMarkerProps) {
  const label = `Route ${truck.route} truck: mile ${Math.round(truck.mile)}, ${STATUS_TEXT[truck.status]}`
  const short = STATUS_SHORT[truck.status]
  return (
    <Marker
      longitude={truck.position[0]}
      latitude={truck.position[1]}
      style={{ zIndex: selected ? 3 : 2 }}
      onClick={(event) => {
        event.originalEvent.stopPropagation()
        onSelect(truck.route)
      }}
    >
      <Box
        role="img"
        aria-label={label}
        title={label}
        sx={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          gap: 0.5,
          height: selected ? 26 : 20,
          minWidth: selected ? 26 : 20,
          px: selected && short ? 1 : 0,
          borderRadius: 13,
          bgcolor: badgeColor(truck),
          color: '#fff',
          border: '2px solid',
          borderColor: selected ? '#0b3d4f' : '#fff',
          boxShadow: '0 1px 4px rgba(0,0,0,0.45)',
          fontSize: selected ? 13 : 11,
          fontWeight: 700,
          cursor: 'pointer',
          opacity: selected ? 1 : 0.85,
          whiteSpace: 'nowrap',
        }}
      >
        {truck.route}
        {selected && short && <span style={{ fontWeight: 500 }}>· {short}</span>}
      </Box>
    </Marker>
  )
}
