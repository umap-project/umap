import { unByKey } from 'ol/Observable.js'
import { equals } from 'ol/coordinate.js'
import { platformModifierKeyOnly, singleClick } from 'ol/events/condition.js'
import LineString from 'ol/geom/LineString.js'
import MultiLineString from 'ol/geom/MultiLineString.js'
import MultiPolygon from 'ol/geom/MultiPolygon.js'
import DoubleClickZoom from 'ol/interaction/DoubleClickZoom.js'
import Draw from 'ol/interaction/Draw.js'
import Modify from 'ol/interaction/Modify.js'
import Snap from 'ol/interaction/Snap.js'
import Translate from 'ol/interaction/Translate.js'
import CircleStyle from 'ol/style/Circle.js'
import Fill from 'ol/style/Fill.js'
import Stroke from 'ol/style/Stroke.js'
import Style from 'ol/style/Style.js'
import ContinueLine from './continueline.js'
import DrawHole from './hole.js'
import { measured } from './measure.js'
import DrawRoute from './route.js'
import { PENDING_STROKE, rgba, targetFeature } from './utils.js'

// Draw makes the pointer the last vertex of a line, and the one before the
// closing vertex of a polygon ring.
function splitAtPointer(geometry) {
  const isPolygon = geometry.getType() === 'Polygon'
  const coordinates = isPolygon
    ? geometry.getCoordinates()[0]
    : geometry.getCoordinates()
  const pointer = coordinates.length - (isPolygon ? 2 : 1)
  return {
    committed: new LineString(coordinates.slice(0, pointer)),
    pending: new LineString(coordinates.slice(pointer - 1)),
  }
}

function sketched(styles) {
  const fills = styles
    .filter((style) => style.getFill())
    .map((style) => new Style({ geometry: style.getGeometry(), fill: style.getFill() }))
  const stroke = styles.find((style) => style.getStroke())?.getStroke()
  if (!stroke) return fills
  return [
    ...fills,
    new Style({
      geometry: (olFeature) => splitAtPointer(olFeature.getGeometry()).committed,
      stroke,
    }),
    new Style({
      geometry: (olFeature) => splitAtPointer(olFeature.getGeometry()).pending,
      stroke: PENDING_STROKE,
    }),
  ]
}

function styleOf(olFeature) {
  const { base, color } = olFeature.umapStyles
  return { style: base, color }
}

// A polygon ring repeats its first point to close itself (eg. a triangle has 4).
function isValidGeometry(geometry) {
  switch (geometry.getType()) {
    case 'Polygon':
      return geometry.getCoordinates()[0].length >= 4
    case 'LineString':
      return geometry.getCoordinates().length >= 2
    default:
      return true
  }
}

function appendShape(olFeature, shape) {
  const geometry = olFeature.getGeometry()
  switch (geometry.getType()) {
    case 'MultiLineString':
      geometry.appendLineString(shape)
      break
    case 'MultiPolygon':
      geometry.appendPolygon(shape)
      break
    case 'LineString':
      olFeature.setGeometry(new MultiLineString([geometry, shape]))
      break
    case 'Polygon':
      olFeature.setGeometry(new MultiPolygon([geometry, shape]))
      break
  }
}

export default class Editor {
  constructor(map, proxy) {
    this.map = map
    this.proxy = proxy
    this.watched = new Map()
    this.listeners = []
    this._activeDrawing = null
    this.doubleClickZoom = this.map
      .getInteractions()
      .getArray()
      .find((interaction) => interaction instanceof DoubleClickZoom)
  }

  get activeDrawing() {
    return this._activeDrawing
  }

  set activeDrawing(interaction) {
    this._activeDrawing = interaction
    this.doubleClickZoom?.setActive(!interaction)
    if (interaction) this.pauseInteractions()
    else this.resumeInteractions()
  }

  disable() {
    unByKey(this.listeners)
    this.map.removeInteraction(this.translate)
    this.map.removeInteraction(this.modify)
    this.map.getViewport().classList.remove('umap-vertex-hover')
    for (const snap of this.watched.values()) this.map.removeInteraction(snap)
  }

