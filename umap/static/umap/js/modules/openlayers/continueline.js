import LineString from 'ol/geom/LineString.js'
import MultiLineString from 'ol/geom/MultiLineString.js'
import Draw from 'ol/interaction/Draw.js'

export default class ContinueLine {
  constructor(map, feature, index, atStart, style) {
    this.map = map
    this.feature = feature
    this.index = index
    this.atStart = atStart
    this.style = style
  }

  start() {
    this.originalGeometry = this.feature.getGeometry().clone()
    this.isMulti = this.originalGeometry.getType() === 'MultiLineString'
    const ring = this.isMulti
      ? this.originalGeometry.getCoordinates()[this.index]
      : this.originalGeometry.getCoordinates()
    // Draw#extend grows from the last vertex and wants a plain LineString; feed it
    // the ring, reversed when we continue from its first vertex.
    this.feature.setGeometry(new LineString(this.atStart ? [...ring].reverse() : ring))
    this.draw = new Draw({ type: 'LineString', stopClick: true, style: this.style })
    this.map.addInteraction(this.draw)
    this.draw.extend(this.feature)
    return new Promise((resolve) => {
      this.draw.on('drawend', () => {
        this.map.removeInteraction(this.draw)
        resolve(this.commit())
      })
      this.draw.on('drawabort', () => {
        this.map.removeInteraction(this.draw)
        this.feature.setGeometry(this.originalGeometry)
        resolve(null)
      })
    })
  }

  commit() {
    let ring = this.feature.getGeometry().getCoordinates()
    if (this.atStart) ring = [...ring].reverse()
    if (this.isMulti) {
      const coordinates = this.originalGeometry.getCoordinates()
      coordinates[this.index] = ring
      this.feature.setGeometry(new MultiLineString(coordinates))
    } else {
      this.feature.setGeometry(new LineString(ring))
    }
    return this.feature.getGeometry()
  }
}
