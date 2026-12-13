import 'maplibre-gl/dist/maplibre-gl.css'

import Box from '@mui/material/Box'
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
import { INTERACTIVE_LAYERS, checkpointLayer, routeLayers, stopLayer } from './layers'
import { MapLegend } from './MapLegend'
import { CheckpointDetails, StopDetails } from './MapPopups'

/** Free vector tiles from OpenFreeMap (OpenStreetMap data), no key needed. */
const STYLE_URL = 'https://tiles.openfreemap.org/styles/positron'
const US_VIEW = { longitude: -98.5, latitude: 39.5, zoom: 3.3 }

/** Room around the routes; on wide maps the left side also clears the legend. */
function fitPadding(width: number) {
  const edge = width < 600 ? 24 : 48
  return { top: edge, bottom: edge, right: edge, left: width < 600 ? edge : 200 }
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

export default function MapView({ plan, interval, selectedRouteId, onSelectRoute }: MapViewProps) {
  const mapRef = useRef<MapRef>(null)
  const [picked, setPicked] = useState<Picked | null>(null)
  const [hovering, setHovering] = useState(false)

  const segments = useMemo(() => plan && segmentsCollection(plan, interval), [plan, interval])
  const checkpoints = useMemo(() => plan && checkpointsCollection(plan, interval), [plan, interval])
  const stops = useMemo(() => plan && stopsCollection(plan), [plan])

  // Frame every route when a new plan arrives.
  useEffect(() => {
    const map = mapRef.current
    const bounds = plan && planBounds(plan)
    if (map && bounds) {
      map.fitBounds(bounds, { padding: fitPadding(map.getContainer().clientWidth), duration: 800 })
    }
  }, [plan])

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
      >
        <NavigationControl position="top-right" showCompass={false} />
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
      {plan && <MapLegend />}
    </Box>
  )
}
