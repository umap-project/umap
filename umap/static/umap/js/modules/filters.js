import { Form } from './form/builder.js'
import { Fields } from './form/fields.js'
import { translate } from './i18n.js'
import * as Utils from './utils.js'

const EMPTY_VALUE = translate('[empty value]')

const Widgets = {}

class BaseWidget {
  constructor(parent, label, field) {
    this.parent = parent
    this.label = label
    this.field = field
  }

  get userData() {
    return this.parent.userData[this.field] || {}
  }

  dumps() {
    const props = {
      widget: this.KEY,
      fieldKey: this.field,
    }
    if (this.label) {
      props.label = this.label
    }
    if (
      this.defaultValue &&
      Object.values(this.defaultValue).some(
        (value) => value !== undefined && (!Array.isArray(value) || value.length)
      )
    ) {
      props.defaultValue = Utils.CopyJSON(this.defaultValue)
    }
    return props
  }

  parseValue(value) {
    return Utils.CopyJSON(value || {})
  }

  getFormField(field) {
    return 'FilterByCheckbox'
  }

  computeInitialData(data, value) {}
}

Widgets.MinMax = class extends BaseWidget {
  constructor(parent, label, field) {
    super(parent, label, field)
    // FIXME make it dynamic from class name
    this.KEY = 'MinMax'
  }
  parseValue(value) {
    const result = super.parseValue(value)
    const field = this.parent._parent.fields.get(this.field)
    for (const key of ['min', 'max']) {
      if (result[key] !== undefined && field) result[key] = field.parse(result[key])
    }
    return result
  }
  match(value) {
    if (this.userData.min > value) return true
    if (this.userData.max < value) return true
    return false
  }
  isActive() {
    return this.userData.min !== undefined || this.userData.max !== undefined
  }
  getFormField(field) {
    if (field.TYPE === 'Number') {
      return 'FilterByNumber'
    }
    if (field.TYPE === 'Date') {
      return 'FilterByDate'
    }
    if (field.TYPE === 'Datetime') {
      return 'FilterByDateTime'
    }
    return super.getFormField(field)
  }
  computeInitialData(data, value) {
    if (value === undefined || value === null) return
    if (data.min === undefined || data.min > value) {
      data.min = value
    }
    if (data.max === undefined || data.max < value) {
      data.max = value
    }
  }
}
// Can't use static properties yet (baseline >= 2022)
Widgets.MinMax.NAME = translate('Min/Max')

class Choices extends BaseWidget {
  match(value) {
    if (!this.userData.selected?.length) return false
    if (Array.isArray(value)) {
      // Deduplicate, as we compare by length at the end (Set intersection method is not in
      // our baseline yet).
      value = Array.from(new Set(value))
      const intersection = value.filter((item) => this.userData.selected.includes(item))
      if (intersection.length !== this.userData.selected.length) return true
    } else {
      value = value || EMPTY_VALUE
      if (!this.userData.selected.includes(value)) return true
    }
    return false
  }
  isActive() {
    return !!this.userData.selected?.length
  }

  computeInitialData(data, value) {
    data.choices ??= new Set()
    if (Array.isArray(value)) {
      data.choices = new Set([...data.choices, ...value])
    } else {
      value = value || EMPTY_VALUE
      data.choices.add(value)
    }
  }
}

Widgets.Checkbox = class extends Choices {
  constructor(parent, label, field) {
    super(parent, label, field)
    this.KEY = 'Checkbox'
  }
}
Widgets.Checkbox.NAME = translate('Multiple choices')

Widgets.Radio = class extends Choices {
  constructor(parent, label, field) {
    super(parent, label, field)
    this.KEY = 'Radio'
  }
  getFormField(field) {
    return 'FilterByRadio'
  }
}
Widgets.Radio.NAME = translate('Exclusive choice')

Widgets.Switch = class extends BaseWidget {
  constructor(parent, label, field) {
    super(parent, label, field)
    this.KEY = 'Switch'
  }
  match(value) {
    if (this.userData.wanted === undefined) return false
    return !!value !== this.userData.wanted
  }
  isActive() {
    return this.userData.wanted !== undefined
  }
  getFormField(field) {
    return 'FilterBySwitch'
  }
}
Widgets.Switch.NAME = translate('Yes/No')

