import Collection from 'ol/Collection.js'
import {
  altKeyOnly,
  altShiftKeysOnly,
  noModifierKeys,
  platformModifierKeyOnly,
} from 'ol/events/condition.js'
import MultiPoint from 'ol/geom/MultiPoint.js'
import { defaults as defaultInteractions } from 'ol/interaction/defaults.js'
import MouseWheelZoom from 'ol/interaction/MouseWheelZoom.js'
import VectorLayer from 'ol/layer/Vector.js'
import { default as OLMap } from 'ol/Map.js'
import Overlay from 'ol/Overlay.js'
import { fromLonLat, toLonLat } from 'ol/proj.js'
import VectorSource from 'ol/source/Vector.js'
import CircleStyle from 'ol/style/Circle.js'
import Fill from 'ol/style/Fill.js'
import Stroke from 'ol/style/Stroke.js'
import Style from 'ol/style/Style.js'
import View from 'ol/View.js'
import { translate } from '../i18n.js'
import * as Utils from '../utils.js'
import { makeIcon, makePointOverlay } from './icon.js'
import {
  anchorLabel,
  anchorTextPath,
  makeLabel,
  makeTextPath,
  simplifyForText,
} from './label.js'
import TileLayerManager from './tilelayer.js'
import {
  fromOLExtent,
  HIT_TOLERANCE,
  invertPolygon,
  loadFonts,
  mapToBlob,
  popupAnchor,
  readFeature,
  readGeometry,
  rgba,
  targetFeature,
  toOLExtent,
  writeFeature,
} from './utils.js'
import Tooltip from '../ui/tooltip.js'
import { measured } from './measure.js'

const POINT_ZINDEX_OFFSET = 10000
const LABEL_ZINDEX_OFFSET = 2 * POINT_ZINDEX_OFFSET
const HIGHLIGHT_RANK = 1e6

const VERTEX_STYLE = new Style({
  image: new CircleStyle({
    radius: 5,
    fill: new Fill({ color: '#fff' }),
    stroke: new Stroke({ color: '#333', width: 2 }),
  }),
  geometry: (feature) => {
    const geometry = feature.getGeometry()
    return new MultiPoint(geometry.getFlatCoordinates(), geometry.getLayout())
  },
  zIndex: HIGHLIGHT_RANK + 1,
})

const POPUP_ARROW_HEIGHT = 12
const FIT_PADDING = [50, 50, 50, 50]

const popupTemplate = `
  <div class="umap-popup window">
    <ul class="buttons">
        <li><button class="icon icon-16 icon-close" data-close=""></button><span class="sr-only">${translate('Close')}</span></li>
    </ul>
    <aside data-ref=body>
    </aside>
  </div>
`

export class OLProxy {
  constructor(app, element) {
    this.app = app
    this.sources = {}
    this.layers = {}
    this.point = null
    this.selected = new Collection()
    this.edited = new Collection()
    this.map = new OLMap({
      target: element,
      controls: [],
      interactions: defaultInteractions({ mouseWheelZoom: false }).extend([
        new MouseWheelZoom({ onFocusOnly: app.isEmbed }),
      ]),
    })
    // Shares the selected features: measures follow them as they are selected,
    // unselected or modified.
    this.measureLayer = new VectorLayer({
      source: new VectorSource({ features: this.selected }),
      style: (olFeature) => measured(olFeature, olFeature.umapStyles.color),
      declutter: true,
      visible: this.app.measuring,
      zIndex: Number.POSITIVE_INFINITY,
    })
    this.map.addLayer(this.measureLayer)
    this.tilelayers = new TileLayerManager(this)

    this.map.on('pointermove', (event) => this.onPointerMove(event))
    this.map.on('pointerdown', () => this.app.tooltip.close())

    const [container, { body }] = Utils.loadTemplateWithRefs(popupTemplate)
    this.popup = new Overlay({
      element: container,
      positioning: 'bottom-center',
      offset: [0, -POPUP_ARROW_HEIGHT],
      autoPan: {
        animation: {
          duration: 250,
        },
      },
    })
    this.popup.set('body', body)
    this.tooltip = new Tooltip()
    this.map.addOverlay(this.popup)
    container.addEventListener('click', (event) => {
      if (event.target.closest('[data-close]')) this.app.fire('popup:close')
    })
    this.proxyOutgoingEvents()
    this.proxyIncomingEvents()
  }