  enable() {
    const edited = this.proxy.edited
    // In a cluster layer, a marker is drawn by a copy standing for it.
    this.translate = new Translate({
      filter: (drawn) => {
        const target = targetFeature(drawn)
        // A route is only moved through its waypoints.
        return edited.getArray().includes(target) && !target.get('route')
      },
    })
    this.map.addInteraction(this.translate)
    this.translate.on('translatestart', () => this.proxy.hideOverlays())
    this.translate.on('translateend', (event) => {
      const { startCoordinate: start, coordinate: end } = event
      if (start[0] === end[0] && start[1] === end[1]) return
      for (const drawn of event.features.getArray()) {
        const target = targetFeature(drawn)
        if (target !== drawn) target.setGeometry(drawn.getGeometry().clone())
        this.proxy.pullGeometry(target)
      }
    })

    // A point has no vertex to edit, and is moved by Translate.
    this.modify = new Modify({
      features: edited,
      filter: (olFeature) => olFeature.getGeometry().getType() !== 'Point',
      // Dragging a segment is left to Translate; a vertex is inserted on demand only.
      insertVertexCondition: platformModifierKeyOnly,
      deleteCondition: (event) => {
        if (!platformModifierKeyOnly(event) || !singleClick(event)) return false
        return !this.continueLineAtVertex()
      },
    })
    this.map.addInteraction(this.modify)
    // Modify draws its handle in its overlay only while the pointer is on a vertex.
    const handles = this.modify.getOverlay().getSource()
    const viewport = this.map.getViewport()
    handles.on('addfeature', () => viewport.classList.add('umap-vertex-hover'))
    handles.on('removefeature', () => viewport.classList.remove('umap-vertex-hover'))
    this.modify.on('modifystart', () => this.proxy.hideOverlays())
    this.modify.on('modifyend', (event) => {
      for (const olFeature of event.features.getArray()) this.onModified(olFeature)
    })

    const layers = this.map.getLayers()
    layers.forEach((layer) => this.watch(layer))
    this.listeners = [
      layers.on('add', (event) => this.watch(event.element)),
      layers.on('remove', (event) => this.unwatch(event.element)),
    ]
  }

  watch(layer) {
    if (!layer.get('editable')) return
    const source = layer.getSource()
    if (this.watched.has(source)) return
    const snap = new Snap({ source })
    this.watched.set(source, snap)
    // OL serves the last added interaction first: Snap after Modify, or nothing snaps.
    this.map.addInteraction(snap)
  }

  unwatch(layer) {
    if (!layer.get('editable')) return
    const source = layer.getSource()
    const snap = this.watched.get(source)
    if (snap) this.map.removeInteraction(snap)
    this.watched.delete(source)
  }

  onModified(olFeature) {
    if (olFeature.get('route')) {
      const uFeature = this.proxy.getFeatureById(olFeature.getId())
      const geojson = this.proxy.OLFeatureToGeojson(olFeature)
      uFeature.setRoute(geojson.geometry.coordinates)
    } else {
      this.proxy.pullGeometry(olFeature)
    }
  }

  // Besides the drawn geometry, Draw renders the pointer as a point, and a polygon
  // also as a line.
  drawingStyle(type, { style, color }) {
    const drawn = type === 'Point' ? style : sketched(style)
    const pointer = new Style({
      image: new CircleStyle({
        radius: 5,
        stroke: new Stroke({ color }),
        fill: new Fill({ color: rgba(color, 0.2) }),
        declutterMode: 'none',
      }),
    })
    return (olFeature) => {
      const sketchType = olFeature.getGeometry().getType()
      if (sketchType !== type) return sketchType === 'Point' ? [pointer] : []
      if (this.proxy.app.measuring) return [...drawn, ...measured(olFeature, color)]
      return drawn
    }
  }

  // Snap stays on: drawing snaps to existing features too.
  pauseInteractions() {
    this.translate.setActive(false)
    this.modify.setActive(false)
  }

  resumeInteractions() {
    this.translate.setActive(true)
    this.modify.setActive(true)
  }

  async startRoute() {
    if (this.activeDrawing) return
    const drawRoute = new DrawRoute(this.map)
    const datalayer = await this.proxy.app.defaultEditDataLayer()
    const route = datalayer.makeRoute()
    if (!(await route.askForRouteSettings())) return route.del(false)
    const onFinished = drawRoute.start(route)
    this.activeDrawing = drawRoute.draw
    const finished = await onFinished
    this.endDrawing()
    if (route.isDraft()) route.del(false)
    else if (finished) route.edit()
  }