const loadWidget = (key) => {
  return Widgets[key] || Widgets.Checkbox
}

export class Filters {
  constructor(parent, app) {
    this._parent = parent
    this.app = app
    this.available = new Map()
    this.userData = {}
    this.load()
  }

  get size() {
    return this.available.size
  }

  isActive() {
    return Array.from(this.available.values()).some((obj) => obj.isActive())
  }

  // Loop on the data to compute the list of choices, min
  // and max values.
  computeInitialData() {
    const initialData = Object.fromEntries(
      Array.from(this.available.keys()).map((name) => [name, {}])
    )

    for (const [name, filter] of this.available.entries()) {
      const field = this._parent.fields.get(name)
      if (!field) continue
      this._parent.eachFeature((feature) => {
        let value = feature.properties[name]
        value = field.parse(value)
        filter.computeInitialData(initialData[name], value)
      })
    }
    return initialData
  }

  buildFormFields() {
    const initialData = this.computeInitialData()

    const formFields = []
    for (const [name, filter] of this.available.entries()) {
      const field = this._parent.fields.get(name)
      if (!field) continue
      formFields.push([
        `userData.${name}`,
        {
          initialData: initialData[name] || {},
          handler: filter.getFormField(field),
          dataField: field,
          label: Utils.escapeHTML(this.available.get(name).label || field.key),
          onClick: () => {
            this._parent
              .edit()
              .then((panel) => panel.scrollTo('details#fields-management'))
            this._parent.filters.createFilterForm(name)
          },
        },
      ])
    }
    return formFields
  }

  load() {
    this.available.clear()
    let filters = this._parent.properties.filters
    if (!Array.isArray(filters)) filters = []
    for (const key of this.available.keys()) {
      if (!filters.some((filter) => filter.fieldKey === key)) {
        this.available.delete(key)
        delete this.userData[key]
      }
    }
    for (const filter of filters) {
      this._add({ ...filter })
    }
  }

  dumps(sync = true) {
    const oldValue = this._parent.properties.filters
    this._parent.properties.filters = Array.from(
      this.available.entries().map(([key, filter]) => filter.dumps())
    )
    if (sync) {
      this._parent.journal.update(
        'properties.filters',
        this._parent.properties.filters,
        oldValue
      )
      this._parent.render(['properties.filters'])
    }
  }

  has(fieldKey) {
    return this.available.has(fieldKey)
  }

  get(fieldKey) {
    return this.available.get(fieldKey)
  }

  add(options) {
    if (!this.available.has(options.fieldKey)) {
      this.update(options)
    }
  }

  _add({ fieldKey, label, widget, defaultValue }) {
    const previous = this.available.get(fieldKey)
    const klass = loadWidget(widget)
    const inst = new klass(this, label, fieldKey)
    inst.defaultValue = Utils.CopyJSON(defaultValue || {})
    if (
      !previous ||
      previous.KEY !== inst.KEY ||
      JSON.stringify(previous.defaultValue) !== JSON.stringify(inst.defaultValue)
    ) {
      this.userData[fieldKey] = inst.parseValue(defaultValue)
    }
    this.available.set(fieldKey, inst)
  }

  update(options) {
    this._add(options)
    this.dumps()
  }

  remove(fieldKey) {
    this.available.delete(fieldKey)
    delete this.userData[fieldKey]
    this.dumps()
  }

  edit() {
    const template = `
      <div>
        <h3>${translate('Manage filters')}</h3>
      </div>
    `
    const body = Utils.loadTemplate(template)
    this._listFilters(this.app, body, translate('Map (all layers)'))
    this.app.dialog.open({ template: body })
  }

