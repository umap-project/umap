// Those module will be loaded even for a single map view, so let's track them.
// They all share a dep to turf/meta (~21.6 KB) and turf/helpers ((~7.9 KB))
import { area } from '@turf/area' // deps: meta, helpers — +1.6 KB
import { bbox } from '@turf/bbox' // deps: meta, helpers — +0.7 KB
import { centroid } from '@turf/centroid' // deps: meta, helpers — +0.5 KB
import { flip } from '@turf/flip' // deps: clone, meta, helpers — +3.3 KB (clone)
import { length } from '@turf/length' // deps: distance (→invariant), meta — +4.7 KB
import { coordEach, lineEach } from '@turf/meta' // already a shared dep — +0 KB

export async function distance(from, to, options) {
  const { distance } = await import('@turf/distance')
  return distance(from, to, options)
}

export async function union(features) {
  const { union } = await import('@turf/union')
  return union({ type: 'FeatureCollection', features })
}

export function center(geometry) {
  return centroid(geometry).geometry.coordinates
}

export async function cleanCoords(geojson, options) {
  const { cleanCoords } = await import('@turf/clean-coords')
  return cleanCoords(geojson, options)
}

// Index of the sub-shape of a Multi* geometry that `point` ([lng, lat]) sits on:
// the polygon containing it, or the nearest line. -1 if none.
export async function shapeAt(geometry, point) {
  const shapes = geometry.coordinates
  if (geometry.type === 'MultiPolygon') {
    const { booleanPointInPolygon } = await import('@turf/boolean-point-in-polygon')
    return shapes.findIndex((coordinates) =>
      booleanPointInPolygon(point, { type: 'Polygon', coordinates })
    )
  }
  if (geometry.type === 'MultiLineString') {
    const { pointToLineDistance } = await import('@turf/point-to-line-distance')
    let best = -1
    let min = Number.POSITIVE_INFINITY
    shapes.forEach((coordinates, index) => {
      const distance = pointToLineDistance(point, { type: 'LineString', coordinates })
      if (distance < min) {
        min = distance
        best = index
      }
    })
    return best
  }
  return -1
}

// Join two lines (each a flat [[lng, lat], ...]) into one, chaining them by their
// closest endpoints and reversing whichever is needed.
export async function mergeLines(a, b) {
  if (!a?.length) return b
  const aStart = a[0]
  const aEnd = a[a.length - 1]
  const bStart = b[0]
  const bEnd = b[b.length - 1]
  const ss = await distance(aStart, bStart)
  const se = await distance(aStart, bEnd)
  const ee = await distance(aEnd, bEnd)
  const es = await distance(aEnd, bStart)
  const shortest = Math.min(ss, ee, es, se)
  switch (shortest) {
    case se:
      return [...b, ...a]
    case es:
      return [...a, ...b]
    case ee:
      return [...a, ...[...b].reverse()]
    case ss:
      return [...[...b].reverse(), ...a]
    default:
      throw new Error('Cannot merge lines (invalid coordinates?)')
  }
}

// Index of the vertex of `coordinates` (a flat [[lng, lat], ...] ring) nearest to
// `point` ([lng, lat]), by planar squared distance.
export function closestVertexIndex(coordinates, [lng, lat]) {
  const squaredDistance = ([x, y]) => (x - lng) ** 2 + (y - lat) ** 2
  const last = coordinates.length - 1
  let best = 0
  let min = squaredDistance(coordinates[0])
  for (let index = 1; index <= last; index++) {
    const squared = squaredDistance(coordinates[index])
    if (squared < min) {
      min = squared
      best = index
    }
  }
  return best
}

export function sameCoordinates([lng1, lat1], [lng2, lat2]) {
  return Math.abs(lng1 - lng2) < 1e-9 && Math.abs(lat1 - lat2) < 1e-9
}

// Don't let 2D and 3D coordinates in the geometry, otherwise OL will
// mix them up.
export function normalizeCoords(geometry) {
  if (!geometry?.coordinates) return geometry
  let maxDim = 0
  coordEach(geometry, (position) => {
    maxDim = Math.max(maxDim, position.length)
  })
  coordEach(geometry, (position) => {
    for (let k = position.length; k < maxDim; k++) position[k] = undefined
  })
  return geometry
}

// True if `arr` is a flat array of positions ([[lng, lat], ...] or [LatLng, ...]),
// false if it has an extra nesting level (Multi/Polygon-like).
export function isFlat(arr) {
  return (
    !Array.isArray(arr[0]) ||
    (typeof arr[0][0] !== 'object' && typeof arr[0][0] !== 'undefined')
  )
}

// Coordinates of the lines or rings of `geometry` having `vertex` ([lng, lat]).
export function linesAt(geometry, vertex) {
  const lines = []
  lineEach(geometry, ({ geometry: { coordinates } }) => {
    if (coordinates.some((position) => sameCoordinates(position, vertex))) {
      lines.push(coordinates)
    }
  })
  return lines
}

// Merge the geometries of a GeometryCollection into a single MultiPolygon or
// MultiLineString when they are all polygons or all lines (as KML MultiGeometry
// is converted to a GeometryCollection). Return null for any other collection.
export function mergeGeometryCollection(collection) {
  const geometries = collection?.geometries || []
  if (!geometries.length) return null
  const kinds = {
    Polygon: 'MultiPolygon',
    MultiPolygon: 'MultiPolygon',
    LineString: 'MultiLineString',
    MultiLineString: 'MultiLineString',
  }
  const type = kinds[geometries[0].type]
  if (!type || !geometries.every((geometry) => kinds[geometry.type] === type)) {
    return null
  }
  const coordinates = []
  for (const geometry of geometries) {
    if (geometry.type === type) coordinates.push(...geometry.coordinates)
    else coordinates.push(geometry.coordinates)
  }
  return { type, coordinates }
}

// Bounding boxes are kept in geojson order: [west, south, east, north].
export function unionBbox(a, b) {
  if (!a) return b || null
  if (!b) return a
  return [
    Math.min(a[0], b[0]),
    Math.min(a[1], b[1]),
    Math.max(a[2], b[2]),
    Math.max(a[3], b[3]),
  ]
}

export function isValidBbox(bbox) {
  return Array.isArray(bbox) && bbox.length === 4 && bbox.every(Number.isFinite)
}

// Bounding boxes are kept in geojson order: [west, south, east, north].
export function bboxIntersects(a, b) {
  return a[0] <= b[2] && a[2] >= b[0] && a[1] <= b[3] && a[3] >= b[1]
}

export { flip, area, length, bbox }