  proxyIncomingEvents() {
    this.map.on('click', (event) => this.onClick(event))
    this.map.on('singleclick', (event) => {
      if (!platformModifierKeyOnly(event) || this.editor?.activeDrawing) return
      const continuation = this.lineContinuationAtPointer(event)
      if (!continuation) return
      continuation.action()
      // Do not pass the click that started continuation to the new draw interaction.
      return false
    })
    this.map.on('contextmenu', (event) => this.onContextMenu(event))
    this.map.on('loadstart', (event) => {
      this.app.loader.start('map-loading')
    })
    this.map.on('loadend', () => {
      this.app.loader.stop('map-loading')
    })
    // Whoever moves the view: a pan, our own setView, or an overlay panning itself
    // into sight.
    this.map.on('movestart', () => this.app.loader.start('map-moving'))
    this.map.on('moveend', () => this.app.loader.stop('map-moving'))
  }

  featureAt(pixel, options = {}) {
    return this.map.forEachFeatureAtPixel(
      pixel,
      (feature) => (feature.get('interactive') ? feature : undefined),
      { ...options, hitTolerance: HIT_TOLERANCE }
    )
  }

  onPointerMove(event) {
    if (event.dragging) return
    // UI attached to the viewport (controls, panels) also relays its pointer moves to the map.
    const overLayers = event.originalEvent.target.closest('.ol-layers')
    const olFeature = overLayers ? this.featureAt(event.pixel) : undefined
    this.map.getTargetElement().style.cursor = olFeature ? 'pointer' : ''
    this.toggleTooltip(olFeature, event.originalEvent)
    const target = this.app.editEnabled && olFeature && targetFeature(olFeature)
    if (target !== this.hintTarget) {
      this.hintTarget = target
      this.app.tooltip.close()
      if (target) {
        const feature = this.getFeatureById(target.getId())
        this.app.tooltip.open({ content: feature.getHoverEditMessage(), delay: 1000 })
      }
    }
  }

  async startDrawing({ type, style }) {
    await this.editor?.startDrawing(type, this.style(type, style))
  }

  async startHole({ featureId, sourceId }) {
    const olFeature = this.sources[sourceId].getFeatureById(featureId)
    await this.editor?.startHole(olFeature)
  }

  async startShape({ featureId, sourceId }) {
    const olFeature = this.sources[sourceId].getFeatureById(featureId)
    const type = olFeature.getGeometry().getType().replace('Multi', '')
    await this.editor?.startShape(olFeature, type)
  }

  async startContinueLine({ featureId, sourceId, index, atStart }) {
    const olFeature = this.sources[sourceId].getFeatureById(featureId)
    await this.editor?.startContinueLine(olFeature, index, atStart)
  }

  async continueRoute({ featureId, sourceId, atStart }) {
    const olFeature = this.sources[sourceId].getFeatureById(featureId)
    await this.editor?.continueRoute(olFeature, atStart)
  }

  proxyOutgoingEvents() {
    this.app.on('map:resize', () => this.map.updateSize())
    this.app.on('draw:start', async (event) => await this.startDrawing(event.detail))
    this.app.on('draw:hole', async (event) => await this.startHole(event.detail))
    this.app.on('draw:shape', async (event) => await this.startShape(event.detail))
    this.app.on(
      'draw:continueline',
      async (event) => await this.startContinueLine(event.detail)
    )
    this.app.on('draw:route', async () => await this.editor?.startRoute())
    this.app.on(
      'draw:continueroute',
      async (event) => await this.continueRoute(event.detail)
    )
    this.app.on('map:view:set', (event) => {
      const { easing, zoom, coordinates, callback } = event.detail
      this.setView({ coordinates, zoom, easing, callback })
    })
    this.app.on('map:view:fit', (event) => {
      const { easing, zoom, bounds, callback } = event.detail
      this.setView({ bounds, zoom, easing, callback })
    })
    this.app.on('measure:toggle', (event) => {
      this.measureLayer.setVisible(event.detail.measuring)
    })
    this.app.on('popup:show', (event) => {
      const { sourceId, id, content, center, mode } = event.detail
      const olFeature = this.sources[sourceId]?.getFeatureById(id)
      const popupOffsetY = olFeature?.umapStyles.popupOffsetY || 0
      this.popup.setOffset([0, popupOffsetY - POPUP_ARROW_HEIGHT])
      this.popup.setPosition(
        center ? fromLonLat(center) : olFeature && popupAnchor(olFeature.getGeometry())
      )
      const body = this.popup.get('body')
      body.innerHTML = ''
      body.appendChild(content)
      this.popup.element.classList.toggle('umap-popup-large', mode === 'large')
    })
    this.app.on('popup:close', () => this.closePopup())
    this.app.on('map:show:point', (event) => this.showPoint(event.detail))
    this.app.on('map:hide:point', () => this.hidePoint())
    this.app.on('selection:changed', () => this.syncSelection())
    this.app.on('feature:reset', (event) => {
      const { sourceId, geojson } = event.detail
      const olFeature = this.sources[sourceId]?.getFeatureById(geojson.id)
      if (!olFeature) return
      this.redrawFeature(olFeature, geojson)
      olFeature.changed()
    })
  }