  _listFilters(layer, container, title) {
    const template = Utils.sanitizeVars`
      <details open>
        <summary class="with-button">
          <span><i class="icon icon-16 icon-toggle"></i><i class="icon icon-16" data-ref=icon></i>${title}</span>
          <button class="flat" type="button" data-ref=add><i class="icon icon-16 icon-add"></i>${translate('Add filter')}</button>
        </summary>
        <ul data-ref=ul></ul>
        <div data-ref=childrenContainer></div>
      </details>
    `
    const [body, { ul, add, childrenContainer, icon }] =
      Utils.loadTemplateWithRefs(template)
    if (!layer.fields.size) {
      add.disabled = true
      ul.appendChild(
        Utils.loadTemplate(
          `<li>${translate('Add a field prior to create a filter.')}</li>`
        )
      )
    }
    if (layer.group) {
      icon.classList.add('icon-folder')
    } else {
      icon.hidden = true
    }
    layer.filters.available.forEach((filter, fieldKey) => {
      const [li, { edit, remove }] = Utils.loadTemplateWithRefs(
        Utils.sanitizeVars`<li class="orderable with-toolbox" data-fieldkey="${fieldKey}">
          <span>
            ${filter.label || fieldKey}
          </span>
          <span>
            <button class="icon icon-16 icon-edit" data-ref="edit" title="${translate('Edit this filter')}"></button>
            <button class="icon icon-16 icon-delete" data-ref="remove" title="${translate('Remove this filter')}"></button>
            <i class="icon icon-16 icon-drag" title="${translate('Drag to reorder')}"></i>
          </span>
        </li>`
      )
      ul.appendChild(li)
      remove.addEventListener('click', () => {
        layer.filters.remove(fieldKey)
        layer.filters._parent
          .edit()
          .then((panel) => panel.scrollTo('details#fields-management'))
      })
      edit.addEventListener('click', () => {
        layer.filters.createFilterForm(fieldKey)
      })
    })
    add.addEventListener('click', () => layer.filters.createFilterForm())
    for (const child of layer.layers.root) {
      this._listFilters(child, childrenContainer, child.getName())
    }
    const onReorder = (src, dst) => {
      const orderedKeys = Array.from(ul.querySelectorAll('li')).map(
        (el) => el.dataset.fieldkey
      )
      const oldValue = Utils.CopyJSON(layer.filters._parent.properties.filters)
      const copy = layer.filters.available.entries().reduce((acc, [key, filter]) => {
        acc[key] = filter.dumps()
        return acc
      }, {})

      layer.filters.available.clear()
      for (const fieldKey of orderedKeys) {
        layer.filters.add({ ...copy[fieldKey] })
      }
      layer.filters._parent.journal.update(
        'properties.filters',
        layer.filters._parent.properties.filters,
        oldValue
      )
    }
    container.appendChild(body)
    import('./orderable.js').then(
      ({ default: Orderable }) => new Orderable(ul, onReorder)
    )
  }

