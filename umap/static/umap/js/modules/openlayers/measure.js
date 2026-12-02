import LineString from 'ol/geom/LineString.js'
import Point from 'ol/geom/Point.js'
import { toLonLat } from 'ol/proj.js'
import { getArea, getLength } from 'ol/sphere.js'
import Fill from 'ol/style/Fill.js'
import Style from 'ol/style/Style.js'
import Text from 'ol/style/Text.js'
import * as DOMUtils from '../domutils.js'
import * as TextUtils from '../textutils.js'
import { FONT_FAMILY, rgba } from './utils.js'

// Labels of shorter segments would overlap.
const MIN_LABELLED_SEGMENT_PX = 30

// Labels go over the feature they measure, whatever its own z-index.
class Labels {
  constructor(color) {
    this.text = new Fill({ color: DOMUtils.blackOrWhite(color) })
    this.light = new Fill({ color: rgba(color, 0.6) })
    const background = new Fill({ color })
    const total = (textBaseline, offsetY) =>
      new Style({
        text: new Text({
          font: `12px ${FONT_FAMILY}`,
          fill: this.text,
          backgroundFill: background,
          padding: [3, 3, 3, 3],
          textBaseline,
          offsetY,
        }),
        zIndex: Number.POSITIVE_INFINITY,
      })
    this.above = total('bottom', -6)
    this.center = total('middle', 0)
    this.segments = []
  }

  segment(index) {
    this.segments[index] ??= new Style({
      text: new Text({
        font: `12px ${FONT_FAMILY}`,
        fill: this.text,
        backgroundFill: this.light,
        padding: [2, 2, 2, 2],
        // Sits along the segment instead of over it.
        textBaseline: 'bottom',
        offsetY: -2,
      }),
      zIndex: Number.POSITIVE_INFINITY,
    })
    return this.segments[index]
  }
}

const LABELS = new Map()

function labels(color) {
  if (!LABELS.has(color)) LABELS.set(color, new Labels(color))
  return LABELS.get(color)
}

// The canvas rotates clockwise, with its y axis pointing down; a text is kept
// upright by turning it over when it would read from right to left.
function upright([x1, y1], [x2, y2]) {
  const angle = -Math.atan2(y2 - y1, x2 - x1)
  if (angle > Math.PI / 2) return angle - Math.PI
  if (angle < -Math.PI / 2) return angle + Math.PI
  return angle
}

function segments(coordinates, resolution) {
  return coordinates.slice(1).flatMap((end, index) => {
    const start = coordinates[index]
    const segment = new LineString([start, end])
    // Pixels are planar: the threshold uses the projected length, the label
    // the distance on the sphere.
    if (segment.getLength() / resolution < MIN_LABELLED_SEGMENT_PX) return []
    const length = getLength(segment)
    return {
      coordinate: segment.getCoordinateAt(0.5),
      text: TextUtils.readableDistance(length),
      rotation: upright(start, end),
    }
  })
}

function lineMeasures(geometry, lines, resolution) {
  const length = getLength(geometry)
  return {
    total: length && {
      coordinate: geometry.getLastCoordinate(),
      text: TextUtils.readableDistance(length),
      placement: 'above',
    },
    segments: lines.flatMap((coordinates) => segments(coordinates, resolution)),
  }
}

function areaMeasures(geometry, rings, interior, resolution) {
  const area = getArea(geometry)
  return {
    total: area && {
      coordinate: interior.slice(0, 2),
      text: TextUtils.readableArea(area),
      placement: 'center',
    },
    segments: rings.flatMap((coordinates) => segments(coordinates, resolution)),
  }
}

// Geometries are in the map projection: measures are computed on the sphere.
function measure(geometry, resolution) {
  switch (geometry.getType()) {
    case 'Point': {
      const coordinate = geometry.getCoordinates()
      const [lng, lat] = toLonLat(coordinate)
      return {
        total: {
          coordinate,
          text: `${lat.toFixed(6)}, ${lng.toFixed(6)}`,
          placement: 'above',
        },
        segments: [],
      }
    }
    case 'LineString':
      return lineMeasures(geometry, [geometry.getCoordinates()], resolution)
    case 'MultiLineString':
      return lineMeasures(geometry, geometry.getCoordinates(), resolution)
    case 'Polygon':
      return areaMeasures(
        geometry,
        geometry.getCoordinates(),
        geometry.getInteriorPoint().getCoordinates(),
        resolution
      )
    case 'MultiPolygon':
      return areaMeasures(
        geometry,
        geometry.getCoordinates().flat(),
        geometry.getInteriorPoints().getFirstCoordinate(),
        resolution
      )
    default:
      return { segments: [] }
  }
}

export function measured(feature, color, resolution) {
  const { total, segments } = measure(feature.getGeometry(), resolution)
  const label = labels(color)
  const styles = []
  if (total) {
    const style = label[total.placement]
    style.setGeometry(new Point(total.coordinate))
    style.getText().setText(total.text)
    styles.push(style)
  }
  for (const [index, { coordinate, text, rotation }] of segments.entries()) {
    const style = label.segment(index)
    style.setGeometry(new Point(coordinate))
    style.getText().setText(text)
    style.getText().setRotation(rotation)
    styles.push(style)
  }
  return styles
}
