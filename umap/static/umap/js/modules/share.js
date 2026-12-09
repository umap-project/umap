import { Alert } from '../components/alerts/alert.js'
import * as DOMUtils from './domutils.js'
import { MutatingForm } from './form/builder.js'
import { EXPORT_FORMATS } from './formatter.js'
import { translate } from './i18n.js'
import { ControlManager } from './ui/controls.js'
import * as Copiable from '../components/copiable.js' // Register the webcomponents copiable-input/-textarea.
import * as Utils from './utils.js'

const IMAGE_FORMATS = {
  png: 'image/png',
  jpg: 'image/jpeg',
}

export default class Share {
  constructor(app) {
    this.app = app
  }

  build() {
    const downloadUrl = this.app.urls.get('map_download', {
      map_id: this.app.id,
    })
    const [container, { shortUrl, list, customLink, textarea, iframeOptionsWrapper }] =
      DOMUtils.loadTemplateWithRefs(`
      <div>
        <h3><i class="icon icon-16 icon-share"></i> ${translate('Share and download')}</h3>
        <h4>${translate('Share')}</h4>
        <form>
          <copiable-input data-label="${translate('Link to view the map')}" data-value="${window.location.protocol + Utils.getBaseUrl()}"></copiable-input>
          <copiable-input data-label="${translate('Short link')}" data-value="${this.app.properties.shortUrl}" data-ref="shortUrl" hidden></copiable-input>
          <copiable-textarea data-label="${translate('Customized link')}" data-ref="customLink"></copiable-textarea>
          <copiable-textarea data-label="${translate('Iframe')}" data-ref="textarea"></copiable-textarea>
          <div data-ref="iframeOptionsWrapper"></div>
        </form>
        <hr>
        <h4>${translate('Download')}</h4>
        <h5>${translate("Only visible layers' data")}</h5>
        <ul data-ref="list" class="downloads"></ul>
        <h5>${translate('All data and settings of the map')}</h5>
        <p>
          <a href="${downloadUrl}" download="backup.umap">
            <i class="icon icon-16 icon-backup"></i>${translate('full backup')}
          </a>
        </p>
      </div>
    `)
    this.container = container
    if (this.app.properties.shortUrl) {
      shortUrl.hidden = false
    }
    for (const format of Object.keys(EXPORT_FORMATS).concat(
      Object.keys(IMAGE_FORMATS)
    )) {
      const button = Utils.loadTemplate(`
        <li>
          <button class="flat" type="button">
            <i class="icon icon-16 icon-download"></i>${format}
          </button>
        </li>
      `)
      button.addEventListener('click', () => this.download(format))
      list.appendChild(button)
    }

    const UIFields = [
      ['dimensions.width', { handler: 'Input', label: translate('width') }],
      ['dimensions.height', { handler: 'Input', label: translate('height') }],
      [
        'options.includeFullScreenLink',
        { handler: 'Switch', label: translate('Include full screen link?') },
      ],
      [
        'options.currentView',
        {
          handler: 'Switch',
          label: translate('Current view instead of default map view?'),
        },
      ],
      [
        'options.keepCurrentDatalayers',
        { handler: 'Switch', label: translate('Keep current visible layers') },
      ],
      [
        'options.viewCurrentFeature',
        { handler: 'Switch', label: translate('Open current feature on load') },
      ],
      'queryString.moreControl',
      'queryString.scrollWheelZoom',
      'queryString.miniMapControl',
      'queryString.scaleControl',
      'queryString.onLoadPanel',
      'queryString.captionBar',
      'queryString.captionMenus',
    ]
    for (const name of ControlManager.MOREABLE_CONTROLS) {
      UIFields.push(`queryString.${name}Control`)
    }
    const iframeExporter = new IframeExporter(this.app)
    const buildIframeCode = () => {
      textarea.setAttribute('value', iframeExporter.build())
      customLink.setAttribute(
        'value',
        window.location.protocol + iframeExporter.buildUrl()
      )
    }
    buildIframeCode()
    const builder = new MutatingForm(iframeExporter, UIFields)
    builder.on('set', buildIframeCode)
    const iframeOptions = DOMUtils.createFieldset(
      iframeOptionsWrapper,
      translate('Embed and link options')
    )
    builder.build().then((form) => iframeOptions.appendChild(form))
  }

  open() {
    if (!this.container) this.build()
    this.app.panel.open({ content: this.container })
  }

  async format(mode) {
    const type = EXPORT_FORMATS[mode]
    const features = this.app.layers.tree
      .visible()
      .reduce((acc, dl) => acc.concat(dl.features.visible()), [])
    const content = await this.app.formatter.stringify(features, mode)
    const filename = Utils.slugify(this.app.properties.name) + type.ext
    return { content, filetype: type.filetype, filename }
  }

  async download(mode) {
    if (mode in IMAGE_FORMATS) {
      await this.downloadImage(mode)
    } else {
      const { content, filetype, filename } = await this.format(mode)
      Utils.download(content, filetype, filename)
    }
  }

  async downloadImage(format) {
    const filetype = IMAGE_FORMATS[format]
    const filename = `${Utils.slugify(this.app.properties.name)}.${format}`
    try {
      const blob = await this.app.mapProxy.toBlob(filetype)
      Utils.download(blob, filetype, filename)
    } catch (error) {
      // An image loaded from another domain without CORS taints the canvas.
      if (error.name !== 'SecurityError') throw error
      Alert.error(
        translate('An image from another website prevents exporting the map as image.')
      )
    }
  }
}

class IframeExporter {
  constructor(app) {
    this.app = app
    this.baseUrl = Utils.getBaseUrl()
    this.options = {
      includeFullScreenLink: true,
      currentView: false,
      keepCurrentDatalayers: false,
      viewCurrentFeature: false,
    }

    this.queryString = {
      scaleControl: false,
      miniMapControl: false,
      scrollWheelZoom: false,
      zoomControl: true,
      editMode: 'disabled',
      moreControl: true,
      searchControl: null,
      tilelayersControl: null,
      embedControl: null,
      datalayersControl: true,
      onLoadPanel: 'none',
      captionBar: false,
      captionMenus: true,
    }

    this.dimensions = {
      width: '100%',
      height: '300px',
    }
    // Use map default, not generic default
    this.queryString.onLoadPanel = this.app.getProperty('onLoadPanel')
  }

  buildUrl(options) {
    const datalayers = []
    const { selection } = this.app
    if (this.options.viewCurrentFeature && selection.size === 1) {
      this.queryString.feature = selection.features[0].getSlug()
    } else {
      delete this.queryString.feature
    }
    if (this.options.keepCurrentDatalayers) {
      this.app.layers.tree
        .visible()
        .filter((d) => d.createdOnServer)
        .map((datalayer) => {
          datalayers.push(datalayer.id)
        })
      this.queryString.datalayers = datalayers.join(',')
    } else {
      delete this.queryString.datalayers
    }
    const currentView = this.options.currentView ? window.location.hash : ''
    const queryString = Object.assign({}, this.queryString, options)
    return `${this.baseUrl}?${Utils.buildQueryString(queryString)}${currentView}`
  }

  build() {
    const iframeUrl = this.buildUrl()
    let code = `<iframe style="width: ${this.dimensions.width}; height: ${this.dimensions.height}; border: 0;" allowfullscreen allow="geolocation" src="${iframeUrl}"></iframe>`
    if (this.options.includeFullScreenLink) {
      const fullUrl = this.buildUrl({ scrollWheelZoom: true })
      code += `<p><a href="${fullUrl}">${translate('See full screen')}</a></p>`
    }
    return code
  }
}