  createFilterForm(fieldKey) {
    let widget = 'Checkbox'
    const field = this._parent.fields.get(fieldKey)
    if (['Number', 'Date', 'Datetime'].includes(field?.TYPE)) {
      widget = 'MinMax'
    } else if (field?.TYPE === 'Boolean') {
      widget = 'Switch'
    }
    const properties = {
      target: this._parent.fields.size ? this._parent : null,
      fieldKey,
      widget,
      ...(this.available?.get(fieldKey)?.dumps() || {}),
    }
    const fieldKeys = fieldKey
      ? [fieldKey]
      : [
          '',
          ...Array.from(this._parent.fields.keys()).filter(
            (fieldKey) => !this.available.has(fieldKey)
          ),
        ]
    const metadata = [
      [
        'target',
        {
          handler: 'FilterTargetSelect',
          label: translate('Apply filter to'),
          disabled: Boolean(fieldKey),
        },
      ],
      [
        'fieldKey',
        {
          handler: 'Select',
          selectOptions: fieldKeys,
          label: translate('Filter on'),
        },
      ],
      [
        'label',
        { handler: 'Input', label: translate('Human readable name of the filter') },
      ],
      [
        'widget',
        {
          handler: 'MultiChoice',
          choices: Object.entries(Widgets).map(([key, klass]) => [key, klass.NAME]),
          label: translate('Widget for the filter'),
        },
      ],
    ]
    const form = new Form(properties, metadata, { app: this.app })
    let label
    if (fieldKey) {
      label = translate('Edit filter')
    } else {
      label = translate('Add filter')
    }

    const [container, { body, editField, defaults }] =
      Utils.loadTemplateWithRefs(Utils.sanitizeVars`
      <div>
        <h3>${label}</h3>
        <div data-ref=body></div>
        <fieldset class="formbox" data-ref=defaults></fieldset>
        <button type="button" data-ref=editField><i class="icon icon-16 icon-edit"></i>${translate('Edit this field')}</button>
      </div>
    `)
    const buildDefaults = () => {
      defaults.replaceChildren()
      const target = properties.target
      const field = target?.fields.get(properties.fieldKey)
      defaults.hidden = !field
      if (!field) return
      const Widget = loadWidget(properties.widget)
      const widget = new Widget(target.filters, properties.label, properties.fieldKey)
      properties.defaultValue = widget.parseValue(properties.defaultValue)
      const legend = document.createElement('legend')
      legend.textContent = translate('Default filter value')
      defaults.appendChild(legend)
      const initialData = {}
      target.eachFeature((feature) => {
        widget.computeInitialData(
          initialData,
          field.parse(feature.properties[field.key])
        )
      })
      const defaultForm = new Form(properties, [
        [
          'defaultValue',
          { handler: widget.getFormField(field), dataField: field, initialData },
        ],
      ])
      defaultForm.build().then((el) => defaults.appendChild(el))
    }
    form.on('set', ({ detail: { helper } }) => {
      if (['target', 'fieldKey', 'widget'].includes(helper.field)) {
        delete properties.defaultValue
        buildDefaults()
      }
    })
    form.build().then((el) => {
      body.appendChild(el)
      buildDefaults()
    })
    editField.addEventListener('click', () => {
      this.app.dialog.accept().then(() => {
        this._parent.fields.editField(fieldKey)
      })
    })

    return this.app.dialog.open({ template: container }).then(() => {
      const target = properties.target
      if (!target) return
      if (!properties.fieldKey) return
      if (fieldKey) {
        target.filters.update({ ...properties })
      } else {
        target.filters.add({ ...properties })
      }
      target.filters._parent
        .edit()
        .then((panel) => panel.scrollTo('details#fields-management'))
    })
  }

  async buildForm(container) {
    const form = new FiltersForm(this, this.buildFormFields(), { className: 'formbox' })
    container.appendChild(await form.build())
    return form
  }

  matchFeature(feature) {
    for (const [fieldKey, obj] of this.available.entries()) {
      if (!obj.isActive()) continue
      const field = this._parent.fields.get(fieldKey)
      // This field may only exist on another layer.
      if (!field) continue
      let value = feature.properties[fieldKey]
      value = field.parse(value)
      if (obj.match(value)) return true
    }
    return false
  }
}

class FiltersForm extends Form {
  buildField(field) {
    const [root, elements] = field.buildTemplate()
    elements.editFilter.addEventListener('click', field.properties.onClick)
    field.build()
  }

  getHelperTemplate(helper) {
    return helper.getTemplate()
  }

  getTemplate(helper) {
    return `
      <fieldset class="umap-filter">
        <legend data-ref=label>
          <span>${helper.properties.label}</span>
          <span class="filter-toolbox">
            <button type="button" class="icon icon-16 icon-edit show-on-edit" data-ref=editFilter title="${translate('Edit filter')}"></button>
          </span>
        </legend>
        <div data-ref="container">${helper.getTemplate()}</div>
      </fieldset>
    `
  }
}

const FilterBase = class extends Fields.Base {
  buildLabel() {}

  cast(value) {
    return this.properties.dataField.cast(value) || EMPTY_VALUE
  }
}