  get view() {
    return this.map.getView()
  }

  set zoom(value) {
    this.view.setZoom(value)
  }

  get zoom() {
    return this.view.getZoom()
  }

  get bounds() {
    return fromOLExtent(this.view.calculateExtent())
  }

  get center() {
    return toLonLat(this.view.getCenter())
  }

  getBoundsZoom(bounds) {
    const extent = toOLExtent(bounds)
    const resolution = this.view.getResolutionForExtent(extent, this.map.getSize())
    return this.view.getZoomForResolution(resolution)
  }

  setView({ coordinates, bounds, zoom, easing, callback }) {
    if (easing === undefined) easing = this.app.getProperty('easing')
    const duration = easing ? 500 : 0
    const id = Math.random()
    this.app.loader.start(id)
    const settled = () => {
      this.app.loader.stop(id)
      callback?.()
    }
    if (bounds) {
      const extent = toOLExtent(bounds)
      this.view.fit(extent, {
        duration,
        padding: FIT_PADDING,
        callback: settled,
      })
    } else if (easing) {
      this.view.animate({ center: fromLonLat(coordinates), zoom, duration }, settled)
    } else {
      // setCenter/setZoom are synchronous, with no animation callback.
      this.view.setCenter(fromLonLat(coordinates))
      if (zoom !== undefined) this.view.setZoom(zoom)
      settled()
    }
  }

  handleLimitBounds() {
    const limit = this.app.properties.limitBounds || {}
    const bbox = [limit.west, limit.south, limit.east, limit.north].map(
      Number.parseFloat
    )
    const base = this.tilelayers.current?.getMinZoom()
    const options = {
      center: this.view.getCenter(),
      zoom: this.view.getZoom(),
      minZoom: Number.isFinite(base) ? base : 0,
      maxZoom: this.view.getMaxZoom(),
      projection: this.view.getProjection(),
    }
    const extent = toOLExtent(bbox)
    this.limitExtent = extent.every(Number.isFinite) ? extent : undefined
    if (this.limitExtent) {
      options.extent = this.limitExtent
      const resolution = this.view.getResolutionForExtent(
        this.limitExtent,
        this.map.getSize()
      )
      options.minZoom = Math.max(
        options.minZoom,
        this.view.getZoomForResolution(resolution)
      )
    }
    // OL View does not have a setExtent, so need to recreate a new one…
    this.map.setView(new View(options))
  }

  getGeoContext() {
    const [west, south, east, north] = this.bounds
    const [lon, lat] = this.center
    return {
      // southwest_lng,southwest_lat,northeast_lng,northeast_lat
      bbox: `${west},${south},${east},${north}`,
      north,
      east,
      south,
      west,
      lat,
      lon,
      lng: lon,
      zoom: this.zoom,
      left: west,
      bottom: south,
      right: east,
      top: north,
    }
  }

  position(a, b, c) {}
  get container() {
    return this.map.getViewport()
  }

  focus() {
    this.map.getTargetElement().focus()
  }

  hasFocus() {
    return document.activeElement === this.map.getTargetElement()
  }

  getFeatureById(id) {
    for (const layer of this.app.layers.tree) {
      if (layer.features.has(id)) {
        return layer.features.get(id)
      }
    }
  }

  attachUI(container) {
    this.container.appendChild(container)
    // A UI interaction (slider drag, wheel over a panel) bubbles to the viewport where the map
    // listens, and pans/zooms it. Stop the events the map acts on — the same ones OL checks to
    // skip its stopevent overlay.
    for (const type of ['pointerdown', 'wheel', 'keydown']) {
      container.addEventListener(type, (event) => event.stopPropagation())
    }
  }

