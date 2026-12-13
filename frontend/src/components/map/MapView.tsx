import 'maplibre-gl/dist/maplibre-gl.css'

import Box from '@mui/material/Box'
import { useTheme } from '@mui/material/styles'
import useMediaQuery from '@mui/material/useMediaQuery'
import { useEffect, useMemo, useRef, useState } from 'react'
import Map, {
  Layer,
  Marker,
  NavigationControl,
  Popup,
  Source,
  type MapLayerMouseEvent,
  type MapRef,
} from 'react-map-gl/maplibre'

import type { IntervalKey, PlanResponse } from '../../api/types'
import {
  checkpointsCollection,
  planBounds,
  segmentsCollection,
  stopsCollection,
} from '../../lib/mapData'
import { truckState } from '../../lib/timeline'
import { INTERACTIVE_LAYERS, checkpointLayer, gridLayer, routeLayers, stopLayer } from './layers'
import { MapLegend } from './MapLegend'
import { CheckpointDetails, StopDetails } from './MapPopups'
import { TruckMarker } from './TruckMarker'

/** Free vector tiles from OpenFreeMap (OpenStreetMap data), no key needed. */
const STYLE_URL = 'https://tiles.openfreemap.org/styles/positron'
const US_VIEW = { longitude: -98.5, latitude: 39.5, zoom: 3.3 }

/** Room around the routes, keeping them clear of the legend at the bottom. */
function fitPadding(width: number) {
  return width < 600
    ? { top: 24, right: 24, left: 24, bottom: 110 }
    : { top: 48, right: 56, left: 48, bottom: 120 }
}

interface Picked {
  plan: PlanResponse
  layer: 'checkpoints' | 'stops'
  route: string
  index: number
}

export interface MapViewProps {
  plan: PlanResponse | undefined
  interval: IntervalKey
  /** Hours after departure shown by the trucks and the weather grid. */
  hours: number
  showGrid: boolean
  selectedRouteId: string | null
  onSelectRoute: (routeId: string) => void
}

function Endpoint({ color, label }: { color: string; label: string }) {
  return (
    <Box
      title={label}
      aria-label={label}
      sx={{
        width: 16,
        height: 16,
        borderRadius: '50%',
        bgcolor: color,
        border: '3px solid #fff',
        boxShadow: '0 1px 4px rgba(0,0,0,0.4)',
      }}
    />
  )
}