const FilterByChoices = class extends FilterBase {
  getTemplate() {
    return '<ul data-ref=ul></ul>'
  }

  build() {
    this.type = this.getType()

    const choices = Array.from(this.properties.initialData.choices || [])
    choices.sort(Utils.naturalSort)
    choices.forEach((value) => this.buildLi(value))
    super.build()
  }

  buildLi(value) {
    const name = `${this.type}_${this.name}`
    const [li, { input, label }] = Utils.loadTemplateWithRefs(Utils.sanitizeVars`
      <li>
        <label>
          <input type="${this.type}" name="${name}" data-ref=input />
          <span data-ref=label></span>
        </label>
      </li>
    `)
    label.textContent = value
    input.checked = this.get()?.selected?.includes(value)
    input.dataset.value = value
    input.addEventListener('change', () => this.sync())
    this.elements.ul.appendChild(li)
  }

  toJS() {
    return {
      selected: [...this.elements.ul.querySelectorAll('input:checked')].map((i) =>
        this.cast(i.dataset.value)
      ),
    }
  }
}

Fields.FilterByCheckbox = class extends FilterByChoices {
  getType() {
    return 'checkbox'
  }
}

Fields.FilterByRadio = class extends FilterByChoices {
  getType() {
    return 'radio'
  }
}

Fields.MinMaxBase = class extends FilterBase {
  getLabels() {
    return [translate('Min'), translate('Max')]
  }

  prepareForHTML(value) {
    return value?.valueOf() ?? null
  }

  prepareForJS(value) {
    return this.properties.dataField.cast(value)
  }

  getTemplate() {
    const [minLabel, maxLabel] = this.getLabels()
    const { min, max } = this.properties.initialData
    const inputType = this.getInputType()
    const minHTML = this.prepareForHTML(min)
    const maxHTML = this.prepareForHTML(max)
    return `
      <label>${minLabel}<input min="${minHTML}" max="${maxHTML}" step=any type="${inputType}" data-ref=minInput /></label>
      <label>${maxLabel}<input min="${minHTML}" max="${maxHTML}" step=any type="${inputType}" data-ref=maxInput /></label>
    `
  }

  build() {
    this.minInput = this.elements.minInput
    this.maxInput = this.elements.maxInput
    const { min, max, type } = this.properties.initialData
    const { min: userMin, max: userMax } = this.get() || {}

    const currentMin = userMin !== undefined ? userMin : min
    const currentMax = userMax !== undefined ? userMax : max
    if (min != null) {
      // The value stored using setAttribute is not modified by
      // user input, and will be used as initial value when calling
      // form.reset(), and can also be retrieve later on by using
      // getAttributing, to compare with current value and know
      // if this value has been modified by the user
      // https://developer.mozilla.org/en-US/docs/Web/API/HTMLFormElement/reset
      this.minInput.setAttribute('value', this.prepareForHTML(min))
      this.minInput.value = this.prepareForHTML(currentMin)
    }

    if (max != null) {
      // Cf comment above about setAttribute vs value
      this.maxInput.setAttribute('value', this.prepareForHTML(max))
      this.maxInput.value = this.prepareForHTML(currentMax)
    }
    this.toggleStatus()

    this.minInput.addEventListener('change', () => this.sync())
    this.maxInput.addEventListener('change', () => this.sync())
    super.build()
  }

  toggleStatus() {
    this.minInput.dataset.modified = this.isMinModified()
    this.maxInput.dataset.modified = this.isMaxModified()
  }

  sync() {
    super.sync()
    this.toggleStatus()
  }

  isMinModified() {
    const default_ = this.minInput.getAttribute('value')
    const current = this.minInput.value
    return current !== default_
  }

  isMaxModified() {
    const default_ = this.maxInput.getAttribute('value')
    const current = this.maxInput.value
    return current !== default_
  }

  toJS() {
    const opts = {}
    if (this.minInput.value !== '' && this.isMinModified()) {
      opts.min = this.prepareForJS(this.minInput.value)
    }
    if (this.maxInput.value !== '' && this.isMaxModified()) {
      opts.max = this.prepareForJS(this.maxInput.value)
    }
    return opts
  }
}

Fields.FilterByNumber = class extends Fields.MinMaxBase {
  getInputType(type) {
    return 'number'
  }
}