  async render() {
    // Focusing from within an iframe steals the focus from the host page and
    // scrolls it to the map.
    if (!this.app.isEmbed) this.focus()
    await loadFonts()
    await this.initCenter()
    const updateHash = () => {
      const [lng, lat] = this.center
      this.app.fire('map:view:updated', {
        // parseFloat drops trailing zeros so a round zoom stays `7`, not `7.00`.
        zoom: Number.parseFloat(this.zoom.toFixed(2)),
        coordinate: [lng.toFixed(6), lat.toFixed(6)],
      })
    }
    // OL has no zoomend, and we want only round zoom events.
    let lastZoom = Math.round(this.zoom)
    // OL emits a movend at its first render, even if the view hasn't changed, and this
    // can make dynamic remote data to be fetched twice.
    let firstRenderSeen = false
    this.map.on('moveend', () => {
      updateHash()
      if (!firstRenderSeen) {
        firstRenderSeen = true
        return
      }
      this.app.fire('map:moveend')
      const zoom = Math.round(this.zoom)
      if (zoom !== lastZoom) {
        lastZoom = zoom
        this.app.fire('map:zoomend')
      }
    })
    await this.tilelayers.init(this.app.properties.tilelayers)
    this.handleLimitBounds()
  }

  setDefaultCenter() {
    this.setView({
      coordinates: this.app.properties.center,
      zoom: this.app.getProperty('zoom'),
      easing: false,
    })
  }

  async initCenter() {
    this.setDefaultCenter()

    if (this.app.properties.hash && window.location.hash) {
      // FIXME An invalid hash will cause the load to fail
      this.app.hash.parse()
    } else if (
      this.app.properties.defaultView === 'locate' &&
      !this.app.properties.noControl
    ) {
      await this.toggleLocate()
    } else if (this.app.properties.defaultView === 'data') {
      this.app.onceDataLoaded(() => this.app.fitDataBounds())
    } else if (this.app.properties.defaultView === 'latest') {
      this.app.onceDataLoaded(() => {
        if (!this.app.hasData()) return
        // TODO: uMap.latestFeature ?
        const datalayer = this.app.layers.tree.visible().first()
        if (datalayer) {
          const feature = datalayer.features.last()
          if (feature) {
            feature.zoomTo({
              callback: this.app.properties.noControl ? null : () => feature.view(),
            })
            return
          }
        }
      })
    }
  }

  initEditTools() {}
  async enableEdit() {
    const { default: Editor } = await import('./edit.js')
    this.editor = new Editor(this.map, this)
    this.editor.enable()
    this.focus()
  }

  disableEdit() {
    this.editor.disable()
  }

  onEscape() {
    const drawing = this.editor?.activeDrawing
    if (!drawing) return false
    // Commit what has been drawn so far.
    drawing.finishDrawing()
    this.editor.endDrawing()
    return true
  }

  // An OL feature can be recreated, eg. when its feature moves to another
  // datalayer, or be absent, eg. when filtered out: resync from the app selection
  // whenever the sources change.
  syncSelection() {
    const { selection } = this.app
    const resolve = (features) =>
      features.map((feature) => this.findOLFeature(feature.id)).filter(Boolean)
    const previous = [...this.selected.getArray()]
    const selected = resolve(selection.features)
    const edited = resolve(
      selection.features.filter((feature) => selection.isEdited(feature))
    )
    const same = (collection, olFeatures) =>
      collection.getLength() === olFeatures.length &&
      olFeatures.every((olFeature, index) => olFeature === collection.item(index))
    if (same(this.selected, selected) && same(this.edited, edited)) return
    this.selected.clear()
    this.selected.extend(selected)
    this.edited.clear()
    this.edited.extend(edited)
    this.restyle([...previous, ...selected])
  }

  findOLFeature(id) {
    for (const source of Object.values(this.sources)) {
      const olFeature = source.getFeatureById(id)
      if (olFeature) return olFeature
    }
  }

  hasLayer(id) {
    const layers = Object.values(this.layers[id] || {})
    if (!layers.length) return false
    // All layers added/removed together, so testing one is enough.
    return this.map.getLayers().getArray().includes(layers[0])
  }

  showLayer(id) {
    if (this.hasLayer(id)) return
    const layers = Object.values(this.layers[id] || {})
    for (const layer of layers) {
      this.map.addLayer(layer)
    }
  }

