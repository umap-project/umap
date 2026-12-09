import { unByKey } from 'ol/Observable.js'
import LineString from 'ol/geom/LineString.js'
import Draw from 'ol/interaction/Draw.js'
import Snap from 'ol/interaction/Snap.js'
import { toLonLat } from 'ol/proj.js'
import VectorSource from 'ol/source/Vector.js'
import Style, { createEditingStyle } from 'ol/style/Style.js'
import { PENDING_STROKE } from './utils.js'

const POINTER = createEditingStyle().Point

export default class DrawRoute {
  constructor(map) {
    this.map = map
    // Holds the raw Draw sketch points; the renderer displays the waypoints.
    this.source = new VectorSource()
  }

  start(feature) {
    this.feature = feature
    this.draw = new Draw({
      source: this.source,
      type: 'Point',
      stopClick: true,
      style: (pointer) => this.sketchStyle(pointer),
    })
    this.snap = new Snap({ source: this.source })
    this.map.addInteraction(this.draw)
    this.map.addInteraction(this.snap)
    this.removeKey = this.map.getInteractions().on('remove', (event) => {
      if (event.element === this.draw) this.stop()
    })
    this.waypoints = []
    return new Promise((resolve) => {
      this.resolve = resolve
      this.draw.on('drawend', (event) => {
        if (this.onDrawEnd(event)) this.resolve(true)
      })
    })
  }

  stop() {
    unByKey(this.removeKey)
    this.map.removeInteraction(this.snap)
    this.resolve?.(false)
  }

  sketchStyle(pointer) {
    const lastPoint = this.waypoints.at(-1)
    if (!lastPoint) return POINTER
    const pending = new LineString([lastPoint, pointer.getGeometry().getCoordinates()])
    return [...POINTER, new Style({ geometry: pending, stroke: PENDING_STROKE })]
  }

  onDrawEnd(event) {
    const coordinate = event.feature.getGeometry().getCoordinates()
    const lastPoint = this.waypoints.at(-1)
    if (coordinate[0] === lastPoint?.[0] && coordinate[1] === lastPoint?.[1]) {
      return true
    }
    this.waypoints.push(coordinate)
    this.feature.setRoute(Array.from(this.waypoints, (coord) => toLonLat(coord)))
  }
}