Fields.FilterByDate = class extends Fields.MinMaxBase {
  getInputType(type) {
    return 'date'
  }

  toLocaleDateTime(dt) {
    return new Date(dt.valueOf() - dt.getTimezoneOffset() * 60000)
  }

  prepareForHTML(value) {
    // Date fields are parsed as UTC calendar dates, independently of local time.
    if (!value || Number.isNaN(value.valueOf())) return
    return value.toISOString().slice(0, 10)
  }

  getLabels() {
    return [translate('From'), translate('Until')]
  }
}

Fields.FilterByDateTime = class extends Fields.FilterByDate {
  getInputType() {
    return 'datetime-local'
  }

  prepareForHTML(value) {
    // Value must be in local time
    if (Number.isNaN(value)) return
    try {
      return this.toLocaleDateTime(value).toISOString().slice(0, -1)
    } catch {
      return undefined
    }
  }
}

Fields.FilterTargetSelect = class extends Fields.Select {
  getOptions() {
    const options = []
    if (this.builder.properties.app.fields.size) {
      if (!this.obj.target) {
        this.obj.target = this.builder.properties.app
      }
      options.push([
        `map:${this.builder.properties.app.id}`,
        `${this.builder.properties.app.properties.name} (${translate('all layers')})`,
      ])
    }
    this.builder.properties.app.layers.tree.map((datalayer) => {
      if (datalayer.isBrowsable() && datalayer.fields.size) {
        if (!this.obj.target) {
          this.obj.target = datalayer
        }
        options.push([
          `layer:${datalayer.id}`,
          `${datalayer.getName(true)} (${translate('single layer')})`,
        ])
      }
    })
    return options
  }

  toHTML() {
    if (!this.obj.target) return null
    // TODO: better way to check for class
    // Importing DataLayer will end in circular import
    const type = this.obj.target.app ? 'layer' : 'map'
    return `${type}:${this.obj.target?.id}`
  }

  toJS() {
    const value = this.value()
    if (!value) return null
    const [type, id] = value.split(':')
    if (type === 'map') {
      return this.builder.properties.app
    }
    return this.builder.properties.app.layers.tree.get(id)
  }
}

Fields.FilterBySwitch = class extends FilterBase {
  getTemplate() {
    return `
      <div class="ternary-switch">
        <input type="radio" id="${this.id}.1" name="${this.name}" value="true" />
        <label tabindex="0" for="${this.id}.1">${translate('yes')}</label>
        <input type="radio" id="${this.id}.2" name="${this.name}" value="unset" checked />
        <label tabindex="0" for="${this.id}.2">${translate('unset')}</label>
        <input type="radio" id="${this.id}.3" name="${this.name}" value="false" />
        <label tabindex="0" for="${this.id}.3">${translate('no')}</label>
      </div>
    `
  }

  build() {
    super.build()
    this.inputs = Array.from(this.form[this.name])
    const wanted = this.get()?.wanted
    this.form[this.name].value = wanted === undefined ? 'unset' : String(wanted)
    for (const input of this.inputs) {
      input.addEventListener('change', () => this.sync())
    }
  }

  value() {
    return this.form[this.name].value
  }

  toJS() {
    if (this.value() === 'unset') return {}
    return { wanted: this.value() === 'true' }
  }
}

export const migrateLegacyFilters = (properties) => {
  const legacy = properties.advancedFilterKey || properties.facetKey
  if (!legacy) return false
  properties.filters ??= []
  properties.fields ??= []
  for (const filter of legacy.split(',')) {
    let [fieldKey, label, widget] = filter.split('|')
    let type = 'String'
    if (['number', 'date', 'datetime'].includes(widget)) {
      // Retrocompat
      if (widget === 'number') {
        type = 'Number'
      } else if (widget === 'datetime') {
        type = 'Datetime'
      } else if (widget === 'date') {
        type = 'Date'
      }
      widget = 'MinMax'
    }
    if (widget === 'radio') {
      widget = 'Radio'
    }
    if (!(widget in Widgets)) {
      widget = 'Checkbox'
    }
    properties.filters.push({ fieldKey, label, widget })
    properties.fields.push({ key: fieldKey, type })
  }
  delete properties.facetKey
  delete properties.advancedFilterKey
  return true
}