  hideLayer(id) {
    const layers = Object.values(this.layers[id] || {})
    if (!layers.length) return
    for (const layer of layers) {
      this.map.removeLayer(layer)
    }
  }

  showPoint({ coordinate, color }) {
    if (!this.point) {
      this.point = makePointOverlay()
      this.map.addOverlay(this.point)
    }
    this.point.getElement().style.borderColor = color
    this.point.setPosition(fromLonLat(coordinate))
  }

  // Overlays are anchored to a coordinate: dragging a feature would leave them
  // behind, pointing at where it no longer is.
  hideOverlays() {
    this.app.fire('popup:close')
    this.hidePoint()
  }

  hidePoint() {
    this.point?.setPosition(undefined)
  }

  deleteLayer(id) {
    this.hideLayer(id)
    delete this.layers[id]
    delete this.sources[id]
  }

  reorderLayers() {
    const datalayers = Array.from(this.app.layers.tree)
    let zIndex = datalayers.length
    for (const datalayer of datalayers) {
      const OLLayers = Object.values(this.layers[datalayer.id] || {})
      if (!OLLayers.length) continue
      for (const layer of OLLayers) {
        const offset = layer.get('zIndexOffset') || 0
        layer.setZIndex(zIndex + offset)
      }
      zIndex--
    }
  }

  OLFeatureToGeojson(olFeature) {
    return writeFeature(olFeature)
  }

  pullGeometry(olFeature) {
    const feature = this.getFeatureById(olFeature.getId())
    if (!feature) return
    const { geometry } = this.OLFeatureToGeojson(olFeature)
    feature.onCommit(geometry)
    // The committed geometry is rounded: keep the map on the same coordinates
    // as the data, eg. for matching a vertex under the pointer.
    olFeature.setGeometry(readGeometry(geometry))
  }

  pushGeometry(layerId, featureId, geometry) {
    const olFeature = this.sources[layerId]?.getFeatureById(featureId)
    if (!olFeature) return
    olFeature.setGeometry(readGeometry(geometry))
  }

  onZoomEnd(id) {
    // No-op for now: OL has no cluster recompute, and zoom-based show/hide
    // (fromZoom/toZoom) is not wired on the OL side yet.
  }

  lineContinuationAtPointer({ pixel }) {
    if (!this.app.editEnabled) return
    const hit = this.editor?.editedVertexAtPointer(pixel)
    if (!hit) return
    const feature = this.getFeatureById(hit.feature.getId())
    return feature?.getLineContinuation?.({ vertex: toLonLat(hit.vertex) })
  }

  onClick(event) {
    // An editable route waypoint can lie outside the rendered route.
    if (platformModifierKeyOnly(event) && this.lineContinuationAtPointer(event)) return
    const olFeature = this.featureAt(event.pixel)
    if (!olFeature) {
      this.app.selection.clear()
      return
    }
    const geometry = olFeature.getGeometry()
    // A point is anchored where it is drawn, which differs from its data position
    // once spiderfied.
    const anchor =
      geometry.getType() === 'Point' ? geometry.getCoordinates() : event.coordinate
    const target = targetFeature(olFeature)
    if (target) {
      this.onFeatureClick(target.getId(), event, anchor)
    } else {
      // Several features under one marker: the click spreads or zooms them, it opens nothing.
      this.app.fire('popup:close')
      import('./cluster.js').then((Cluster) => {
        this.spider ??= new Cluster.Spider(this.map)
        Cluster.onClick(olFeature, {
          map: this.map,
          spider: this.spider,
          app: this.app,
        })
      })
    }
  }

  onFeatureClick(id, event, anchor) {
    if (!id) return
    const uFeature = this.getFeatureById(id)
    if (!uFeature) return
    if (altKeyOnly(event)) {
      uFeature.toggleEditing()
    } else if (altShiftKeysOnly(event)) {
      uFeature.datalayer.edit()
    } else if (noModifierKeys(event) && !this.map.editTools?.drawing()) {
      // Events carry geographic lon/lat; the proxy converts to/from its projection.
      uFeature.view({ center: toLonLat(anchor) })
    }
  }