  async continueRoute(olFeature, atStart) {
    if (this.activeDrawing) return
    const drawRoute = new DrawRoute(this.map)
    const route = this.proxy.getFeatureById(olFeature.getId())
    const waypoints = olFeature.getGeometry().getCoordinates()
    const onFinished = drawRoute.start(route, waypoints, atStart)
    this.activeDrawing = drawRoute.draw
    await onFinished
    this.endDrawing()
  }

  async startHole(olFeature) {
    const drawHole = new DrawHole(
      this.map,
      olFeature,
      this.drawingStyle('Polygon', styleOf(olFeature))
    )
    const promise = drawHole.start()
    this.activeDrawing = drawHole.draw
    promise.then((geometry) => {
      this.activeDrawing = null
      if (geometry) this.proxy.pullGeometry(olFeature)
    })
  }

  async startShape(olFeature, type) {
    if (this.activeDrawing) return
    this.proxy.focus()
    const draw = new Draw({
      type,
      stopClick: true,
      style: this.drawingStyle(type, styleOf(olFeature)),
    })
    draw.getOverlay().setDeclutter(true)
    this.activeDrawing = draw
    this.map.addInteraction(draw)
    this._moveSnapToTop()
    draw.on('drawend', (event) => {
      appendShape(olFeature, event.feature.getGeometry())
      this.endDrawing()
      this.proxy.pullGeometry(olFeature)
    })
    draw.on('drawabort', () => this.endDrawing())
  }

  async startDrawing(type, styles) {
    if (this.activeDrawing) return
    // Allow for Escape to be catched by the app listener.
    this.proxy.focus()
    const draw = new Draw({
      type,
      stopClick: true,
      style: this.drawingStyle(type, styles),
    })
    draw.getOverlay().setDeclutter(true)
    this.activeDrawing = draw
    this.map.addInteraction(draw)
    this._moveSnapToTop()
    draw.on('drawend', (event) => {
      this.endDrawing()
      if (!isValidGeometry(event.feature.getGeometry())) return
      this.proxy.app.fire('feature:create', {
        geojson: this.proxy.OLFeatureToGeojson(event.feature),
      })
    })
    draw.on('drawabort', () => this.endDrawing())
  }

  endDrawing() {
    if (!this.activeDrawing) return
    this.map.removeInteraction(this.activeDrawing)
    document.querySelector('.umap-edit-bar .drawing-tool.on')?.classList.remove('on')
    this.activeDrawing = null
  }

  vertexAtPointer() {
    const handle = this.modify.getOverlay().getSource().getFeatures()[0]
    return handle?.getGeometry().getCoordinates()
  }

  continueLineAtVertex() {
    const handle = this.modify.getOverlay().getSource().getFeatures()[0]
    if (!handle?.get('existing')) return false
    const [feature, ...others] = handle.get('features')
    if (!feature || others.length || feature.get('route')) return false

    const geometry = feature.getGeometry()
    const type = geometry.getType()
    if (type !== 'LineString' && type !== 'MultiLineString') return false
    const lines = type === 'MultiLineString' ? geometry.getLineStrings() : [geometry]
    const vertex = handle.getGeometry().getCoordinates().slice(0, 2)
    for (const [index, line] of lines.entries()) {
      const atStart = equals(vertex, line.getFirstCoordinate())
      if (!atStart && !equals(vertex, line.getLastCoordinate())) continue

      // Let Modify finish dispatching the click before changing the interactions.
      queueMicrotask(() => this.startContinueLine(feature, index, atStart))
      return true
    }
    return false
  }

  async startContinueLine(olFeature, index, atStart) {
    this.proxy.edited.remove(olFeature)
    this.proxy.restyle([olFeature])
    const continueLine = new ContinueLine(
      this.map,
      olFeature,
      index,
      atStart,
      this.drawingStyle('LineString', styleOf(olFeature))
    )
    const promise = continueLine.start()
    this.activeDrawing = continueLine.draw
    this._moveSnapToTop()
    promise.then((geometry) => {
      this.activeDrawing = null
      if (geometry) this.proxy.pullGeometry(olFeature)
      this.proxy.syncSelection()
    })
  }

  // Snap must be the last interaction to intercept coordinates before Draw/Modify.
  _moveSnapToTop() {
    for (const snap of this.watched.values()) {
      this.map.removeInteraction(snap)
      this.map.addInteraction(snap)
    }
  }
}