export default function MapView({
  plan,
  interval,
  hours,
  showGrid,
  selectedRouteId,
  onSelectRoute,
}: MapViewProps) {
  const mapRef = useRef<MapRef>(null)
  const [picked, setPicked] = useState<Picked | null>(null)
  const [hovering, setHovering] = useState(false)
  // Below md the page scrolls past the map: one finger scrolls, two move the map.
  // Read on the first render because MapLibre only takes this option at creation.
  const pageScrolls = useMediaQuery(useTheme().breakpoints.down('md'), { noSsr: true })

  const segments = useMemo(() => plan && segmentsCollection(plan, interval), [plan, interval])
  const checkpoints = useMemo(() => plan && checkpointsCollection(plan, interval), [plan, interval])
  const stops = useMemo(() => plan && stopsCollection(plan), [plan])
  const bounds = useMemo(() => plan && planBounds(plan), [plan])
  const trucks = useMemo(
    () => plan?.routes.map((route) => truckState(route, interval, hours * 3600)) ?? [],
    [plan, interval, hours],
  )
  // The selected truck is drawn last so it stays on top.
  const orderedTrucks = [...trucks].sort(
    (a, b) => Number(a.route === selectedRouteId) - Number(b.route === selectedRouteId),
  )

  // Frame every route when a new plan arrives.
  useEffect(() => {
    const map = mapRef.current
    if (map && bounds) {
      map.fitBounds(bounds, { padding: fitPadding(map.getContainer().clientWidth), duration: 800 })
    }
  }, [bounds])

  function handleClick(event: MapLayerMouseEvent) {
    const features = event.features ?? []
    const point = features.find((f) => f.layer.id === 'checkpoints' || f.layer.id === 'stops')
    if (plan && point) {
      const layer = point.layer.id as Picked['layer']
      setPicked({
        plan,
        layer,
        route: String(point.properties.route),
        index: Number(point.properties.index),
      })
      return
    }
    setPicked(null)
    // Where routes share a road, keep the current one rather than switching at random.
    const routes = features.map((f) => String(f.properties.route))
    if (routes.length > 0 && !routes.includes(selectedRouteId ?? ''))
      onSelectRoute(routes[0] as string)
  }

  // A popup belongs to one plan, interval and route; it closes when any of them changes.
  const popupRoute =
    picked && picked.plan === plan && picked.route === selectedRouteId
      ? plan.routes.find((r) => r.id === picked.route)
      : undefined
  const popupCheckpoint =
    popupRoute && picked?.layer === 'checkpoints'
      ? popupRoute.checkpoints[interval][picked.index]
      : undefined
  const popupStop =
    popupRoute && picked?.layer === 'stops' ? popupRoute.hos_stops[picked.index] : undefined
  const popupAt = popupCheckpoint ?? popupStop

  return (
    <Box sx={{ position: 'relative', width: '100%', height: '100%' }}>
      <Map
        ref={mapRef}
        initialViewState={US_VIEW}
        mapStyle={STYLE_URL}
        style={{ width: '100%', height: '100%' }}
        interactiveLayerIds={plan ? INTERACTIVE_LAYERS : []}
        cursor={hovering ? 'pointer' : ''}
        onMouseEnter={() => setHovering(true)}
        onMouseLeave={() => setHovering(false)}
        onClick={handleClick}
        dragRotate={false}
        touchPitch={false}
        cooperativeGestures={pageScrolls}
      >
        <NavigationControl position="top-right" showCompass={false} />
        {plan && bounds && (
          <Source id="weather-grid" type="geojson" data={plan.heatmap.points}>
            <Layer
              {...gridLayer(
                hours,
                plan.heatmap.hours,
                plan.heatmap.cell_deg,
                (bounds[0][1] + bounds[1][1]) / 2,
              )}
              layout={{ visibility: showGrid ? 'visible' : 'none' }}
            />
          </Source>
        )}
        {segments && (
          <Source id="routes" type="geojson" data={segments}>
            {routeLayers(selectedRouteId).map((layer) => (
              <Layer key={layer.id} {...layer} />
            ))}
          </Source>
        )}
        {checkpoints && (
          <Source id="checkpoints" type="geojson" data={checkpoints}>
            <Layer {...checkpointLayer(selectedRouteId)} />
          </Source>
        )}
        {stops && (
          <Source id="stops" type="geojson" data={stops}>
            <Layer {...stopLayer(selectedRouteId)} />
          </Source>
        )}
        {plan && (
          <>
            <Marker longitude={plan.trip.origin.lon} latitude={plan.trip.origin.lat}>
              <Endpoint color="#2e7d32" label={`Origin: ${plan.trip.origin.label}`} />
            </Marker>
            <Marker longitude={plan.trip.destination.lon} latitude={plan.trip.destination.lat}>
              <Endpoint color="#0b3d4f" label={`Destination: ${plan.trip.destination.label}`} />
            </Marker>
          </>
        )}
        {orderedTrucks.map((truck) => (
          <TruckMarker
            key={truck.route}
            truck={truck}
            selected={truck.route === selectedRouteId}
            onSelect={onSelectRoute}
          />
        ))}
        {popupRoute && popupAt && (
          <Popup
            longitude={popupAt.lon}
            latitude={popupAt.lat}
            onClose={() => setPicked(null)}
            closeOnClick={false}
            maxWidth="300px"
          >
            {popupCheckpoint && (
              <CheckpointDetails
                routeId={popupRoute.id}
                checkpoint={popupCheckpoint}
                lengthMi={popupRoute.length_mi}
              />
            )}
            {popupStop && <StopDetails routeId={popupRoute.id} stop={popupStop} />}
          </Popup>
        )}
      </Map>
      {plan && <MapLegend showGrid={showGrid} />}
    </Box>
  )
}