  onContextMenu(event) {
    event.originalEvent.preventDefault()
    const [lng, lat] = toLonLat(event.coordinate)
    const appEvent = {
      lat,
      lng,
      pixel: [event.originalEvent.clientX, event.originalEvent.clientY],
    }
    const olFeature = this.featureAt(event.pixel)
    const target = olFeature && targetFeature(olFeature)
    const feature = target && this.getFeatureById(target.getId())
    const vertex = this.editor?.vertexAtPointer()
    if (vertex) appEvent.vertex = toLonLat(vertex)
    if (feature) feature.onContextMenu(appEvent)
    else this.app.onContextMenu(appEvent)
  }

  removeFeature(id, featureId) {
    const olFeature = this.sources[id]?.getFeatureById(featureId)
    if (!olFeature) return
    this.sources[id].removeFeature(olFeature)
    this.syncSelection()
  }

  clearLayer(id) {
    const source = this.sources[id]
    if (source) source.clear()
  }

  createLabelLayer(source, style = (feature) => feature.umapStyles.label) {
    return new VectorLayer({
      source,
      style,
      zIndexOffset: LABEL_ZINDEX_OFFSET,
      declutter: 'labels',
    })
  }

  createPathLayer(source) {
    return new VectorLayer({
      source,
      style: (feature) => {
        if (this.isPoint(feature)) return null
        const { current, textPath } = feature.umapStyles
        return [].concat(current, textPath ?? [])
      },
      editable: true,
    })
  }

  async createLayer(datalayer) {
    const source = new VectorSource()
    this.sources[datalayer.id] = source
    const layers = {}

    if (datalayer.Type?.type === 'Heat') {
      const { createHeatmapLayer } = await import('./heat.js')
      layers.heat = createHeatmapLayer(source)
    } else if (datalayer.Type?.type === 'Cluster') {
      const { createClusterLayer } = await import('./cluster.js')
      layers.cluster = createClusterLayer(source, POINT_ZINDEX_OFFSET)
      layers.label = this.createLabelLayer(source, (feature) =>
        this.isPoint(feature) ? null : feature.umapStyles.label
      )
      layers.path = this.createPathLayer(source)
    } else {
      layers.point = new VectorLayer({
        source,
        style: (feature) => {
          if (!this.isPoint(feature)) return null
          const { current, textPath } = feature.umapStyles
          return [].concat(current, textPath ?? [])
        },
        zIndexOffset: POINT_ZINDEX_OFFSET,
        editable: true,
      })
      layers.path = this.createPathLayer(source)
      layers.label = this.createLabelLayer(source)
    }
    this.layers[datalayer.id] = layers
    this.reorderLayers()
  }

  isPoint(feature) {
    const type = feature.getGeometry().getType()
    return type === 'Point' || type === 'MultiPoint'
  }

  geojsonToOL(geojson) {
    const olFeature = readFeature(geojson)
    this.applyGeojson(olFeature, geojson)
    return olFeature
  }

  addFeature(id, geojson) {
    this.sources[id].addFeature(this.geojsonToOL(geojson))
    this.syncSelection()
  }

  redraw(id, geojson) {
    const source = this.sources[id]
    if (!source) return
    // Before addFeatures, so a (re)cluster uses the new config.
    source.set('umapConfig', geojson.style)
    // Reflect geojson in visible features on the map (eg. some can be
    // filtered out from the databrowser).
    const wanted = new Set(geojson.features.map((feature) => feature.id))
    source.removeFeatures(
      source.getFeatures().filter((olFeature) => !wanted.has(olFeature.getId()))
    )
    const added = []
    for (const feature of geojson.features) {
      const olFeature = source.getFeatureById(feature.id)
      if (olFeature) this.redrawFeature(olFeature, feature)
      else added.push(this.geojsonToOL(feature))
    }
    source.addFeatures(added)
    this.syncSelection()
  }

  redrawFeature(olFeature, geojson) {
    olFeature.setGeometry(readGeometry(geojson.geometry))
    this.applyGeojson(olFeature, geojson)
  }

  applyGeojson(olFeature, geojson) {
    const { style, route } = geojson
    const render = (properties) =>
      route
        ? this.routeStyle(properties, route)
        : this.style(geojson.geometry.type, properties)
    const base = render(style)
    const highlight = render({ ...style, ...geojson.highlight, rank: HIGHLIGHT_RANK })
    olFeature.umapStyles = {
      base: base.style,
      highlight: highlight.style,
      edit: [].concat(highlight.style, VERTEX_STYLE),
      color: base.color,
      textPath: base.textPath,
      label: base.label,
      popupOffsetY: base.popupOffsetY,
    }
    const interactive = style.interactive !== false
    olFeature.setProperties(
      {
        umapLabel: style.label,
        interactive,
        editable: interactive && !geojson.readonly,
        route,
      },
      true // Do not ask for rerender, here, it will be donne on the next line.
    )
    this.applyStyle(olFeature)
  }

  isHighlighted(olFeature) {
    return this.selected.getArray().includes(olFeature)
  }

  applyStyle(olFeature) {
    const styles = olFeature.umapStyles
    const isEdited = this.edited.getArray().includes(olFeature)
    const isHighlighted = this.isHighlighted(olFeature)
    if (isEdited) styles.current = styles.edit
    else if (isHighlighted) styles.current = styles.highlight
    else styles.current = styles.base
  }

  restyle(olFeatures) {
    for (const olFeature of olFeatures) this.applyStyle(olFeature)
    for (const layers of Object.values(this.layers)) {
      for (const layer of Object.values(layers)) layer.changed()
    }
    this.map.dispatchEvent('umap:highlight')
  }

  closePopup() {
    this.popup.setPosition(undefined)
    this.focus()
  }

  style(type, properties) {
    const zIndex = properties.rank
    const textPath = makeTextPath(properties.textPath, zIndex)
    const label = makeLabel(properties.label, zIndex)
    const texts = [textPath, label].filter(Boolean)
    if (type === 'Point') {
      const icon = makeIcon(properties, zIndex)
      if (label) anchorLabel(label, icon.textAnchor, properties.label.direction)
      if (textPath) {
        anchorTextPath(textPath, icon.textAnchor, properties.textPath.offset)
      }
      return {
        style: icon.style,
        textPath,
        label,
        popupOffsetY: icon.popupOffsetY,
        color: properties.color,
      }
    }
    for (const t of texts) {
      t.setGeometry((feature) => simplifyForText(feature.getGeometry(), this.zoom))
    }
    const stroke =
      properties.stroke === false
        ? undefined
        : new Stroke({
            color: rgba(properties.color, properties.opacity),
            width: properties.weight,
            lineDash: properties.dashArray?.split(',').map(Number),
          })
    const fill =
      properties.fill === false
        ? undefined
        : new Fill({
            color: rgba(
              properties.fillColor || properties.color,
              properties.fillOpacity
            ),
          })
    const style = properties.mask
      ? [
          new Style({ geometry: (f) => invertPolygon(f.getGeometry()), fill, zIndex }),
          new Style({ stroke, zIndex }),
        ]
      : [new Style({ stroke, fill, zIndex })]
    return { style, textPath, label, popupOffsetY: 0, color: properties.color }
  }

  // A route feature holds its waypoints, the routed line is drawn from the route.
  routeStyle(properties, route) {
    const rendered = this.style('LineString', properties)
    const geometry = readGeometry(route.geometry)
    for (const text of [rendered.textPath, rendered.label].filter(Boolean)) {
      text.setGeometry(() => simplifyForText(geometry, this.zoom))
    }
    for (const style of rendered.style) style.setGeometry(geometry)
    return rendered
  }

  get hasExtent() {
    return Boolean(this.limitExtent)
  }

  getExtentBBoxString() {
    // southwest_lng,southwest_lat,northeast_lng,northeast_lat
    if (!this.limitExtent) return
    return fromOLExtent(this.limitExtent).join(',')
  }

  toggleFullscreen() {
    const doc = this.map.getOwnerDocument()
    if (doc.fullscreenElement) {
      doc.exitFullscreen()
    } else {
      this.map.getTargetElement().requestFullscreen()
    }
  }

  toBlob(type) {
    return mapToBlob(this.map, type)
  }

  async toggleLocate() {
    const { toggle } = await import('./geolocation.js')
    await toggle(this.map, this.app)
  }

  toggleTooltip(olFeature, originalEvent) {
    const label = olFeature?.get('umapLabel')
    if (!label?.text || label.show !== null) {
      if (this.hovered) {
        this.tooltip.close()
        this.hovered = null
      }
      return
    }
    const at = [originalEvent.clientX, originalEvent.clientY]
    if (this.hovered === olFeature) {
      this.tooltip.anchorAt(at, label.direction)
    } else {
      this.hovered = olFeature
      this.tooltip.open({
        content: label.text,
        at,
        position: label.direction,
        white: true,
        duration: Number.POSITIVE_INFINITY,
      })
    }
  }
}
